"""QA-PUB27-001 / v2.7-FM-1. Exercise the three-party timeline (post and run --from-*) with the real CLI."""

from contextlib import ExitStack
import itertools
import json
import os
from pathlib import Path
import re
import socket
import stat
import subprocess
import unittest

from test_devctl_v24 import (
    CLAUDE, CODEX, LOG, PLAIN, PROVIDERS, ROLES, TASK, TIMEOUT,
    contents, event, jsonl, result, write,
)
from test_devctl_v26 import (
    CAPTURE, DUPLICATE, LIMIT, READ_PROBE, REPORT, SECRET, SEND_REPORT, VIEWS,
    PromptCase, encoded, end, payload, protect_reads, snapshot, tool,
)


LEAD, DEV, QA = ROLES
FROM = ("--from-role", LEAD, "--from-provider", PLAIN)
TO = ("--to-role", DEV, "--to-provider", CLAUDE)
COMMON = {"version", "timestamp", "run_id", "task_id", "role", "provider", "type"}
ARROW = f"[{LEAD} / {PLAIN} -> {DEV} / {CLAUDE}]"
FAKE = f"[12:34:56] {ARROW} End: FAKE"
UNSAFE = "\x1b[2J\x1b[999m\x1b]52;c;YQ==\x07\r\b\x9b2J\u202e\u2066\u2069"
BLANK = r"(?i)empty|blank|whitespace"
SIZE = r"(?i)1[,]?048[,]?576|1\s*MiB|1024\s*KiB"
WAIT = """
import time
deadline = time.monotonic() + 15
while not Path("go").exists():
    if time.monotonic() > deadline:
        sys.exit(3)
    time.sleep(.01)
"""
# Replace this argument inside the isolated CLI to pass NUL or huge bodies that argv cannot carry.
PLACE = "text-placeholder"


def inject(expression):
    return f"sys.argv[sys.argv.index({PLACE!r})] = {expression}"


def said(text, **fields):
    return event(text, **dict(dict(type="message", role=LEAD, provider=PLAIN), **fields))


def addressed(text, **fields):
    return said(text, to_role=DEV, to_provider=CLAUDE, **fields)


def bodies(out):
    """Remove only the leading time of each line, which depends on the local time zone."""
    return [re.sub(r"^\[\d\d:\d\d:\d\d\] ", "", line) for line in out.splitlines()]


class PostCase(PromptCase):
    def check_exit(self, proc, expected, stderr):
        super().check_exit(proc, expected, stderr)
        # Argparse also returns 2 for missing features. Distinguish those from specified rejections.
        self.assertNotRegex(stderr, r"invalid choice: ['\"]post['\"]")
        self.assertNotRegex(stderr, r"unrecognized arguments:.*--(?:from|to)-(?:role|provider)\b")

    def post_args(self, *options, role=LEAD, provider=PLAIN, task=TASK, root=None):
        return ["post", "--root", self.root if root is None else root, "--role", role,
                "--provider", provider, "--task-id", task, *options]

    def post(self, *options, path=None, cwd=None, setup="", **kwargs):
        """Post, check that exactly one line was added after unchanged content, and return it."""
        path = path or self.log
        before = path.read_bytes() if path.exists() else b""
        self.invoke(*self.post_args(*options, **kwargs), cwd=cwd, setup=setup)
        self.assertTrue(path.is_file(), path)
        data = path.read_bytes()
        self.assertTrue(data.startswith(before))
        added = data[len(before):]
        self.assertTrue(added.endswith(b"\n"))
        self.assertEqual(added.count(b"\n"), 1)
        row = json.loads(added)
        self.assertEqual(row["type"], "message")
        return row

    def reject_post(self, options, reason, code=1, setup="", **kwargs):
        return self.rejected(self.post_args(*options, **kwargs), reason, code, setup)

    def reject_file(self, path, reason=r"(?i)--text-file", **kwargs):
        return self.reject_post(("--text-file", path), reason, **kwargs)

    def view(self, mode):
        # Windows writes CRLF to pipes, and $ in multiline patterns would stop before the CR.
        return self.once("--view", mode, "--no-color").replace("\r\n", "\n")


class RunFrom(PostCase):
    def test_fm_234_run_from_pair(self):
        data = "依頼の本文\n二行目".encode()  # i18n fixture
        self.prompt.write_bytes(data)
        self.invoke(*self.run_args("--prompt-file", self.prompt, *FROM, *self.outputs,
                                   provider=CLAUDE, code=CAPTURE + SEND_REPORT))
        rows = self.rows()
        self.check_run(rows, provider=CLAUDE)
        self.assertEqual([row["type"] for row in rows[:2]], ["start", "prompt"])
        self.assertEqual(set(rows[1]), COMMON | {"text", "from_role", "from_provider"})
        self.assertEqual((rows[1]["from_role"], rows[1]["from_provider"]), (LEAD, PLAIN))
        self.assertEqual(rows[1]["text"].encode(), data)
        for row in rows[:1] + rows[2:]:
            self.assertFalse({"from_role", "from_provider"} & set(row), row["type"])
        self.assertEqual(self.received.read_bytes(), data)
        self.assertEqual(self.raw.read_bytes(), REPORT)
        self.assertEqual(json.loads(self.out.read_bytes()), {"ok": True})

    def test_fm_235_run_from_omitted(self):
        for options in (FROM, ()):
            if self.log.exists():
                self.log.unlink()
            self.invoke(*self.run_args("--prompt-file", self.prompt, *options, code=CAPTURE))
            self.assertEqual("from_role" in self.rows()[1], bool(options))
        # check_prompt requires exactly the prior eight keys, without a sender.
        self.check_prompt(self.rows(), self.prompt.read_bytes())
        self.assertNotIn(b"null", self.log.read_bytes())

    def test_fm_243_run_from_partial(self):
        self.existing_log()
        for given, missing in ((FROM[:2], "--from-provider"), (FROM[2:], "--from-role")):
            self.rejected(self.run_args("--prompt-file", self.prompt, *given, *self.outputs,
                                        provider=CLAUDE), missing)

    def test_fm_244_run_from_without_prompt(self):
        self.existing_log()
        for options in (FROM, FROM[:2], FROM[2:]):
            self.rejected(self.run_args(*options, *self.outputs, provider=CLAUDE),
                          "--prompt-file" if options == FROM else "--prompt-file|--from-")

    def test_fm_245_run_from_arguments(self):
        guard = protect_reads(self.prompt)

        def check(options, reason="--from-"):
            self.rejected(self.run_args("--prompt-file", self.prompt, *options), reason, 2, guard)

        for (flag, value), other, bad in (
                (FROM[:2], FROM[2:], ("", "unknown", "Tech-Lead", "pm")),
                (FROM[2:], FROM[:2], ("", "unknown", "Codex"))):
            check((*other, flag))
            for item in bad:
                check((*other, flag, item), flag)
            check((*other, flag + "=--"), flag)  # old argparse turns a -- value into an empty list
            check((*other, flag[:-3], value))
            for second in (value, QA if flag == "--from-role" else CODEX):
                check((*FROM, flag, second), DUPLICATE)
                check((*FROM, f"{flag}={second}"), DUPLICATE)

    def test_fm_246_self_addressed(self):
        same = r"(?i)same|itself|self|identical|--from-|--to-"
        self.rejected(self.run_args("--prompt-file", self.prompt, *FROM, role=LEAD), same)
        self.reject_post(("--text", SECRET, "--to-role", LEAD, "--to-provider", PLAIN), same)
        for role, provider in ((DEV, PLAIN), (LEAD, CLAUDE)):
            self.invoke(*self.run_args("--prompt-file", self.prompt, *FROM, role=role,
                                       provider=provider, code=CAPTURE))
            row = self.post("--text", "body", "--to-role", role, "--to-provider", provider)
            self.assertEqual((row["to_role"], row["to_provider"]), (role, provider))

    def test_fm_272_from_after_separator(self):
        argv = ["--from-role", QA, "--from-provider", "bad", "--", "post"]
        code = CAPTURE + "import json; Path('argv').write_text(json.dumps(sys.argv[1:]))"
        self.invoke(*self.run_args("--prompt-file", self.prompt, *FROM, code=code, args=argv))
        self.assertEqual(json.loads((self.root / "argv").read_bytes()), argv)
        prompt = self.rows()[1]
        self.assertEqual((prompt["from_role"], prompt["from_provider"]), (LEAD, PLAIN))
        self.log.unlink()
        self.invoke(*self.run_args("--prompt-file", self.prompt, code=code, args=argv))
        self.check_prompt(self.rows(), self.prompt.read_bytes())


class PostContract(PostCase):
    def test_fm_236_post_text(self):
        self.existing_log()
        text = "承認の判断"  # i18n fixture
        row = self.post("--text", text)
        self.assertEqual(set(row), COMMON | {"text"})
        self.assertIs(type(row["version"]), int)
        self.assertEqual((row["version"], row["role"], row["provider"], row["task_id"], row["text"]),
                         (1, LEAD, PLAIN, TASK, text))
        self.assertTrue(row["run_id"].strip())
        self.assertRegex(row["timestamp"], r"^\d{4}-\d\d-\d\dT.*(?:Z|[+-]\d\d:\d\d)$")
        again = self.post("--text", text)
        self.assertNotEqual(again["run_id"], row["run_id"])

    def test_fm_237_post_text_file(self):
        cwd = self.root / "別 作業"  # i18n fixture
        path = cwd / ".local/tasks/所見 文.md"  # i18n fixture
        data = "所見の本文\n追加行\n".encode()  # i18n fixture
        write(path, data)
        write(self.root / path.relative_to(cwd), b"wrong cwd")
        path.chmod(0o400)
        self.addCleanup(path.chmod, 0o600)
        before = snapshot(cwd)
        for source in (path, path.relative_to(cwd)):
            row = self.post("--text-file", source, cwd=cwd)
            self.assertEqual(row["text"].encode(), data)
            self.assertEqual(set(row), COMMON | {"text"})
        self.assertEqual(snapshot(cwd), before)

    def test_fm_238_post_to_pair(self):
        for source in (("--text", SECRET), ("--text-file", self.prompt)):
            row = self.post(*source, *TO)
            self.assertEqual(set(row), COMMON | {"text", "to_role", "to_provider"})
            self.assertEqual((row["role"], row["provider"], row["to_role"], row["to_provider"]),
                             (LEAD, PLAIN, DEV, CLAUDE))
            self.assertEqual(row["text"], SECRET)

    def test_fm_239_post_paths(self):
        self.project_at(self.project)
        logs = {(): self.log, ("--project", self.project): self.project / LOG}
        for (options, log), role, provider in itertools.product(logs.items(), ROLES, PROVIDERS):
            row = self.post("--text", "body", *options, path=log, role=role, provider=provider)
            self.assertEqual((row["role"], row["provider"]), (role, provider))
            for path in logs.values():
                self.assertEqual(path.exists(), path == log)
            log.unlink()
        # An omitted --root resolves from the CLI location, and --project . from the current directory.
        self.invoke("post", "--role", LEAD, "--provider", PLAIN, "--task-id", TASK,
                    "--text", "omitted", "--project", ".", cwd=self.project)
        self.assertEqual([row["text"] for row in self.rows(self.project / LOG)], ["omitted"])
        self.assertFalse(self.log.exists())
        alternate = self.ws.sandbox / "explicit"
        alternate.mkdir()
        self.post("--text", "another root", root=alternate, path=alternate / LOG)
        self.assertFalse(self.log.exists())

    def test_fm_247_post_required(self):
        valid = self.post_args("--text", SECRET)
        for flag, values in (("--role", ("", "unknown", "Tech-Lead", "pm")),
                             ("--provider", ("", "unknown", "Codex")), ("--task-id", ())):
            i = valid.index(flag)
            self.rejected(valid[:i] + valid[i + 2:], flag, 2)
            for value in values:
                self.rejected(valid[:i + 1] + [value] + valid[i + 2:], flag, 2)
            if values:
                self.rejected(valid[:i] + [flag + "=--"] + valid[i + 2:], flag, 2)
        for task in ("", " \t"):
            self.reject_post(("--text", SECRET), "--task-id", task=task)

    def test_fm_248_post_text_exclusive(self):
        guard = protect_reads(self.prompt)
        for options in ((), TO, ("--text",), ("--text-file",),
                        ("--text", SECRET, "--text-file", self.prompt),
                        ("--text-file", self.prompt, "--text", SECRET),
                        ("--text", "", "--text-file", self.prompt)):
            self.reject_post(options, "--text", 2, guard)

    def test_fm_249_post_arguments(self):
        self.project_at(self.project)
        guard = protect_reads(self.prompt)
        base = ("--text", SECRET, "--project", self.project, *TO)
        for flag, values in (("--text", (SECRET, "different")), ("--project", (self.project, "other")),
                             ("--role", (LEAD, QA)), ("--provider", (PLAIN, CODEX)),
                             ("--task-id", (TASK, "OTHER-1")), ("--to-role", (DEV, QA)),
                             ("--to-provider", (CLAUDE, CODEX))):
            for value in values:
                self.reject_post((*base, flag, value), DUPLICATE, 2, guard)
        self.reject_post(("--text-file", self.prompt, "--text-file", self.prompt), DUPLICATE, 2, guard)
        for options, reason in ((("--tex", SECRET), "--text?"), (("--text-f", self.prompt), "--text"),
                                (("--text", SECRET, "--to-r", DEV, "--to-provider", CLAUDE), "--to-r"),
                                (("--text", SECRET, "extra"), "extra"),
                                (("--text", SECRET, "--", "child"), "child")):
            self.reject_post(options, reason, 2, guard)

    def test_fm_250_post_to_invalid(self):
        for given, missing in ((TO[:2], "--to-provider"), (TO[2:], "--to-role")):
            self.reject_post(("--text", SECRET, *given), missing)
        for role in ("pm", "", "unknown", "Implementer"):
            self.reject_post(("--text", SECRET, "--to-role", role, *TO[2:]), "--to-role", 2)
        for provider in ("", "unknown", "Codex"):
            self.reject_post(("--text", SECRET, *TO[:2], "--to-provider", provider), "--to-provider", 2)
        for options in ((*TO[:2], "--to-provider=--"), ("--to-role=--", *TO[2:])):
            self.reject_post(("--text", SECRET, *options), "--to-", 2)

    def test_fm_251_post_text_invalid(self):
        for expression, reason in (
                ("''", BLANK), (r"' \r\n\t'", BLANK), (r"'\u3000\n'", BLANK), (r"'\ufeff'", BLANK),
                (repr(SECRET) + r" + '\0end'", "(?i)nul"),
                (repr(SECRET) + r" + '\udcff'", r"(?i)utf.?8|character|surrogate|encod"),
                (f"{SECRET!r}.ljust({LIMIT + 1}, 'x')", SIZE),
                # The character count is within the limit, but the UTF-8 byte count exceeds it.
                (rf"'\u754c' * {LIMIT // 3 + 1}", SIZE)):
            err = self.reject_post(("--text", PLACE), reason, setup=inject(expression))
            self.assertIn("--text", err)
            self.assertNotRegex(err, r"\u754c{2}|(?:\\u754c){2}")

    def test_fm_252_post_file_content(self):
        code = r"(?i)utf.?8|character|encoding"
        for data, reason in (
                (b"", BLANK), (b"\r\n \t", BLANK), ("\u3000\n".encode(), BLANK),
                ("\ufeff".encode(), BLANK), (SECRET.encode() + b"\xff", code),
                (SECRET.encode() + b"\xe3\x81", code), ("所見".encode("utf-16"), code),  # i18n fixture
                (SECRET.encode() + b"\0end", "(?i)nul"),
                (SECRET.encode().ljust(LIMIT + 1, b"x"), SIZE),
                ("界".encode() * (LIMIT // 3 + 1), SIZE)):  # i18n fixture
            self.prompt.write_bytes(data)
            self.reject_file(self.prompt, reason)

    def test_fm_253_post_file_kind(self):
        guard = protect_reads(self.prompt)
        for path in ("", "   ", "missing", self.root, "missing/file", "request.txt/file",
                     "request.txt/", "request.txt/.", "missing/../request.txt", "request.txt/../request.txt"):
            self.reject_file(path, setup=guard)
        if os.name == "nt":
            self.reject_file("NUL")
            return
        fifo = self.root / "fifo"
        os.mkfifo(fifo)
        self.reject_file(fifo, setup=protect_reads(fifo))
        with socket.socket(socket.AF_UNIX) as listener:
            cwd = Path.cwd()
            try:
                os.chdir(self.root)  # stay within the sockaddr_un length limit
                listener.bind("socket")
            finally:
                os.chdir(cwd)
            self.reject_file("socket", setup=protect_reads(self.root / "socket"))
        self.reject_file(os.devnull, setup=protect_reads(os.devnull))

    def test_fm_254_post_file_read_failure(self):
        self.existing_log()
        self.reject_file(self.prompt, r"(?i)read|permission|denied|access", setup="""
def deny(name, args):
    if name == 'open' and str(args[0]).endswith('request.txt'):
        raise PermissionError(13, 'permission denied')
sys.addaudithook(deny)
""")
        err = self.reject_file(self.prompt, r"(?i)\bread|input/output|I/O", setup="fault = True\n" + READ_PROBE)
        self.assertIn("READ_PROBE", err)
        # Only the byte appended by the probe may change.
        err = self.rejected(self.post_args("--text-file", self.prompt), r"(?i)changed|size",
                            setup="fault = False\n" + READ_PROBE, append=b"y")
        self.assertIn("READ_PROBE", err)
        self.prompt.write_bytes(SECRET.encode())
        err = self.reject_file(self.prompt, r"(?i)link|changed|replaced", setup="""
source = os.stat('request.txt')
original_fstat = os.fstat
def linked_after_read(fd):
    info = original_fstat(fd)
    if not os.path.samestat(info, source) or os.lseek(fd, 0, os.SEEK_CUR) < source.st_size:
        return info
    os.write(2, b'AFTER_READ ')
    class Linked:
        st_nlink = 2
        def __getattr__(self, name):
            return getattr(info, name)
    return Linked()
os.fstat = linked_after_read
""")
        self.assertIn("AFTER_READ", err)
        # Replace the file with another one after the checks and just before it is opened.
        (self.root / "replacement").write_bytes(b"private-input-marker swapped")
        log = self.log.read_bytes()
        proc = self.invoke(*self.post_args("--text-file", self.prompt), expected=1, setup="""
done = False
def swap(name, args):
    global done
    if name == 'open' and not done and str(args[0]).endswith('request.txt'):
        done = True
        os.replace('replacement', 'request.txt')
sys.addaudithook(swap)
""")
        self.assertFalse((self.root / "replacement").exists(), "The file was not replaced")
        self.assertRegex(proc.stderr, r"(?i)changed|replaced")
        self.assertNotIn(SECRET, proc.stdout + proc.stderr)
        self.assertEqual(self.log.read_bytes(), log)
        if os.name == "posix" and os.geteuid() != 0:
            self.prompt.chmod(0)
            try:
                proc = self.invoke(*self.post_args("--text-file", self.prompt), expected=1)
            finally:
                self.prompt.chmod(0o600)
            self.assertRegex(proc.stderr, r"(?i)read|permission|denied|access")
            self.assertEqual(self.log.read_bytes(), log)

    def test_fm_255_post_file_boundary(self):
        outside = self.ws.sandbox / (self.root.name + "-outside") / "secret"
        write(outside, SECRET.encode())
        relative = Path(os.path.relpath(outside, self.root))
        guard = protect_reads(self.prompt, outside)
        for path in (outside, relative, relative.parent / ".." / outside.parent.name / "secret"):
            err = self.reject_file(path, r"--text-file", setup=guard)
            # The fixture path itself contains "outside" and "workspace", so ignore it.
            self.assertRegex(err.replace(str(path), ""), r"(?i)outside|workspace|root|within")
        other = self.root / "alias"
        os.link(self.prompt, other)
        for path in (self.prompt, other):
            self.reject_file(path, r"(?i)link", setup=guard)
        other.unlink()
        folder = self.root / "real"
        write(folder / self.prompt.name, SECRET.encode())
        if os.name == "nt":
            junction = self.root / "junction"
            subprocess.run(["cmd", "/c", "mklink", "/J", junction, folder],
                           check=True, capture_output=True, cwd=self.root)
            self.reject_file(junction / self.prompt.name)
        self.ws.require_links()
        links = {self.root / "leaf": self.prompt, self.root / "broken": self.root / "missing",
                 self.root / "escape": outside, self.ws.sandbox / "back": self.prompt, other: folder}
        for link, target in links.items():
            link.symlink_to(target, target_is_directory=target == folder)
        guard = protect_reads(self.prompt, outside, folder / self.prompt.name)
        for path in (*list(links)[:-1], other / self.prompt.name, other / ".." / self.prompt.name):
            self.reject_file(path, setup=guard)

    def test_fm_256_post_log_collision(self):
        project = "my-oss/Caf\u00e9"
        self.project_at(self.root / project)
        for base, options, alias in (
                (self.root, (), str(LOG).upper()),
                (self.root / project, ("--project", project), Path("my-oss/Cafe\u0301") / LOG)):
            path = base / LOG
            write(path, SECRET.encode())
            path.chmod(0o600)
            for name in (path, os.path.relpath(path, self.root), alias, path.parent):
                self.reject_post((*options, "--text-file", name), "--text-file", setup=protect_reads(path))
            path.unlink()
            path.parent.rmdir()
            path.parent.write_bytes(SECRET.encode())
            self.reject_post((*options, "--text-file", path.parent), r"(?i)live|log|directory")

    def test_fm_257_post_log_links(self):
        source = self.ws.sandbox / "source"
        write(source / LOG, jsonl(event("private-log-entry")))
        reason = r"(?i)link|log|live|stream|local"

        def check():
            for options in (("--text", SECRET), ("--text-file", self.prompt)):
                self.reject_post(options, reason)

        for entry in (LOG.parent.parent, LOG.parent, LOG):
            path = self.root / entry
            path.parent.mkdir(parents=True, exist_ok=True)
            if entry == LOG:
                path.mkdir()
                check()
                path.rmdir()
                os.link(source / LOG, path)
                check()
                path.unlink()
            else:
                path.touch()
                check()
                path.unlink()
            self.ws.require_links()
            for target in (source / entry, self.root / "broken"):
                path.symlink_to(target, target_is_directory=entry != LOG)
                check()
                path.unlink()

    def test_fm_258_post_log_permissions(self):
        for options in (("--text", SECRET), ("--text-file", self.prompt)):
            self.post(*options, setup="os.umask(0)")
            if os.name == "posix":  # Windows ACLs are an approved limitation
                self.assertEqual(stat.S_IMODE(self.log.stat().st_mode) & ~0o600, 0)
                for bit in (0o040, 0o020, 0o010, 0o004, 0o002, 0o001):
                    self.log.chmod(0o600 | bit)
                    self.reject_post(options, r"(?i)permission|chmod")
                self.log.chmod(0o600)
            self.log.unlink()

    def test_fm_259_post_log_race(self):
        self.ws.require_links()
        target = self.ws.sandbox / "outside.jsonl"
        target.write_bytes(b"outside-original\n")
        target.chmod(0o600)
        setup = f"""
done = False
def swap(name, args):
    global done
    if name == 'open' and not done and str(args[0]).endswith('stream.jsonl'):
        done = True
        if os.path.lexists(args[0]):
            os.unlink(args[0])
        os.symlink({str(target)!r}, args[0])
sys.addaudithook(swap)
"""
        for exists in (False, True):
            self.log.parent.mkdir(parents=True, exist_ok=True)
            if exists:
                self.existing_log()
            proc = self.invoke(*self.post_args("--text", SECRET), expected=1, setup=setup)
            self.assertTrue(self.log.is_symlink(), "The log was not replaced")
            self.assertEqual(target.read_bytes(), b"outside-original\n")
            self.assertTrue(proc.stderr.strip())
            self.assertNotIn(SECRET, proc.stdout + proc.stderr)
            self.assertFalse(proc.stdout.strip())
            self.log.unlink()

    def test_fm_262_post_no_leak(self):
        path = self.root / "private-filename"
        path.write_bytes(SECRET.encode())
        before = snapshot(self.ws.sandbox)
        for options in (("--text", SECRET), ("--text-file", path)):
            proc = self.invoke(*self.post_args(*options))
            self.assertEqual(proc.stdout.strip(), f"[INFO] Posted to: {self.log}")
            self.assertNotIn(SECRET, proc.stderr)
            data = self.log.read_bytes()
            self.assertEqual(data.count(SECRET.encode()), 1)
            self.assertNotIn(b"private-filename", data)
            log = self.log.relative_to(self.ws.sandbox)
            self.assertEqual(snapshot(self.ws.sandbox).keys() - before.keys(),
                             {log, log.parent, log.parent.parent})
            self.log.unlink()
        self.existing_log()
        deny = """
def deny(name, args):
    if name == 'open' and str(args[0]).endswith('stream.jsonl'):
        raise PermissionError(13, 'permission denied')
sys.addaudithook(deny)
"""
        # rejected also checks that stdout is empty and stderr does not contain the body.
        for options in (("--text", SECRET), ("--text-file", path)):
            self.reject_post(options, r"(?i)log|permission|denied|stream", setup=deny)
            self.reject_post((*options, *TO[:2]), "--to-provider")

    def test_fm_264_post_size_boundary(self):
        for size in (1, LIMIT - 1, LIMIT):
            text = "%" if size == 1 else "x" * (size - 3) + "終"  # i18n fixture
            expression = "'%'" if size == 1 else rf"'x' * {size - 3} + '\u7d42'"
            self.prompt.write_bytes(text.encode())
            for options, setup in ((("--text-file", self.prompt), ""),
                                   (("--text", PLACE), inject(expression))):
                row = self.post(*options, setup=setup)
                self.assertTrue(row["text"] == text, f"{options[0]}: the body of {size} bytes differs")
                for mode in VIEWS:
                    self.assertEqual(self.view(mode).count(text), 1, f"{mode}: {size}")
                self.log.unlink()

    def test_fm_265_post_text_preserved(self):
        for text in ('先頭\n\n\t"引用"\\😀', '\ufeffBOM\r\n改行\r\n', '末尾LF\n',  # i18n fixture
                     "\n\nleading newlines", "'$HOME' `x`"):
            self.prompt.write_bytes(text.encode())
            for options in (("--text", text), ("--text-file", self.prompt)):
                self.assertEqual(self.post(*options)["text"], text)
                for mode in VIEWS:
                    out = self.view(mode)
                    for line in text.splitlines():
                        self.assertIn(line.strip(), out)
                self.log.unlink()

    def test_fm_266_post_text_hyphen(self):
        for text in ("-done", "- item 1", "---\nheading", f"--role={QA}", f"--role={QA} topic", "--to-role"):
            self.assertEqual(self.post(f"--text={text}")["text"], text)
            before = snapshot(self.ws.sandbox)
            proc = self.invoke(*self.post_args("--text", text), expected=(0, 2))
            if proc.returncode:
                self.assertIn("--text", proc.stderr)
                self.assertEqual(snapshot(self.ws.sandbox), before)
            else:
                row = self.rows()[-1]
                self.assertEqual((row["text"], row["role"]), (text, LEAD))
                self.assertNotIn("to_role", row)
            self.prompt.write_bytes(text.encode())
            self.assertEqual(self.post("--text-file", self.prompt)["text"], text)
        # Old argparse turns a -- value into an empty list. Either record the string or reject it.
        before = snapshot(self.ws.sandbox)
        proc = self.invoke(*self.post_args("--text=--"), expected=(0, 1, 2))
        if proc.returncode:
            self.assertIn("--text", proc.stderr)
            self.assertEqual(snapshot(self.ws.sandbox), before)
        else:
            self.assertEqual(self.rows()[-1]["text"], "--")

    def test_fm_269_post_parallel(self):
        texts = {f"post-{i}:" + str(i) * 16000 for i in range(6)}
        code = "import sys\nfrom pathlib import Path\nprint('started', flush=True)\n" + WAIT + "print('finished')"
        with ExitStack() as stack:
            run = stack.enter_context(self.running(self.run_args(code=code)))
            try:
                self.wait_until(run, lambda: self.log.exists() and b"started" in self.log.read_bytes())
                posts = [stack.enter_context(self.running(self.post_args("--text", text))) for text in texts]
                for proc in posts:
                    _, err = proc.communicate(timeout=TIMEOUT)
                    self.check_exit(proc, 0, err.decode())
                self.assertIsNone(run.poll())
            finally:
                (self.root / "go").touch()
            _, err = run.communicate(timeout=TIMEOUT)
            self.check_exit(run, 0, err.decode())
        rows = self.rows()
        messages = [row for row in rows if row["type"] == "message"]
        self.assertEqual(len(messages), len(texts))
        self.assertEqual({row["text"] for row in messages}, texts)
        self.assertEqual(len({row["run_id"] for row in rows}), len(texts) + 1)
        self.check_run([row for row in rows if row["type"] != "message"])

    def test_fm_270_post_write_failure(self):
        self.existing_log()
        if os.name == "posix":
            self.prompt.write_bytes(SECRET.encode() * 2000)
            self.reject_file(self.prompt, r"(?i)\blog\b|writ|size", setup="""
import resource, signal
signal.signal(signal.SIGXFSZ, signal.SIG_IGN)
resource.setrlimit(resource.RLIMIT_FSIZE, (4096, resource.getrlimit(resource.RLIMIT_FSIZE)[1]))
""")
        partial = self.log.read_bytes() + b'{"version": 1, "text": "'
        self.log.write_bytes(partial)
        self.invoke(*self.post_args("--text", "post after repair"))
        data = self.log.read_bytes()
        self.assertTrue(data.startswith(partial + b"\n"))
        added = data[len(partial) + 1:]
        self.assertEqual(added.count(b"\n"), 1)
        self.assertEqual(json.loads(added)["text"], "post after repair")
        self.assertIn("post after repair", self.view("compact"))

    def test_fm_276_cli_help(self):
        self.assertRegex(self.invoke("--help").stdout.replace("\r\n", "\n"), r"(?m)^\s+post\s")
        run = self.invoke("run", "--help").stdout.replace("\r\n", "\n")
        usage = run.partition("\n\n")[0]
        for flag in FROM[::2]:
            self.assertIn(flag, usage)
            self.assertGreater(run.count(flag), usage.count(flag), f"{flag} has no description")
        post = self.invoke("post", "--help").stdout
        for flag in ("--project", "--role", "--provider", "--task-id", "--text", "--text-file",
                     "--to-role", "--to-provider", "--root"):
            self.assertRegex(post, re.escape(flag) + r"(?![\w-])")

    def test_fm_279_post_error_wording(self):
        def check(options, *terms, setup=""):
            err = self.reject_post(options, ".", setup=setup)
            for term in terms:
                self.assertIn(term, err)
            self.assertNotRegex(err, r"(?i)prompt")

        for data in (b"", b"\xff", b"a\0b", b"x" * (LIMIT + 1)):
            self.prompt.write_bytes(data)
            check(("--text-file", self.prompt), "--text-file")
        self.prompt.write_bytes(SECRET.encode())
        outside = self.ws.sandbox / "outside"
        outside.write_bytes(b"outside")
        for path in ("", "missing", self.root, "request.txt/", "request.txt/child", outside):
            check(("--text-file", path), "--text-file")
        alias = self.root / "alias"
        os.link(self.prompt, alias)
        check(("--text-file", alias), "--text-file")
        alias.unlink()
        self.existing_log()
        check(("--text-file", self.log), "--text-file")
        for expression in ("''", r"' \n'", r"'a\0b'", r"'\udcff'", f"'x' * {LIMIT + 1}"):
            check(("--text", PLACE), "--text", setup=inject(expression))
        if os.name == "posix":
            self.log.chmod(0o644)
            for options in (("--text", SECRET), ("--text-file", self.prompt)):
                check(options, "stream.jsonl")

    def test_fm_284_post_project_paths(self):
        outside = self.project_at(self.ws.sandbox / "outside")
        self.project_at(self.project)
        for base in (outside, self.root, self.project, self.root / "no-agents"):
            write(base / LOG, jsonl(event("private-log-entry")))
            (base / LOG).chmod(0o600)
        bad = self.root / "file"
        bad.touch()
        reason = r"(?i)root|project|path|AGENTS"
        sources = (("--text", SECRET), ("--text-file", self.prompt))
        for path in ("", " ", self.root, ".", outside, "../outside", "absent", "no-agents",
                     "absent/../my-oss/sample", "file/../my-oss/sample"):
            for source in sources:
                self.reject_post((*source, "--project", path), reason)
        for root in ("", " ", bad, self.root / "absent", "file/..", "absent/.."):
            self.reject_post(sources[0], reason, root=root)


class TimelineView(PostCase):
    def test_fm_240_view_prompt_from(self):
        write(self.log, jsonl(event("with sender\nsecond line", type="prompt", from_role=LEAD, from_provider=PLAIN),
                              event("without sender", type="prompt")))
        for mode in VIEWS:
            self.assertEqual(bodies(self.view(mode)),
                             [f"{ARROW} Prompt: with sender", "    second line",
                              f"[{DEV} / {CLAUDE}] Prompt: without sender"], mode)
            self.assertRegex(self.once("--view", mode, tty=True),
                             r"\x1b\[34m\[\d\d:\d\d:\d\d\] " + re.escape(ARROW) + r"\x1b\[0m Prompt: with sender")

    def test_fm_241_view_message(self):
        long = "長文" * 500  # i18n fixture
        write(self.log, jsonl(said("no recipient"), addressed("with recipient\nsecond line"), said(long)))
        for mode in VIEWS:
            self.assertEqual(bodies(self.view(mode)), [
                f"[{LEAD} / {PLAIN}] Message: {TASK} no recipient",
                f"{ARROW} Message: {TASK} with recipient", "    second line",
                f"[{LEAD} / {PLAIN}] Message: {TASK} {long}"], mode)
            colored = self.once("--view", mode, tty=True)
            self.assertRegex(colored, r"\x1b\[95m\[\d\d:\d\d:\d\d\] " + re.escape(ARROW)
                             + r"\x1b\[0m Message: " + TASK + " with recipient")

    def test_fm_242_three_party_timeline(self):
        self.prompt.write_bytes(b"request body")
        code = CAPTURE + "print('child progress', flush=True)\n" + WAIT + "print('child reply')"
        with self.follow("--from-start") as tick:
            self.assertFalse(tick().strip())
            with self.running(self.run_args("--prompt-file", self.prompt, *FROM, code=code)) as run:
                try:
                    self.wait_until(run, lambda: self.log.exists()
                                    and b"child progress" in self.log.read_bytes())
                    self.post("--text", "interim decision", *TO)
                    out = tick()
                    self.assertIsNone(run.poll(), "The display must not wait for run to end")
                finally:
                    (self.root / "go").touch()
                _, err = run.communicate(timeout=TIMEOUT)
                self.check_exit(run, 0, err.decode())
            tokens = ("request body", "child progress", "interim decision")
            self.assertEqual(re.findall("|".join(tokens), out), list(tokens))
            self.assertIn(f"[{LEAD} / {PLAIN} -> {DEV} / {PLAIN}] Prompt:", out)
            self.assertIn(f"{ARROW} Message: {TASK} interim decision", out)
            self.assertRegex(tick(), r"(?s)child reply.*End:")

    def test_fm_260_view_sanitize_message(self):
        row = self.post("--text", "posted-body" + UNSAFE + "\n[fake header]", *TO)
        self.assertEqual(row["text"], "posted-body" + UNSAFE + "\n[fake header]")
        with self.log.open("ab") as f:
            f.write(jsonl(said("speech-body" + UNSAFE, role=UNSAFE, provider=UNSAFE, task_id="ID" + UNSAFE,
                               timestamp=UNSAFE),
                          said("target-body" + UNSAFE, to_role=DEV + UNSAFE, to_provider=UNSAFE),
                          event("request-body" + UNSAFE, type="prompt", from_role=LEAD + UNSAFE,
                                from_provider=UNSAFE),
                          event("later-body")))
        for mode, (tty, flags) in itertools.product(VIEWS, ((False, ()), (True, ()), (True, ("--no-color",)))):
            proc = self.invoke("watch", "--root", self.root, "--once", "--view", mode, *flags,
                               setup=f"sys.stdout.isatty = lambda: {tty}")
            for token in ("posted-body", "speech-body", "target-body", "request-body", "later-body"):
                self.assertIn(token, proc.stdout)
            out = (proc.stdout + proc.stderr).replace("\r\n", "\n")
            self.assertNotIn("\x1b[999m", out)
            if tty and not flags:
                out = re.sub(r"\x1b\[[0-9;]*m", "", out)
            self.assertNotRegex(out, r"[\x00-\x08\x0b-\x1f\x7f-\x9f\u202a-\u202e\u2066-\u2069]")
            self.assertNotRegex(out, r"(?m)^\[fake header\]")

    def test_fm_261_message_fake_header(self):
        body = ["body begins", FAKE, "", FAKE + " repeated"]
        for row in (said("\n".join(body)), addressed("\n".join(body)),
                    event("\n".join(body), type="prompt", from_role=LEAD, from_provider=PLAIN)):
            write(self.log, jsonl(row, end(0)))
            for mode in VIEWS:
                lines = self.view(mode).splitlines()
                self.assertEqual(len(lines), len(body) + 1)
                self.assertTrue(lines[0].endswith(" " + body[0]))
                self.assertEqual(lines[1:-1], ["    " + line for line in body[1:]])
                self.assertRegex(lines[-1], r"^\[.*End: .*" + TASK)

    def test_fm_263_view_broken_pair(self):
        # A single field counts as a record, and null counts as a wrong type.
        role, provider = "{}_role", "{}_provider"
        broken = [{role: LEAD}, {provider: PLAIN}, {role: None, provider: None},
                  {role: 1, provider: PLAIN}, {role: LEAD, provider: ["x"]},
                  {role: "unknown", provider: PLAIN}, {role: LEAD, provider: "Codex"}]
        body = "body of a broken record"
        for side, make, label, note in (
                ("from", lambda **f: event(body, type="prompt", **f), "Prompt:", "(note: invalid sender record)"),
                ("to", lambda **f: said(body, **f), "Message:", "(note: invalid recipient record)")):
            rows = [make(**{key.format(side): value for key, value in pair.items()}) for pair in broken]
            write(self.log, jsonl(*rows, event("later message")))
            for mode in VIEWS:
                lines = bodies(self.view(mode))
                self.assertEqual(len(lines), len(rows) + 1)
                for pair, row, line in zip(broken, rows, lines):
                    self.assertTrue(line.startswith(f"[{row['role']} / {row['provider']}] {label} "), line)
                    self.assertNotIn("->", line)
                    self.assertIn(note, line, pair)
                    self.assertTrue(line.endswith(" " + body), line)
                    self.assertEqual(TASK in line, side == "to", line)
                self.assertNotIn("note:", lines[-1])

    def test_fm_267_message_between_continued(self):
        write(self.log, jsonl(event("first half"), addressed("interruption", run_id="post-1"),
                              event("second-", summary="continued"), event("half", summary="continued")))
        for mode in VIEWS:
            lines = bodies(self.view(mode))
            own = f"[{DEV} / {CLAUDE}] "
            self.assertEqual(lines[:2], [own + "first half", f"{ARROW} Message: {TASK} interruption"])
            self.assertEqual(len(lines), 3)
            self.assertTrue(lines[2].startswith(own) and lines[2].endswith("second-half"), lines[2])

    def test_fm_268_message_not_handoff(self):
        report = encoded(payload())
        rows = [said(report, provider=provider) for provider in PROVIDERS]
        write(self.log, jsonl(*rows, event("previous text"), said("do not join", run_id="fixture", summary="continued"),
                              event("next text")))
        for mode in VIEWS:
            lines = bodies(self.view(mode))
            self.assertEqual(len(lines), 6)
            for provider, line in zip(PROVIDERS, lines):
                self.assertEqual(line, f"[{LEAD} / {provider}] Message: {TASK} {report}")
            self.assertEqual(lines[3], f"[{DEV} / {CLAUDE}] previous text")
            self.assertRegex(lines[4], rf"^\[{LEAD} / {PLAIN}\] Message:.*do not join$")
            self.assertEqual(lines[5], f"[{DEV} / {CLAUDE}] next text")

    def test_fm_271_view_message_malformed(self):
        missing = said("")
        del missing["text"]
        data = jsonl(missing, *(said(value, to_role=DEV, to_provider=CLAUDE) for value in (None, 7, ["x"])),
                     said("valid post"))
        write(self.log, data)
        for mode in VIEWS:
            proc = self.invoke("watch", "--once", "--view", mode, "--no-color")
            self.assertEqual(bodies(proc.stdout), [f"[{LEAD} / {PLAIN}] Message: {TASK} valid post"])
            self.assertRegex(proc.stderr, r"(?i)warning.*\b4\b")
            self.assertEqual(self.log.read_bytes(), data)

    def test_fm_281_legacy_view_exact(self):
        # Fix the v2.6 output. This is the only new CLI test that passes before the implementation.
        self.ws.env["TZ"] = "UTC0"
        source = '{"file_path": "input.py"}'
        write(self.log, jsonl(
            event("", type="start"), event("request body\nsecond line", type="prompt"), event("speech"),
            event("internal", type="status", summary="system: init"), event("-continues", summary="continued"),
            tool("Read", source), event("success details", type="tool_result", tool="Read"),
            event("failure details", type="tool_result", tool="Read", is_error=True),
            event("public summary", type="status", summary="thinking"), event("outage", type="error"), end(7)))
        head = f"[18:04:05] [{DEV} / {CLAUDE}] "
        start, prompt = head + f"Start: {TASK}\n", head + "Prompt: request body\n    second line\n"
        failure = head + "Result: (failed) Read failure details\n"
        tail = head + "Error: outage\n" + head + f"End: (failed) {TASK} (exit code 7, 0.1s)\n"
        expected = {
            "compact": start + prompt + head + "speech-continues\n" + head + "Read input.py\n" + failure
            + head + "Thinking: public summary\n" + tail,
            "chat": start + prompt + head + "speech-continues\n" + tail,
            "raw": start + prompt + head + "speech\n" + head + "Status: system: init internal\n"
            + head + "-continues\n" + head + f"Tool: Read {source}\n" + head + "Result: Read success details\n"
            + failure + head + "Status: thinking public summary\n" + tail,
        }
        for mode in VIEWS:
            self.assertEqual(self.view(mode), expected[mode], mode)

    def test_fm_282_post_leading_newline_indent(self):
        text = f"\n{FAKE}\nmiddle line\n{FAKE} last"
        for options, header in (((), f"[{LEAD} / {PLAIN}]"), (TO, ARROW)):
            self.assertEqual(self.post("--text", text, *options)["text"], text)
            self.post("--text", "next post")
            for mode in VIEWS:
                lines = self.view(mode).splitlines()
                self.assertEqual(bodies(lines[0])[0].rstrip(), f"{header} Message: {TASK}")
                self.assertEqual(lines[1:-1], ["    " + line for line in text.split("\n")[1:]])
                self.assertEqual(bodies(lines[-1]), [f"[{LEAD} / {PLAIN}] Message: {TASK} next post"])
            self.log.unlink()

    def test_fm_283_three_party_round_trip_views(self):
        self.post("--text", "shared direction")
        self.prompt.write_bytes(b"full request")
        reply = jsonl({"type": "assistant", "message": {"id": "m1", "content": [
            {"type": "text", "text": "child speech"},
            {"type": "tool_use", "id": "t1", "name": "Read", "input": {"file_path": "target.py"}},
            {"type": "tool_use", "id": "t2", "name": "StructuredOutput", "input": payload()},
        ]}}, result(payload()))
        self.invoke(*self.run_args("--prompt-file", self.prompt, *FROM, provider=CLAUDE,
                                   code=CAPTURE + f"sys.stdout.buffer.write({reply!r})"))
        self.post("--text", "approval decision", *TO)
        rows = self.rows()
        self.assertEqual((rows[0]["type"], rows[-1]["type"]), ("message", "message"))
        self.assertIn("child speech", contents(rows, "text"))
        data = self.log.read_bytes()
        for mode in VIEWS:
            out = self.view(mode)
            talk = ["shared direction", "full request", "child speech", "target.py", "Verify the next step",
                    "approval decision"]
            pattern = "|".join(map(re.escape, talk))
            if mode == "chat":
                talk.remove("target.py")
            self.assertEqual(re.findall(pattern, out), talk, mode)
            lines = bodies(out)
            for line in (f"[{LEAD} / {PLAIN}] Message: {TASK} shared direction", f"{ARROW} Prompt: full request",
                         f"[{DEV} / {CLAUDE}] child speech", f"{ARROW} Message: {TASK} approval decision"):
                self.assertEqual(lines.count(line), 1, f"{mode}: {line}")
            self.assertEqual(f"Reply: {TASK}" in out, mode != "raw")
            self.assertEqual(self.log.read_bytes(), data)


if __name__ == "__main__":
    unittest.main()
