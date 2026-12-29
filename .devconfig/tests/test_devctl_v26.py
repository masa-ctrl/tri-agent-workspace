"""QA-PUB26-001 / v2.6-FM-2. Exercise the isolated CLI with Python mock children."""

from contextlib import ExitStack
import itertools
import json
import os
from pathlib import Path
import re
import signal
import socket
import stat
import subprocess
import unittest

from test_devctl_v24 import (
    CLAUDE, CODEX, LOG, PLAIN, PROVIDERS, ROLES, TASK, TIMEOUT,
    LiveCase, contents, event, jsonl, message, result, write,
)


LIMIT = 1 << 20
VIEWS = ("compact", "chat", "raw")
SECRET = "private-input-marker"
DUPLICATE = r"(?i)multiple|more than one|only one|(?<!-)\bonce\b|duplicate|repeated"
CAPTURE = """
import sys
from pathlib import Path
Path('received').write_bytes(sys.stdin.buffer.read())
"""
REPORT = jsonl(result({"ok": True}))
SEND_REPORT = f"import sys; sys.stdout.buffer.write({REPORT!r})"


def snapshot(base):
    """Compare links, permissions and regular file contents without opening FIFOs or sockets."""
    entries = {}
    for path in base.rglob("*"):
        info = path.lstat()
        if stat.S_ISLNK(info.st_mode):
            value = os.readlink(path)
        elif stat.S_ISREG(info.st_mode):
            value = path.read_bytes()
        else:
            value = None
        entries[path.relative_to(base)] = info.st_mode, info.st_nlink, value
    return entries


def protect_reads(*paths):
    """Detect reads before rejection with an audit hook in the isolated CLI."""
    return f"""
protected = {set(os.path.realpath(p) for p in paths)!r}
def observe(name, args):
    if name == 'open' and not isinstance(args[0], int) and os.path.realpath(args[0]) in protected:
        os.write(2, b'UNEXPECTED_OPEN')
        raise PermissionError('blocked')
sys.addaudithook(observe)
"""


# Simulate an append or I/O failure after the first byte in the isolated CLI.
# Cover open, Path.open and os.read.
READ_PROBE = """
import builtins, io
source = os.stat('request.txt')
original_read = os.read
injected = False
def intercept(read, fd, size):
    global injected
    if injected or size == 0 or not os.path.samestat(os.fstat(fd), source):
        return read(size)
    prefix = read(1)
    injected = True
    os.write(2, b'READ_PROBE')
    if fault:
        raise OSError(5, 'input/output error')
    with open('request.txt', 'ab') as writer:
        writer.write(b'y')
    return prefix + read(size - 1 if size > 0 else size)
def low_read(fd, size):
    return intercept(lambda n: original_read(fd, n), fd, size)
os.read = low_read
def wrap(open_file):
    def opened(*args, **kwargs):
        f = open_file(*args, **kwargs)
        if f.readable() and os.path.samestat(os.fstat(f.fileno()), source):
            read = f.read
            f.read = lambda size=-1: intercept(read, f.fileno(), size)
        return f
    return opened
builtins.open = wrap(builtins.open)
io.open = wrap(io.open)
"""


class PromptCase(LiveCase):
    def setUp(self):
        super().setUp()
        self.prompt = self.root / "request.txt"
        self.prompt.write_bytes(SECRET.encode())
        self.raw = self.root / "raw.bin"
        self.received = self.root / "received"
        self.outputs = ("--raw-out", self.raw, "--handoff-out", self.out)

    def rows(self, path=None):
        path = path or self.log
        self.assertTrue(path.is_file(), path)
        data = path.read_bytes()
        self.assertTrue(data.endswith(b"\n"), "Incomplete log line")
        return [json.loads(line) for line in data.split(b"\n")[:-1]]

    def check_prompt(self, rows, data, **kwargs):
        self.check_run(rows, **kwargs)
        kinds = [row["type"] for row in rows]
        self.assertEqual(kinds[:2], ["start", "prompt"])
        self.assertEqual(kinds.count("prompt"), 1)
        self.assertEqual(set(rows[1]), {"version", "timestamp", "run_id", "role",
                                        "provider", "task_id", "type", "text"})
        self.assertIs(type(rows[1]["version"]), int)
        self.assertEqual(rows[1]["version"], 1)
        self.assertEqual(rows[1]["text"].encode(), data)

    def capture(self, data, *, setup=""):
        self.prompt.write_bytes(data)
        if self.log.exists():
            self.log.unlink()
        self.invoke(*self.run_args("--prompt-file", self.prompt, code=CAPTURE), setup=setup)
        self.check_prompt(self.rows(), data)
        self.assertEqual(self.received.read_bytes(), data)

    def rejected(self, args, reason, code=1, setup="", append=b""):
        before = snapshot(self.ws.sandbox)
        if append:
            key = self.prompt.relative_to(self.ws.sandbox)
            mode, links, data = before[key]
            before[key] = (mode, links, data + append)
        proc = self.invoke(*args, expected=code, setup=setup)
        self.assertRegex(proc.stderr, reason)
        self.assertNotRegex(proc.stderr, r"UNEXPECTED_OPEN|private-input-marker|private-log-entry")
        self.assertFalse(proc.stdout.strip())
        self.assertEqual(snapshot(self.ws.sandbox), before)
        return proc.stderr

    def invalid(self, path, reason=r"(?i)prompt|input|request|path|file", **kwargs):
        args = self.run_args("--prompt-file", path, *self.outputs, provider=CLAUDE)
        return self.rejected(args, reason, **kwargs)

    def existing_log(self):
        write(self.log, jsonl(event("private-log-entry")))
        self.log.chmod(0o600)


class PromptContract(PromptCase):
    def test_fm_182_view_invalid(self):
        self.existing_log()
        for options in (("--view",), ("--view", ""), ("--view", "future"), ("--view", "Compact"),
                        ("--vie", "raw"), ("--view", "chat", "project", "extra")):
            self.rejected(["watch", "--once", *options], "--vie|extra", 2, protect_reads(self.log))
        # Check a valid option too, since an unknown option also exits with 2.
        self.assertIn("private-log-entry", self.once("--view", "compact"))

    def test_fm_183_view_duplicate(self):
        self.existing_log()
        for second in ("raw", "chat"):
            self.rejected(["watch", "--once", "--view", "raw", "--view", second],
                          DUPLICATE, 2, protect_reads(self.log))

    def test_fm_184_prompt_arguments(self):
        other = self.root / "other"
        other.write_bytes(b"other")
        guard = protect_reads(self.prompt, other)
        for opts in (("--prompt-file",), ("--prompt-f", self.prompt)):
            self.rejected(self.run_args(*opts), "--prompt-f", 2, guard)
        for path in ("", "   "):
            self.invalid(path, setup=guard)
        for opts in (("--prompt-file", self.prompt), (f"--prompt-file={other}",)):
            self.rejected(self.run_args("--prompt-file", self.prompt, *opts), DUPLICATE, 2, guard)

    def test_fm_185_prompt_missing_or_directory(self):
        for path in ("missing", self.root, "missing/file", "request.txt/file", "missing/../request.txt"):
            self.invalid(path, r"(?i)missing|exist|regular|file|directory|request|workspace",
                         setup=protect_reads(self.prompt))

    def test_fm_186_prompt_special_file(self):
        if os.name == "nt":
            self.invalid("NUL")
            return
        fifo = self.root / "fifo"
        os.mkfifo(fifo)
        self.invalid(fifo, setup=protect_reads(fifo))
        with socket.socket(socket.AF_UNIX) as listener:
            # Bind with a relative path to stay within the sockaddr_un limit.
            cwd = Path.cwd()
            try:
                os.chdir(self.root)
                listener.bind("socket")
            finally:
                os.chdir(cwd)
            self.invalid("socket", setup=protect_reads(self.root / "socket"))
        self.invalid(os.devnull, r"(?i)outside|workspace|root|file|prompt", setup=protect_reads(os.devnull))

    def test_fm_187_prompt_encoding(self):
        for data in (SECRET.encode() + b"\xff", SECRET.encode() + b"\xe3\x81",
                     SECRET.encode() + b"\0end", "入力".encode("utf-16")):  # i18n fixture
            self.prompt.write_bytes(data)
            self.invalid(self.prompt, r"(?i)utf.?8|null?|character|encoding|binary")

    def test_fm_188_prompt_empty(self):
        for data in (b"", b"\r\n \t", "　\n".encode()):  # i18n fixture
            self.prompt.write_bytes(data)
            self.invalid(self.prompt, "(?i)empty|blank|whitespace")

    def test_fm_189_prompt_oversize(self):
        limit = r"(?i)1[,]?048[,]?576|1\s*MiB|1024\s*KiB"
        for data in (b"x" * (LIMIT + 1), b"x" * (LIMIT - 2) + "終".encode(), b"x" * (8 * LIMIT)):  # i18n fixture
            self.prompt.write_bytes(data)
            self.invalid(self.prompt, limit)
        # Only the byte appended by the probe may change.
        self.prompt.write_bytes(b"x" * LIMIT)
        err = self.invalid(self.prompt, limit, setup="fault = False\n" + READ_PROBE, append=b"y")
        self.assertIn("READ_PROBE", err)

    def test_fm_190_prompt_read_failure(self):
        self.existing_log()
        denied = """
def deny(name, args):
    if name == 'open' and str(args[0]).endswith('request.txt'):
        raise PermissionError(13, 'permission denied')
sys.addaudithook(deny)
"""
        self.invalid(self.prompt, r"(?i)read|permission|denied|access", setup=denied)
        err = self.invalid(self.prompt, r"(?i)read|input/output|I/O", setup="fault = True\n" + READ_PROBE)
        self.assertIn("READ_PROBE", err)
        folder = self.root / "closed"
        write(folder / self.prompt.name, self.prompt.read_bytes())
        if os.name == "posix" and os.geteuid() != 0:
            for target, path in ((self.prompt, self.prompt), (folder, folder / self.prompt.name)):
                before = snapshot(self.ws.sandbox)
                mode = stat.S_IMODE(target.stat().st_mode)
                target.chmod(0)
                try:
                    proc = self.invoke(*self.run_args("--prompt-file", path, *self.outputs,
                                                      provider=CLAUDE), expected=1)
                    self.assertRegex(proc.stderr, "(?i)read|permission|denied|access|path|exist|request")
                    self.assertNotIn(SECRET, proc.stdout + proc.stderr)
                finally:
                    target.chmod(mode)
                self.assertEqual(snapshot(self.ws.sandbox), before)
        self.raw.write_bytes(b"old raw")
        self.out.write_bytes(b"old report")
        self.invalid(self.prompt, r"(?i)raw|handoff|exist|permission|read", setup=denied)

    def test_fm_191_prompt_delivery_failure(self):
        options = ("--prompt-file", self.prompt, *self.outputs)
        if os.name == "posix":
            self.prompt.write_bytes(b"A" * 32768)
            setup = """
import resource, signal
signal.signal(signal.SIGXFSZ, signal.SIG_IGN)
resource.setrlimit(resource.RLIMIT_FSIZE, (4096, resource.getrlimit(resource.RLIMIT_FSIZE)[1]))
"""
            proc = self.invoke(*self.run_args(*options, provider=CLAUDE), setup=setup, expected=1)
            self.assertRegex(proc.stderr, "(?i)record|writ|stream|log|size|file")
            self.assertFalse((self.root / "child-started").exists() or self.out.exists())
            self.assertEqual([e["type"] for e in self.rows()], ["start", "error", "end"])
            self.assertEqual(self.rows()[-1]["exit_code"], 1)
            self.log.unlink()
        self.invoke(*self.run_args(*options, command=[self.root / "missing-cli"],
                                   provider=CLAUDE), expected=1)
        self.check_prompt(self.rows(), self.prompt.read_bytes(), provider=CLAUDE, exit_code=1)
        self.assertEqual(self.rows()[-2]["type"], "error")
        self.assertFalse(self.out.exists() or self.raw.exists())
        self.log.unlink()
        # Send more than a pipe can hold. The child emits a valid final report and exits 0.
        self.prompt.write_bytes(b"p" * LIMIT)
        code = "import os; os.close(0); " + SEND_REPORT
        self.invoke(*self.run_args(*options, code=code, provider=CLAUDE), expected=1)
        rows = self.rows()
        self.check_prompt(rows, self.prompt.read_bytes(), provider=CLAUDE, exit_code=0)
        self.assertRegex(contents(rows, "error"), "(?i)stdin|standard input|send|pipe|writ")
        self.assertEqual(self.raw.read_bytes(), REPORT)
        self.assertFalse(self.out.exists())

    def test_fm_192_prompt_outside_root(self):
        path = self.ws.sandbox / (self.root.name + "-outside") / "secret"
        write(path, SECRET.encode())
        relative = Path(os.path.relpath(path, self.root))
        for name in (path, relative, relative.parent / ".." / path.parent.name / "secret"):
            self.invalid(name, r"(?i)outside|workspace|root|within", setup=protect_reads(path))

    def test_fm_193_prompt_links(self):
        folder = self.root / "real"
        write(folder / self.prompt.name, SECRET.encode())
        alias = self.root / "alias"
        if os.name == "nt":
            junction = self.root / "junction"
            subprocess.run(["cmd", "/c", "mklink", "/J", junction, folder],
                           check=True, capture_output=True, cwd=self.root)
            self.invalid(junction / self.prompt.name)
        self.ws.require_links()
        alias.symlink_to(folder, target_is_directory=True)
        leaf = self.root / "leaf"
        leaf.symlink_to(self.prompt)
        broken = self.root / "broken"
        broken.symlink_to(self.root / "missing")
        outside = self.ws.sandbox / "back"
        outside.symlink_to(self.prompt)
        for path in (leaf, alias / self.prompt.name, broken, outside, alias / ".." / self.prompt.name):
            self.invalid(path, setup=protect_reads(self.prompt, folder / self.prompt.name))

    def test_fm_194_prompt_hardlinks(self):
        self.log.parent.mkdir(parents=True)
        self.prompt.chmod(0o600)
        for name in (self.root / "alias", self.log, self.raw, self.out):
            os.link(self.prompt, name)
            try:
                self.invalid(self.prompt)
            finally:
                name.unlink()

    def test_fm_195_prompt_output_collision(self):
        path = self.root / "Café.txt"
        path.write_bytes(SECRET.encode())
        for opt, other in (("--raw-out", "--handoff-out"), ("--handoff-out", "--raw-out")):
            for name in (path, "./Café.txt", "CAFÉ.TXT", "Cafe\u0301.txt", path / "child", self.root):
                self.rejected(self.run_args("--prompt-file", path, opt, name, other, "new",
                                            provider=CLAUDE), r"(?i)output|colli|duplicate|exist|path|file|raw|handoff|same|conflict")

    def test_fm_196_prompt_log_collision(self):
        for base, opts in ((self.root, ()), (self.project_at(self.project), ("--project", self.project))):
            path = base / LOG
            write(path, SECRET.encode())
            path.chmod(0o600)
            for name in (path, os.path.relpath(path, self.root), path.parent):
                self.rejected(self.run_args(*opts, "--prompt-file", name, *self.outputs, provider=CLAUDE),
                              r"(?i)log|stream|file|colli|conflict|same|duplicate|directory")
            path.unlink()
            path.parent.rmdir()
            path.parent.write_bytes(SECRET.encode())
            self.rejected(self.run_args(*opts, "--prompt-file", path.parent), r"(?i)live|log|parent|directory")

    def isolation(self, recorded):
        path = self.root / "private-filename"
        path.write_bytes(SECRET.encode())
        opts = ("--prompt-file", path) if recorded else ()
        code = CAPTURE + """
import os
assert sys.argv[1] == 'private-argv'
assert os.environ['QA_SECRET'] == 'private-environment-value'
""" + SEND_REPORT
        proc = self.invoke(*self.run_args(*opts, *self.outputs, provider=CLAUDE, code=code,
                                          args=["private-argv"]), data=b"private-stdin")
        self.assertEqual(self.received.read_bytes(), SECRET.encode() if recorded else b"private-stdin")
        rows = self.rows()
        if recorded:
            self.check_prompt(rows, path.read_bytes(), provider=CLAUDE)
        else:
            self.check_run(rows, provider=CLAUDE)
            self.assertNotIn("prompt", [e["type"] for e in rows])
        self.assertEqual(self.raw.read_bytes(), REPORT)
        self.assertEqual(json.loads(self.out.read_bytes()), {"ok": True})
        public = jsonl(*(row for row in rows if row["type"] != "prompt")).decode()
        self.assertNotRegex(public + proc.stdout + proc.stderr, "private-")
        self.assertEqual(self.log.read_bytes().count(SECRET.encode()), int(recorded))

    def test_fm_197_private_stdin(self):
        self.isolation(False)

    def test_fm_198_prompt_isolation(self):
        self.isolation(True)

    def test_fm_200_prompt_permissions(self):
        self.prompt.chmod(0o400)
        self.addCleanup(self.prompt.chmod, 0o600)
        args = self.run_args("--prompt-file", self.prompt, "--raw-out", self.raw, code=CAPTURE)
        self.invoke(*args, setup="os.umask(0)")
        self.assertEqual(self.received.read_bytes(), self.prompt.read_bytes())
        if os.name != "posix":
            return  # Q4 excludes Windows ACLs.
        for path in (self.log, self.raw):
            self.assertEqual(stat.S_IMODE(path.stat().st_mode) & ~0o600, 0)
        self.raw.unlink()
        for bit in (0o040, 0o020, 0o010, 0o004, 0o002, 0o001):
            self.log.chmod(0o600 | bit)
            self.invalid(self.prompt, r"(?i)permission|mode|private|access")
        self.log.chmod(0o600)
        self.log.unlink()
        self.invalid(self.prompt, r"(?i)log|permission|denied|stream", setup="""
def deny(name, args):
    if name == 'open' and str(args[0]).endswith('stream.jsonl'):
        raise PermissionError(13, 'permission denied')
sys.addaudithook(deny)
""")
        if os.geteuid() != 0:
            parent = self.log.parent
            mode = stat.S_IMODE(parent.stat().st_mode)
            parent.chmod(0o500)
            try:
                self.invalid(self.prompt, r"(?i)log|permission|denied|stream")
            finally:
                parent.chmod(mode)

    def test_fm_201_prompt_snapshot(self):
        # Change or replace the file at launch. Reopening it would desynchronize the log and stdin.
        for change in ("p.write_bytes(b'changed')", "Path('replacement').replace(p)"):
            (self.root / "replacement").write_bytes(b"changed")
            self.capture(SECRET.encode(), setup=f"""
from pathlib import Path
def switch(name, args):
    if name == 'subprocess.Popen':
        p = Path('request.txt')
        {change}
sys.addaudithook(switch)
""")
            self.assertEqual(self.prompt.read_bytes(), b"changed")
        code = CAPTURE + "Path('report.json').write_bytes(b'other writer')\n" + SEND_REPORT
        self.invoke(*self.run_args("--prompt-file", self.prompt, "--handoff-out", self.out,
                                   provider=CLAUDE, code=code), expected=1)
        self.assertEqual(self.out.read_bytes(), b"other writer")
        self.assertIn("error", [row["type"] for row in self.rows()])

    def test_fm_202_prompt_basic(self):
        data = "依頼の本文\n追加行".encode()  # i18n fixture
        self.prompt.write_bytes(data)
        code = CAPTURE + "print('child-reply')"
        # Check for complete lines at Popen before the child can run.
        setup = """
from pathlib import Path
def before_spawn(name, args):
    if name == 'subprocess.Popen':
        Path('before').write_bytes(Path('.local/live/stream.jsonl').read_bytes())
sys.addaudithook(before_spawn)
"""
        self.invoke(*self.run_args("--prompt-file", self.prompt, code=code), setup=setup)
        rows = self.rows()
        self.check_prompt(rows, data)
        self.assertEqual(self.rows(self.root / "before"), rows[:2])
        self.assertIn("child-reply", contents(rows, "text"))
        self.assertEqual(self.received.read_bytes(), data)

    def test_fm_203_prompt_paths(self):
        self.project_at(self.project)
        cwd = self.root / "別 作業"  # i18n fixture
        path = cwd / ".local/tasks/依頼 文.md"  # i18n fixture
        write(path, "正しい内容".encode())  # i18n fixture
        write(self.root / path.relative_to(cwd), b"wrong cwd")
        for role, provider, project in itertools.product(ROLES, PROVIDERS, (True, False)):
            options = ("--project", self.project) if project else ()
            log = (self.project if project else self.root) / LOG
            source = path.relative_to(cwd) if project else path
            self.invoke(*self.run_args(*options, "--prompt-file", source, code=CAPTURE,
                                       role=role, provider=provider), cwd=cwd)
            self.check_prompt(self.rows(log), path.read_bytes(), role=role, provider=provider)
            self.assertEqual((cwd / "received").read_bytes(), path.read_bytes())
            for base in (cwd, self.project, self.root):
                self.assertEqual((base / LOG).exists(), base / LOG == log)
            log.unlink()

    def test_fm_204_prompt_with_outputs(self):
        for provider, data in ((CLAUDE, jsonl(result({"old": True}), result({"最終": 3}))),  # i18n fixture
                               (CODEX, jsonl(message("{}"), message('{"最終":3}')))):  # i18n fixture
            raw = data.replace(b"\n", b"\r\n")
            code = CAPTURE + f"sys.stdout.buffer.write({raw!r})"
            self.invoke(*self.run_args("--prompt-file", self.prompt, *self.outputs,
                                       provider=provider, code=code))
            self.assertEqual(self.raw.read_bytes(), raw)
            self.assertEqual(json.loads(self.out.read_bytes()), {"最終": 3})  # i18n fixture
            self.assertEqual(self.received.read_bytes(), self.prompt.read_bytes())
            self.check_prompt(self.rows(), self.prompt.read_bytes(), provider=provider)
            for path in (self.log, self.raw, self.out):
                path.unlink()

    def test_fm_210_prompt_size_boundary(self):
        for size in (1, 256 * 1024 + 1, LIMIT - 1, LIMIT):
            data = b"%" if size == 1 else b"x" * (size - 3) + "終".encode()  # i18n fixture
            self.capture(data)
            for view in VIEWS:
                out = self.once("--view", view)
                self.assertEqual(out.count(data.decode()), 1, f"{view}: missing or duplicate body of {size} bytes")

    def test_fm_211_prompt_text_boundary(self):
        for data in ('先頭\n\n\t"引用"\\😀', '\ufeffBOM\r\n改行\r\n', '末尾LF\n'):  # i18n fixture
            self.capture(data.encode())
            self.assertEqual(len(self.rows()), 3)
            self.assertNotIn(b"\r", self.log.read_bytes().replace(b"\r\n", b"\n"))
            for view in VIEWS:
                out = self.once("--view", view)
                for line in data.splitlines():
                    self.assertIn(line.strip(), out)

    def test_fm_212_prompt_parallel(self):
        inputs = {name: (name * 16000).encode() for name in ("left", "right")}
        code = CAPTURE.replace("'received'", "sys.argv[1]") + """
import time
print(sys.argv[1], flush=True)
deadline = time.monotonic() + 15
while not Path("go").exists():
    if time.monotonic() > deadline:
        sys.exit(3)
    time.sleep(.01)
"""
        with ExitStack() as stack:
            workers = {}
            for name, data in inputs.items():
                path = self.root / (name + ".md")
                path.write_bytes(data)
                args = self.run_args("--prompt-file", path, code=code, args=[name])
                workers[name] = stack.enter_context(self.running(args))
            try:
                for name, proc in workers.items():
                    self.wait_until(proc, (self.root / name).exists)
            finally:
                (self.root / "go").touch()
            for proc in workers.values():
                _, err = proc.communicate(timeout=TIMEOUT)
                self.check_exit(proc, 0, err.decode())
        rows = self.rows()
        self.assertEqual(len({e["run_id"] for e in rows}), 2)
        for name, data in inputs.items():
            ids = [e["run_id"] for e in rows if e.get("text") == name]
            self.assertEqual(len(ids), 1)
            self.check_prompt([e for e in rows if e["run_id"] == ids[0]], data)
            self.assertEqual((self.root / name).read_bytes(), data)

    def test_fm_213_prompt_full_duplex(self):
        self.prompt.write_bytes(b"p" * LIMIT)
        code = """
import sys, time
from pathlib import Path
for stream, letter in ((sys.stdout, b'O'), (sys.stderr, b'E')):
    stream.buffer.write(letter * 524288 + b'END\\n')
    stream.flush()
deadline = time.monotonic() + 15
while not Path("go").exists():
    if time.monotonic() > deadline:
        sys.exit(3)
    time.sleep(.01)
""" + CAPTURE
        args = self.run_args("--prompt-file", self.prompt, "--raw-out", self.raw, code=code)
        with self.running(args) as proc:
            def visible():
                data = self.log.read_bytes() if self.log.exists() else b""
                return b"OOEND" in data and b"EEEND" in data
            try:
                self.wait_until(proc, visible)
                self.assertIsNone(proc.poll())
            finally:
                (self.root / "go").touch()
            _, err = proc.communicate(timeout=TIMEOUT)
            self.check_exit(proc, 0, err.decode())
        rows = self.rows()
        self.check_prompt(rows, self.prompt.read_bytes())
        self.assertEqual(self.received.read_bytes(), self.prompt.read_bytes())
        for stream, letter in (("stdout", "O"), ("stderr", "E")):
            text = "".join(e["text"] for e in rows if e.get("stream") == stream)
            self.assertEqual(text, letter * 524288 + "END")
        self.assertEqual(self.raw.read_bytes(), b"O" * 524288 + b"END\n")

    def test_fm_214_prompt_early_exit(self):
        self.prompt.write_bytes(b"p" * LIMIT)
        opts = ("--prompt-file", self.prompt, "--handoff-out", self.out)
        for status in (7, 42):
            code = "import sys; " + ("sys.stdin.buffer.read(10); " if status == 42 else "")
            self.invoke(*self.run_args(*opts, provider=CLAUDE, code=code + f"sys.exit({status})"),
                        expected=status)
            self.check_prompt(self.rows(), self.prompt.read_bytes(), provider=CLAUDE, exit_code=status)
            self.assertFalse(self.out.exists())
            self.log.unlink()
        self.capture(b"silent")
        if os.name == "posix":
            self.log.unlink()
            self.prompt.write_bytes(b"p" * LIMIT)
            code = "import os,time; open('pid','w').write(str(os.getpid())); time.sleep(15)"
            with self.running(self.run_args(*opts, provider=CLAUDE, code=code)) as proc:
                pid = self.root / "pid"
                self.wait_until(proc, lambda: pid.exists() and pid.read_bytes())
                proc.send_signal(signal.SIGINT)
                _, err = proc.communicate(timeout=TIMEOUT)
                self.check_exit(proc, 130, err.decode())
            with self.assertRaises(ProcessLookupError):
                os.kill(int(pid.read_bytes()), 0)
            self.assertIn("error", [e["type"] for e in self.rows()])
            self.assertEqual(self.rows()[-1]["type"], "end")
            self.assertFalse(self.out.exists())

    def test_fm_222_cli_help_and_separator(self):
        run = self.invoke("run", "--help").stdout
        watch = self.invoke("watch", "--help").stdout
        self.assertIn("--prompt-file", run)
        for term in ("--view", *VIEWS):
            self.assertIn(term, watch)
        self.assertRegex(watch, r"(?is)default.{0,40}compact|compact.{0,40}default")
        argv = ["--prompt-file", "missing", "--view", "bad", "--", "child"]
        code = CAPTURE + "import json; Path('argv').write_text(json.dumps(sys.argv[1:]))"
        self.invoke(*self.run_args(code=code, args=argv), data=b"private")
        self.assertEqual(json.loads((self.root / "argv").read_bytes()), argv)
        self.assertEqual(self.received.read_bytes(), b"private")
        self.assertNotIn("prompt", [e["type"] for e in self.rows()])

    def test_fm_229_prompt_trailing_slash(self):
        def check(path):
            args = self.run_args("--prompt-file", path, code=CAPTURE)
            self.rejected(args, r"(?i)prompt|path|file|directory|request\.txt")

        # Keep the suffixes literal because Path would normalize them away.
        self.fixture.variants(("request.txt/", "request.txt/."), check)

    def test_fm_233_prompt_post_read_hardlink(self):
        # Override only the link count and only when the source descriptor reaches EOF.
        setup = """
source = os.stat('request.txt')
original_fstat = os.fstat
def linked_after_read(fd):
    info = original_fstat(fd)
    if not os.path.samestat(info, source):
        return info
    if os.lseek(fd, 0, os.SEEK_CUR) < source.st_size:
        os.write(2, b'BEFORE_READ ')
        return info
    os.write(2, b'AFTER_READ ')
    class Linked:
        st_nlink = 2
        def __getattr__(self, name):
            return getattr(info, name)
    return Linked()
os.fstat = linked_after_read
"""
        self.assertEqual(self.prompt.stat().st_nlink, 1)
        args = self.run_args("--prompt-file", self.prompt, code=CAPTURE)
        err = self.rejected(args, r"(?i)link|changed|replaced", setup=setup)
        self.assertRegex(err, r"BEFORE_READ .*AFTER_READ")


def payload(**changes):
    data = dict(task_id=TASK, from_role="implementer", to_role="tech-lead",
                status="needs_review", matrix_version="v2.6-FM-2",
                changed_files=["one", "two", "three"],
                tests=dict(command="sample", passed=17, failed=4, skipped=5, not_run=6),
                blocking_defects=["defect A", "defect B"], accepted_limitations=["limitation C"],
                open_questions=["question D"], handoff_markdown_path="", next_action="Verify the next step")
    return dict(data, **changes)


def encoded(obj):
    return json.dumps(obj, ensure_ascii=False)


def tool(name, data, provider=CLAUDE):
    text = data if isinstance(data, str) else encoded(data)
    return event(text, type="tool_use", tool=name, provider=provider)


def response(provider, text):
    if provider == CLAUDE:
        return tool("StructuredOutput", text)
    return event(text, provider=provider)


def end(status):
    return event("", type="end", exit_code=status, duration_ms=50)


def mixed():
    return [
        event("", type="start"), event("full request", type="prompt"), event("ordinary message"),
        event("public summary", type="status", summary="thinking"),
        event("internal detail", type="status", summary="system: thinking_tokens"),
        tool("Edit", dict(file_path="target.py", old_string="old body", new_string="new body")),
        event("success details", type="tool_result", tool="Edit"),
        event("failure details", type="tool_result", tool="Edit", is_error=True),
        response(CLAUDE, encoded(payload())), event("error body", type="error"), end(42),
    ]


class ViewContract(PromptCase):
    def view(self, mode):
        return self.once("--view", mode, "--no-color")

    def check_common(self, out):
        for token in (f"Start: {TASK}", "Prompt: full request", "ordinary message", "error body",
                      f"End: (failed) {TASK} (exit code 42, 0.1s)"):
            self.assertIn(token, out)

    def check_report(self, out):
        self.assertIn(f"Reply: {TASK}", out)
        for field, value in (
            ("Status", "needs_review"),
            ("Tests", "PASS 17 / FAIL 4 / SKIP 5 / Not run 6"),
            ("Changed", r"3 file(?:s|\(s\))"),
            ("Defects", r"2\b"),
            ("Questions", r"1\b"),
            ("Next", "Verify the next step"),
        ):
            self.assertRegex(out, rf"(?m)^[ \t]+{field}:?[ \t]+{value}")
        for token in ("defect A", "defect B", "Limitations", "limitation C", "question D"):
            self.assertIn(token, out)
        self.assertNotIn('"changed_files"', out)

    def test_fm_199_view_sanitize(self):
        unsafe = "\x1b[2J\x1b[999m\x1b]52;c;YQ==\x07\r\b\x9b2J\u202e\u2066\u2069"
        self.capture(("request body" + unsafe + "\n[fake header]").encode())
        detail = payload(task_id="unsafe-id" + unsafe, blocking_defects=["defect" + unsafe],
                         accepted_limitations=["limit" + unsafe], open_questions=["question" + unsafe],
                         next_action="next operation" + unsafe + "\n[fake header]")
        with self.log.open("ab") as f:
            f.write(jsonl(tool("Bash", {"command": "echo safe" + unsafe}),
                          event("tool output" + unsafe, type="tool_result", is_error=True),
                          event("utterance" + unsafe, role=unsafe, provider=unsafe, timestamp=unsafe),
                          response(CLAUDE, encoded(detail)), response(CODEX, encoded(detail)),
                          event("incident" + unsafe + "\n[fake header]", type="error"),
                          event("later message")))
        for mode in VIEWS:
            for tty, flags in ((False, ()), (True, ()), (True, ("--no-color",))):
                setup = f"sys.stdout.isatty = lambda: {tty}"
                proc = self.invoke("watch", "--root", self.root, "--once", "--view", mode,
                                   *flags, setup=setup)
                out = proc.stdout + proc.stderr
                for token in ("request body", "incident", "utterance", "later message", "next operation"):
                    self.assertIn(token, proc.stdout)
                if mode != "chat":
                    self.assertIn("echo safe", proc.stdout)
                    self.assertIn("tool output", proc.stdout)
                self.assertNotIn("\x1b[999m", out)
                if tty and not flags:
                    out = re.sub(r"\x1b\[[0-9;]*m", "", out)
                self.assertNotRegex(out.replace("\r\n", "\n"),
                                    r"[\x00-\x08\x0b-\x1f\x7f-\x9f\u202a-\u202e\u2066-\u2069]")
                self.assertNotRegex(out, r"(?m)^\[fake header\]")

    def test_fm_205_compact_default(self):
        write(self.log, jsonl(*mixed()))
        out = self.once("--no-color")
        self.assertEqual(out, self.view("compact"))
        self.check_common(out)
        self.check_report(out)
        for token in ("public summary", "target.py", "failure details"):
            self.assertIn(token, out)
        self.assertNotRegex(out, "internal detail|success details|old body|new body|thinking_tokens")

    def test_fm_206_chat_view(self):
        write(self.log, jsonl(*mixed()))
        out = self.view("chat")
        self.check_common(out)
        self.check_report(out)
        self.assertNotRegex(out, "internal detail|success details|public summary|target.py|failure details|Edit|thinking|old body|new body")

    def test_fm_207_raw_view(self):
        rows = mixed()
        legacy = [dict(e, run_id="old") for e in rows if e["type"] != "prompt"]
        write(self.log, jsonl(*legacy, *rows))
        out = self.view("raw")
        self.check_common(out)
        for token in ("public summary", "internal detail", "system: thinking_tokens", "success details", "failure details",
                      "ordinary message", rows[5]["text"], encoded(payload())):
            self.assertEqual(out.count(token), 2, token)
        self.assertEqual(out.count("full request"), 1)

    def test_fm_208_tool_summaries(self):
        cases = [
            (tool("Read", dict(file_path="read.py")), "Read read.py"),
            (tool("Edit", dict(file_path="edit.py", old_string="before", new_string="after")), "Edit edit.py"),
            (tool("Write", dict(file_path="new.py", content="private body")), "Write new.py"),
            (tool("Bash", dict(command="echo test-token", description="extra")), "Bash echo test-token"),
            (tool("Glob", dict(pattern="**/*.py", path="src/")), "Glob **/*.py in src/"),
            (tool("Glob", dict(pattern="*.md")), "Glob *.md"),
            (tool("Grep", dict(pattern="class Sample", path="lib/")), 'Grep "class Sample" in lib/'),
            (tool("Grep", dict(pattern="search")), 'Grep "search"'),
            (tool("command_execution", "python3 run.py", CODEX), "Run python3 run.py"),
            (tool("tool_call", dict(tool="exec", arguments="private body"), CODEX), "Tool exec"),
            (tool("file_change", "update: path.py", CODEX), "Change path.py"),
        ]
        write(self.log, jsonl(*(row for row, _ in cases)))
        lines = self.view("compact").splitlines()
        self.assertEqual(len(lines), len(cases))
        for line, (_, expected) in zip(lines, cases):
            self.assertRegex(line, r"^\[[^]]+\] \[[^]]+\] " + re.escape(expected) + "$")
        self.assertFalse(self.view("chat").strip())

    def test_fm_209_handoff_render(self):
        for provider in (CLAUDE, CODEX):
            text = encoded(payload())
            write(self.log, jsonl(response(provider, text)))
            for mode in ("compact", "chat"):
                self.check_report(self.view(mode))
            self.assertIn(text, self.view("raw"))
            empty = payload(changed_files=[], blocking_defects=[], accepted_limitations=[], open_questions=[])
            write(self.log, jsonl(response(provider, encoded(empty))))
            for mode in ("compact", "chat"):
                out = self.view(mode)
                self.assertRegex(out, r"Changed:?[ \t]+0 file(?:s|\(s\))")
                for label in ("Defects", "Questions"):
                    self.assertRegex(out, rf"{label}:?[ \t]+none\b")

    def test_fm_215_status_filter(self):
        hidden = ("system: thinking_tokens", "thinking_tokens", "thinking ", "reasoning_more",
                  "rate_limit: allowed", "system: init", "system: status", "thread.started",
                  "turn.started", "turn.completed", "result: success", "future")
        rows = [event("hidden-marker" + str(i), type="status", summary=s) for i, s in enumerate(hidden)]
        rows += [event("summary A", type="status", summary="thinking"),
                 event("summary B", type="status", summary="reasoning", provider=CODEX),
                 event("denial diagnostic", type="status", summary="system: permission_denied"),
                 event("stderr diagnostic", type="status", stream="stderr", provider=CODEX)]
        write(self.log, jsonl(*rows))
        compact = self.view("compact")
        self.assertNotIn("hidden-marker", compact)
        self.assertEqual(len(compact.strip().splitlines()), 4)
        for token in ("summary A", "summary B", "denial diagnostic", "stderr diagnostic"):
            self.assertIn(token, compact)
        self.assertFalse(self.view("chat").strip())
        self.assertEqual(self.view("raw").count("hidden-marker"), len(hidden))
        write(self.log, jsonl(event("", type="status", summary="thinking"),
                              event("", type="status", summary="reasoning")))
        self.assertFalse(self.view("compact").strip())
        write(self.log, jsonl(event("", type="status", summary="system: permission_denied")))
        self.assertRegex(self.view("compact"), "(?i)permission_denied|denied|permission")
        self.assertFalse(self.view("chat").strip())

    def test_fm_216_tool_result_filter(self):
        large = "large result" + "x" * 300000 + "private tail"
        rows = [event("nonfailure", type="tool_result", is_error=x) for x in (False, "true", 1)]
        rows += [event(large, type="tool_result"), event("explicit failure", type="tool_result", is_error=True)]
        write(self.log, jsonl(*rows))
        out = self.view("compact")
        self.assertIn("explicit failure", out)
        self.assertNotRegex(out, "nonfailure|large result|private tail")
        self.assertFalse(self.view("chat").strip())
        self.assertTrue(large in self.view("raw"))
        empty = event("", type="tool_result", is_error=True)
        del empty["text"]
        write(self.log, jsonl(empty))
        self.assertRegex(self.view("compact"), "(?i)error|fail")
        self.assertFalse(self.view("chat").strip())

    def test_fm_217_tool_summary_edges(self):
        huge = "hidden" + "x" * 300000
        malformed = [
            tool("Mystery", {"content": huge}), tool("Read", '{"file_path":"hidden'),
            tool("Edit", {"file_path": ["hidden"]}), tool("Write", "not-json hidden"),
            tool("Read", {"file_path": ""}), tool("Bash", {"command": ""}),
            tool("Glob", {"pattern": ""}), tool("Grep", {"pattern": ""}),
            tool("command_execution", "", CODEX), tool("tool_call", {"tool": ""}, CODEX),
            tool("file_change", "", CODEX),
        ]
        rows = malformed + [
            tool("Bash", {"command": "echo\t  alpha\n  beta; touch should-not-exist"}),
            tool("command_execution", "長" * 300 + "tail", CODEX),  # i18n fixture
            tool("file_change", "update: first.py\nadd: next.py\ndelete: last.py", CODEX),
            event("following text"),
        ]
        write(self.log, jsonl(*rows))
        out = self.view("compact")
        lines = out.splitlines()
        self.assertEqual(len(lines), len(rows))
        for row, line in zip(malformed, lines):
            self.assertEqual(line.split("] ", 2)[-1], f"{row['tool']} (details omitted)")
        self.assertNotRegex(out, r"hidden|next\.py|last\.py")
        self.assertIn("Bash echo alpha beta", lines[-4])
        self.assertFalse((self.root / "should-not-exist").exists())
        summary = lines[-3].split("] ", 2)[-1]
        self.assertTrue(summary.startswith("Run 長"))  # i18n fixture
        self.assertTrue(summary.endswith(("…", "...")))
        self.assertLessEqual(len(summary), 240)
        self.assertRegex(lines[-2], r"Change first\.py (?:\(\+2 more\)|and 2 more)$")
        self.assertIn("following text", lines[-1])
        self.assertNotRegex(self.view("chat"), r"details omitted|alpha|hidden|first\.py")
        for size in (239, 240, 241):
            command = "界" * (size - len("Bash "))  # i18n fixture
            write(self.log, jsonl(tool("Bash", {"command": command})))
            lines = self.view("compact").splitlines()
            self.assertEqual(len(lines), 1)
            body = lines[0].split("] ", 2)[-1]
            self.assertLessEqual(len(body), 240)
            if size <= 240:
                self.assertEqual(body, "Bash " + command)
            else:
                self.assertTrue(body.startswith("Bash " + command[0]))
                self.assertTrue(body.endswith(("…", "...")))
        long = "body" * 500
        write(self.log, jsonl(event(long), event(long, type="error"), end(7)))
        for mode in VIEWS:
            self.assertEqual(self.view(mode).count(long), 2)

    def test_fm_218_handoff_edges(self):
        valid = payload()
        counts = valid["tests"]
        invalid = [{k: v for k, v in valid.items() if k != missing} for missing in valid]
        invalid += [payload(tests={k: v for k, v in counts.items() if k != missing}) for missing in counts]
        invalid += [payload(tests=dict(counts, **{key: value}))
                    for key in ("passed", "failed", "skipped", "not_run") for value in (-1, True, 1.5, "0")]
        invalid += [payload(**{key: [1]}) for key in ("changed_files", "blocking_defects",
                                                     "accepted_limitations", "open_questions")]
        invalid += [payload(task_id=""), payload(task_id=1), payload(from_role="pm"),
                    payload(to_role="unknown"), payload(status="ok"), payload(matrix_version=1),
                    payload(tests=[]), payload(tests=dict(counts, command=None)),
                    payload(extra=True), payload(tests=dict(counts, extra=1)),
                    payload(handoff_markdown_path=False), payload(next_action=0)]
        texts = [encoded(x) for x in invalid] + ['{"status":"completed"}', '["list"]',
                                                '```json ' + encoded(valid) + ' ```', '{"unfinished":']
        for provider in (CODEX, CLAUDE):
            write(self.log, jsonl(*(response(provider, text) for text in texts)))
            for mode in ("compact", "chat"):
                out = self.view(mode)
                self.assertNotIn("PASS", out)
                if provider == CLAUDE:
                    self.assertEqual(out.count("Structured reply (schema mismatch)"), len(texts))
                    self.assertNotRegex(out, '"status"|"changed_files"|unfinished')
                else:
                    for text in texts:
                        self.assertIn(text, out)
                    self.assertNotIn("schema mismatch", out)
        write(self.log, jsonl(response(PLAIN, encoded(valid))))
        for mode in ("compact", "chat"):
            self.assertIn(encoded(valid), self.view(mode))
        write(self.log, jsonl(response(CODEX, encoded(payload(task_id="INNER-2"))),
                              response(CODEX, encoded(payload(next_action="second response"))),
                              event("final failure", type="error"), end(7)))
        for mode in ("compact", "chat"):
            out = self.view(mode)
            for token in (TASK, "INNER-2", "Verify the next step", "second response", "final failure"):
                self.assertIn(token, out)
            self.assertIn(f"Reply: INNER-2 (note: differs from log task_id {TASK})", out)
            self.assertLess(out.index("Verify the next step"), out.index("second response"))
            self.assertLess(out.index("second response"), out.index("final failure"))
            self.assertNotRegex(out, "(?i)saved successfully|successfully saved|approved|task completed")
        # A display schema mismatch must leave official extraction rules unchanged.
        for provider, row in ((CLAUDE, result({"plain": 1})), (CODEX, message('{"plain":1}'))):
            self.log.unlink()
            self.emit(jsonl(row), "--handoff-out", self.out, provider=provider)
            self.assertEqual(json.loads(self.out.read_bytes()), {"plain": 1})
            self.out.unlink()

    def test_fm_219_view_streaming(self):
        # Verify a separate flush for each visible event in the same poll.
        setup = """
flush = sys.stdout.flush
def mark():
    flush()
    os.write(1, b'\\0')
sys.stdout.flush = mark
"""
        large = "large-" + "x" * 300000
        candidate = response(CODEX, encoded(payload(task_id="INNER-3")))
        for mode in ("compact", "chat"):
            write(self.log, jsonl(event("line A", type="prompt"), event("line B"), candidate))
            proc = self.invoke("watch", "--view", mode, "--once", setup=setup)
            batches = [re.findall("line A|line B|Verify the next step", part) for part in proc.stdout.split("\0")]
            self.assertEqual([b for b in batches if b], [["line A"], ["line B"], ["Verify the next step"]])
            part = jsonl(candidate)
            write(self.log, jsonl(event("first-"), event("invisible", type="status"),
                                  event("continuation", summary="continued")) + b"not-json\n" + part[:-1])
            with self.follow("--from-start", "--view", mode) as tick:
                first = tick()
                self.assertIn("first-continuation", first)
                self.assertNotRegex(first, "invisible|INNER-3|not-json")
                with self.log.open("ab") as f:
                    f.write(part[-1:])
                now = tick()
                self.assertIn("Verify the next step", now)
                self.assertIn("INNER-3", now)
                self.assertIn(TASK, now)
                self.assertIn(f"Reply: INNER-3 (note: differs from log task_id {TASK})", now)
                with self.log.open("ab") as f:
                    f.write(jsonl(event("original run"), event("other run", run_id="other"),
                                  event("original continuation", summary="continued"), event(large)))
                out = tick()
                for label in ("original run", "other run", "original continuation", large):
                    self.assertEqual(out.count(label), 1)
                self.assertNotIn("other runoriginal continuation", out)
                self.assertNotIn("Verify the next step", out)
                write(self.log, jsonl(event("after truncation")))
                self.assertEqual(tick().count("after truncation"), 1)
                self.assertFalse(tick().strip())

    def test_fm_226_continued_text_and_json(self):
        groups = [("message", " continued", " here😀"), ('{"title":', '"partial ', 'JSON"}'),
                  ("quoted ", encoded(payload()), " in prose")]
        rows = [event(piece, provider=CODEX, **({"summary": "continued"} if i else {}))
                for group in groups for i, piece in enumerate(group)]
        write(self.log, jsonl(*rows))
        for mode in VIEWS:
            out = self.view(mode)
            for group in groups:
                self.assertEqual(out.count("".join(group)), 1)
            self.assertNotRegex(out, "schema mismatch|PASS")

        # OQ-1: a complete reply is rendered immediately. Later text gets its own header.
        report = encoded(payload())
        write(self.log, jsonl(response(CODEX, report), event("follow-up", provider=CODEX, summary="continued")))
        for mode in ("compact", "chat"):
            out = self.view(mode)
            self.check_report(out)
            self.assertRegex(out.replace("\r\n", "\n"),
                             r"(?m)^\[[^]]+\] \[implementer / codex\] .*follow-up$")
            self.assertEqual(out.count("follow-up"), 1)
        self.assertIn(report + "follow-up", self.view("raw"))

    def test_fm_227_prompt_multiline_indent(self):
        fake = "[12:34:56] [tech-lead / antigravity] End: FAKE (exit code 0, 0.1s)"
        body = ["request begins", fake, "additional text", fake + " repeated"]
        write(self.log, jsonl(event("\n".join(body), type="prompt"), end(0)))
        for mode in VIEWS:
            lines = self.view(mode).splitlines()
            self.assertIn(body[0], lines[0])
            self.assertEqual([line.lstrip() for line in lines[1:-1]], body[1:])
            for line in lines[1:-1]:
                self.assertTrue(line[0].isspace(), line)
            self.assertRegex(lines[-1], r"^\[.*End: .*" + TASK)

    def test_fm_228_view_noise_reduction(self):
        read = "read-begin" + "r" * 300000 + "read-end"
        old = [event("", type="start"), event("legacy message")]
        old += [event(str(i), type="status", summary="system: thinking_tokens") for i in range(64)]
        for name, args in (("Read", dict(file_path="input.py")),
                           ("Edit", dict(file_path="edit.py", old_string="before-edit", new_string="after-edit")),
                           ("Write", dict(file_path="output.py", content="written body")),
                           ("Bash", dict(command="echo test"))):
            old.extend([tool(name, args), event(read if name == "Read" else "successful result",
                                               type="tool_result", tool=name)])
        old.append(end(0))
        new = [event("", type="start"), event("new request", type="prompt"), event("new message"),
               response(CLAUDE, encoded(payload())), end(0)]
        data = jsonl(*(dict(row, run_id="v24") for row in old), *new)
        write(self.log, data)
        for mode in VIEWS:
            out = self.view(mode)
            for marker in ("legacy message", "new message", "new request", "Verify the next step"):
                self.assertEqual(out.count(marker), 1)
            if mode == "raw":
                self.assertEqual(out.count("thinking_tokens"), 64)
                self.assertTrue(read in out)
                for marker in ("old_string", "new_string", "before-edit", "after-edit", "written body", "successful result"):
                    self.assertIn(marker, out)
            else:
                self.check_report(out)
                self.assertNotRegex(out, "thinking_tokens|old_string|new_string|before-edit|after-edit|written body|successful result|read-begin|read-end")
                for marker in ("input.py", "edit.py", "output.py", "echo test"):
                    self.assertEqual(marker in out, mode == "compact")
            self.assertEqual(self.log.read_bytes(), data)

    def test_fm_230_codex_malformed_tool_summary(self):
        from test_devctl_v24 import item

        # Normalize the non-string command through the real run command.
        data = jsonl(item("command_execution", "started", command={"content": "QA-HIDDEN"}))
        code = f"import sys; sys.stdout.buffer.write({data!r})"
        self.invoke(*self.run_args(provider=CODEX, code=code))
        rows = [row for row in self.rows() if row["type"] == "tool_use"]
        self.assertEqual(len(rows), 1)
        rows.append(tool("file_change", {"content": "OMIT-ME"}, CODEX))
        write(self.log, jsonl(*rows))
        out = self.view("compact")
        self.assertNotRegex(out, r"QA-HIDDEN|OMIT-ME|content")
        lines = out.splitlines()
        self.assertEqual(len(lines), 2)
        for line, name in zip(lines, ("command_execution", "file_change")):
            self.assertRegex(line, rf"^\[[^]]+\] \[[^]]+\] {name} \(details omitted\)$")

    def test_fm_231_file_change_count_preserved(self):
        changes = "update: " + "a" * 235 + "\nadd: b"
        write(self.log, jsonl(tool("file_change", changes, CODEX)))
        lines = self.view("compact").splitlines()
        self.assertEqual(len(lines), 1)
        summary = lines[0].rsplit("] ", 1)[-1]
        self.assertLessEqual(len(summary), 240)
        self.assertRegex(summary, r"^Change a+(?:…|\.\.\.) (?:\(\+1 more\)|and 1 more)$")

    def test_fm_232_watch_invalid_utf8_skip(self):
        # Corrupt a string so replacement decoding would produce an apparently valid handoff.
        report = payload(matrix_version="v2.6-FM-2", next_action="BROKEN-ROW-X")
        broken = jsonl(response(CODEX, encoded(report))).replace(b"BROKEN-ROW-X", b"BROKEN-ROW-\xff")
        data = broken + jsonl(event("next valid line", provider=CODEX))
        write(self.log, data)

        def check(mode):
            proc = self.invoke("watch", "--once", "--view", mode, "--no-color")
            self.assertEqual(self.log.read_bytes(), data)
            self.assertEqual(proc.stdout.count("next valid line"), 1)
            self.assertNotRegex(proc.stdout, r"BROKEN-ROW|\ufffd|Reply:|PASS|changed_files")
            self.assertEqual(len(proc.stdout.splitlines()), 1)
            self.assertRegex(proc.stderr, r"(?i)warn")
            self.assertNotIn("BROKEN-ROW", proc.stderr)

        self.fixture.variants(VIEWS, check)


if __name__ == "__main__":
    unittest.main()
