"""QA-V24-001 / v2.4-FM-1. Exercise the isolated CLI with Python mock children."""

from contextlib import contextmanager, ExitStack
from datetime import datetime
import itertools
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time
import unittest

import test_devctl_v2 as v2
import test_devctl_v21 as v21


ROLES = ("tech-lead", "implementer", "qa-spec-controller")
PLAIN, CLAUDE, CODEX = PROVIDERS = ("antigravity", "claude-code", "codex")
TYPES = ("start", "text", "tool_use", "tool_result", "status", "error", "end")
LOG = Path(".local/live/stream.jsonl")
TASK = "QA-LIVE-1"
TIMEOUT = 20
MARK = "from pathlib import Path; Path('child-started').touch()"


def jsonl(*items):
    return b"".join((json.dumps(x, ensure_ascii=False) + "\n").encode() for x in items)


def event(text, **fields):
    return dict({"version": 1, "timestamp": "2026-01-02T03:04:05+09:00",
                 "role": ROLES[1], "provider": CLAUDE, "task_id": TASK,
                 "run_id": "fixture", "type": "text", "text": text}, **fields)


def result(obj, error=False):
    return {"type": "result", "is_error": error, "structured_output": obj,
            "result": '{"wrong":true}', "session_id": "outer"}


def item(kind, action="completed", number=0, **fields):
    return {"type": "item." + action, "item": dict(type=kind, id=f"item_{number}", **fields)}


def message(text):
    return item("agent_message", text=text)


def contents(events, *kinds):
    return "".join(e.get(key, "") for e in events if not kinds or e["type"] in kinds
                   for key in ("tool", "text", "summary"))


def write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)


def cli_args(ws, *args, setup=""):
    # Use the copied entry point even for fault injection and simulated TTYs.
    prefix = [sys.executable, "-B"]
    if setup:
        code = "import os, runpy, sys, time\n" + setup + "\nsys.argv.pop(0)\nrunpy.run_path(sys.argv[0], run_name='__main__')"
        prefix += ["-c", code]
    return [*prefix, ws.cli, *args]


class LiveCase(unittest.TestCase):
    def setUp(self):
        self.fixture = v21.DevctlContract()
        self.addCleanup(self.fixture.doCleanups)
        self.fixture.setUp()
        self.ws = self.fixture.ws
        self.root, self.project = self.ws.root, self.ws.project
        self.log = self.root / LOG
        self.out = self.root / "report.json"
        self.ws.env.pop("PYTHONUNBUFFERED", None)
        self.ws.env.pop("NO_COLOR", None)
        self.ws.env["QA_SECRET"] = "private-environment-value"

    def project_at(self, path):
        write(path / "AGENTS.md", b"QA fixture")
        return path

    def run_args(self, *options, provider=PLAIN, role=ROLES[1], task=TASK,
                 code=MARK, args=(), root=None, command=None):
        child = [sys.executable, "-c", code, *args] if command is None else command
        return ["run", "--root", self.root if root is None else root, "--role", role,
                "--provider", provider, "--task-id", task, *options, "--", *child]

    def check_exit(self, proc, expected, stderr):
        self.assertNotIn("Traceback", stderr)
        # Argparse also returns 2 for missing subcommands. Distinguish those from bad arguments.
        self.assertNotRegex(stderr, r"invalid choice: ['\"](?:run|watch)['\"]")
        self.assertIn(proc.returncode, expected if isinstance(expected, tuple) else (expected,), stderr)

    def invoke(self, *args, expected=0, data=b"", cwd=None, setup=""):
        proc = subprocess.run(cli_args(self.ws, *args, setup=setup), input=data, capture_output=True,
                              env=self.ws.env, cwd=cwd or self.root, timeout=TIMEOUT)
        proc.stdout = proc.stdout.decode()
        proc.stderr = proc.stderr.decode()
        self.check_exit(proc, expected, proc.stderr)
        return proc

    def reject(self, args, reason, usage=False):
        before = v2.snapshot(self.ws.sandbox)
        proc = self.invoke(*args, expected=(1, 2) if usage else 1)
        self.assertRegex(proc.stderr, "(?i)" + reason)
        self.assertFalse(proc.stdout.strip())
        for token in ("private-log-entry", "private-link-target"):
            self.assertNotIn(token, proc.stderr)
        self.assertEqual(v2.snapshot(self.ws.sandbox), before, args)

    def records(self, path=None):
        data = (path or self.log).read_bytes()
        self.assertTrue(data.endswith(b"\n"), "Incomplete final line")
        rows = []
        for line in data.decode().split("\n")[:-1]:
            e = json.loads(line)
            self.assertIsInstance(e, dict)
            self.assertIs(type(e["version"]), int)
            self.assertEqual(e["version"], 1)
            ts = e["timestamp"]
            self.assertIsNotNone(datetime.fromisoformat(ts.replace("Z", "+00:00")).utcoffset())
            for key in ("run_id", "task_id"):
                self.assertIsInstance(e[key], str)
                self.assertTrue(e[key].strip())
            self.assertIn(e["type"], TYPES)
            self.assertIn(e["role"], ROLES)
            self.assertIn(e["provider"], PROVIDERS)
            for key in ("text", "tool", "summary"):
                if key in e:
                    self.assertIsInstance(e[key], str)
            if "stream" in e:
                self.assertIn(e["stream"], ("stdout", "stderr"))
            if "is_error" in e:
                self.assertIs(type(e["is_error"]), bool)
            rows.append(e)
        return rows

    def check_run(self, rows, provider=PLAIN, role=ROLES[1], task=TASK, exit_code=0):
        self.assertTrue(rows)
        self.assertEqual({(e["role"], e["provider"], e["task_id"]) for e in rows},
                         {(role, provider, task)})
        self.assertEqual(len({e["run_id"] for e in rows}), 1)
        kinds = [e["type"] for e in rows]
        self.assertEqual((kinds[0], kinds[-1]), ("start", "end"))
        self.assertEqual((kinds.count("start"), kinds.count("end")), (1, 1))
        end = rows[-1]
        self.assertIs(type(end["exit_code"]), int)
        self.assertEqual(end["exit_code"], exit_code)
        self.assertIs(type(end["duration_ms"]), int)
        self.assertGreaterEqual(end["duration_ms"], 0)

    def emit(self, data, *options, provider=PLAIN, exit_code=0, expected=None,
             cwd=None, path=None, role=ROLES[1], setup=""):
        """Send large inputs through stdin to avoid argument length limits."""
        path = path or self.log
        before = self.records(path) if path.exists() else []
        code = "import sys; sys.stdout.buffer.write(sys.stdin.buffer.read()); sys.exit(%d)" % exit_code
        args = self.run_args(*options, provider=provider, role=role, code=code)
        proc = self.invoke(*args, expected=exit_code if expected is None else expected,
                           data=data, cwd=cwd, setup=setup)
        for line in data.decode().splitlines():
            if line.strip():
                self.assertNotIn(line, proc.stdout, "run forwarded child output")
        rows = self.records(path)
        self.assertEqual(rows[:len(before)], before)
        added = rows[len(before):]
        self.check_run(added, provider, role, exit_code=exit_code)
        self.assertNotIn(added[0]["run_id"], {e["run_id"] for e in before})
        if expected == 1 and exit_code == 0:
            self.assertRegex(proc.stderr, r"(?i)handoff|extract|output|save|json|result|agent_message|structured")
            self.assertIn("error", [e["type"] for e in added])
            self.assertFalse(os.path.lexists(self.out))
        return added

    def once(self, *args, tty=False):
        before = v2.snapshot(self.ws.sandbox)
        proc = self.invoke("watch", "--root", self.root, "--once", *args,
                           setup="sys.stdout.isatty = lambda: True" if tty else "")
        self.assertEqual(v2.snapshot(self.ws.sandbox), before)
        if not tty or "--no-color" in args:
            self.assertNotIn("\x1b", proc.stdout)
        return proc.stdout

    @contextmanager
    def running(self, args, *, setup="", stdout=subprocess.PIPE):
        proc = subprocess.Popen(cli_args(self.ws, *args, setup=setup), cwd=self.root,
                                env=self.ws.env, stdin=subprocess.PIPE, stdout=stdout,
                                stderr=subprocess.PIPE)
        try:
            yield proc
        finally:
            if proc.poll() is None:
                proc.kill()
            proc.communicate(timeout=TIMEOUT)

    def wait_until(self, proc, ready):
        deadline = time.monotonic() + TIMEOUT
        while not ready():
            if proc.poll() is not None:
                self.fail(f"CLI exited before waiting ({proc.returncode}): {proc.stderr.read().decode()}")
            if time.monotonic() > deadline:
                self.fail("No progress while waiting")
            time.sleep(0.01)

    @contextmanager
    def follow(self, *options):
        # Synchronize at each poll boundary. os.write leaves the Python stdout buffer intact.
        setup = """
def poll(seconds):
    os.write(1, b'\\x00')
    if not sys.stdin.buffer.readline():
        raise KeyboardInterrupt
time.sleep = poll
"""
        capture = self.ws.sandbox / "watch.out"
        args = ["watch", "--root", self.root, "--poll-interval", "0.025", *options]
        with capture.open("wb") as sink, self.running(args, setup=setup, stdout=sink) as proc:
            offset = 0

            def tick():
                nonlocal offset
                if offset:
                    proc.stdin.write(b"next\n")
                    proc.stdin.flush()
                self.wait_until(proc, lambda: b"\0" in capture.read_bytes()[offset:])
                chunk = capture.read_bytes()[offset:]
                offset += len(chunk)
                return chunk[:-1].decode()

            yield tick
            _, err = proc.communicate(timeout=TIMEOUT)
            self.check_exit(proc, 130, err.decode())
            self.assertNotIn(b"Traceback", capture.read_bytes())


class LiveContract(LiveCase):
    def test_fm_128_run_workspace(self):
        # Initially omit --root to exercise resolution relative to the CLI.
        self.invoke("run", "--role", ROLES[1], "--task-id", TASK, "--provider", PLAIN,
                    "--", sys.executable, "-c", "print('最初')", cwd=self.ws.sandbox)  # i18n fixture
        first = self.records()
        self.check_run(first)
        self.assertIn("最初", contents(first))  # i18n fixture
        prefix = self.log.read_bytes()
        second = self.emit(b"second\n")
        self.assertIn("second", contents(second))
        self.assertTrue(self.log.read_bytes().startswith(prefix))
        prefix = self.log.read_bytes()
        code = """
from pathlib import Path
import sys, time
Path(sys.argv[1]).touch()
limit = time.monotonic() + 15
while not Path("go").exists():
    if time.monotonic() > limit:
        sys.exit(3)
    time.sleep(.01)
for i in range(100):
    print(f"{sys.argv[1]}-{i:03d}!", flush=True)
"""
        names = ("left", "right")
        with ExitStack() as stack:
            workers = [stack.enter_context(self.running(self.run_args(code=code, args=[name])))
                       for name in names]
            try:
                for name, proc in zip(names, workers):
                    self.wait_until(proc, (self.root / name).exists)
            finally:
                (self.root / "go").touch()
            for proc in workers:
                output, err = proc.communicate(timeout=TIMEOUT)
                self.check_exit(proc, 0, err.decode())
                self.assertNotRegex(output, rb"(left|right)-\d+!")
        self.assertTrue(self.log.read_bytes().startswith(prefix))
        rows = self.records()
        run_ids = {e["run_id"] for e in rows}
        self.assertEqual(len(run_ids), 4)
        for name in names:
            ids = {e["run_id"] for e in rows if name + "-" in contents([e])}
            self.assertEqual(len(ids), 1)
            group = [e for e in rows if e["run_id"] in ids]
            self.check_run(group)
            self.assertEqual(re.findall(r"(?:left|right)-\d+!", contents(group)),
                             [f"{name}-{i:03d}!" for i in range(100)])

    def test_fm_129_run_project(self):
        self.project_at(self.project)
        other = self.project_at(self.root / "other")
        path = self.project / LOG
        for role, provider in itertools.product(ROLES, PROVIDERS):
            self.emit(b"sample\n", "--project", v2.PROJECT, role=role, provider=provider, path=path)
        data = jsonl(result({"saved": True}))
        self.emit(data, "--project", self.project, "--raw-out", "raw", "--handoff-out", "saved",
                  provider=CLAUDE, cwd=other, path=path)
        self.assertEqual((other / "raw").read_bytes(), data)
        self.assertEqual(json.loads((other / "saved").read_text(encoding="utf-8")), {"saved": True})
        self.emit(b"dot\n", "--project", ".", cwd=self.project, path=path)
        alternate = self.ws.sandbox / "explicit"
        alt_project = self.project_at(alternate / v2.PROJECT)
        before = path.read_bytes()
        self.invoke(*self.run_args("--project", v2.PROJECT, root=alternate, code="print('alternate')"))
        self.assertIn("alternate", contents(self.records(alt_project / LOG)))
        self.assertEqual(path.read_bytes(), before)
        self.assertFalse((other / LOG).exists())
        self.assertFalse(self.log.exists())
        with self.subTest("alias"):
            self.ws.require_links()
            alias = self.root / "alias"
            alias.symlink_to(self.project, target_is_directory=True)
            self.emit(b"alias\n", "--project", alias, path=path)

    def test_fm_130_run_arguments(self):
        valid = self.run_args()
        for flag, values in (("--role", ("unknown", "Implementer")),
                             ("--provider", ("missing", "Codex")), ("--task-id", ("", "  "))):
            i = valid.index(flag)
            term = flag[2:] + "|role|provider|task"
            self.reject(valid[:i] + valid[i+2:], term, usage=True)
            for value in values:
                self.reject(valid[:i+1] + [value] + valid[i+2:], term, usage=True)
        i = valid.index("--")
        for args in (valid[:i], valid[:i+1], valid[:i] + valid[i+1:]):
            self.reject(args, r"--|command", usage=True)
        self.reject(self.run_args("--handoff-out", self.out), "antigravity|handoff", usage=True)

    def test_fm_131_run_argv(self):
        args = ["空 白", "a'\"b", "改\n行", "$(touch expanded)", "; echo x > injected",  # i18n fixture
                "$QA_SECRET", "--role", "--root", "private-argument"]
        stdin = "非公開の依頼文\n次の行".encode()  # i18n fixture
        code = """
import json, sys
from pathlib import Path
Path("received").write_bytes(json.dumps(sys.argv[1:]).encode())
Path("request").write_bytes(sys.stdin.buffer.read())
print("child-output-token")
"""
        before = v2.snapshot(self.root)
        proc = self.invoke(*self.run_args(code=code, args=args), data=stdin)
        self.assertNotIn("child-output-token", proc.stdout)
        self.assertEqual(json.loads((self.root / "received").read_bytes()), args)
        self.assertEqual((self.root / "request").read_bytes(), stdin)
        rows = self.records()
        self.check_run(rows)
        start = json.dumps(rows[0], ensure_ascii=False)
        for secret in ("private-argument", "QA_SECRET", self.ws.env["QA_SECRET"], "非公開",  # i18n fixture
                       "child-output-token", "sys.stdin", sys.executable):
            self.assertNotIn(secret, start)
        after = v2.snapshot(self.root)
        new = after.keys() - before.keys()
        self.assertFalse({Path("expanded"), Path("injected")} & new)
        for path in new - {LOG}:
            if after[path][0] == "file":
                self.assertNotIn(b"child-output-token", after[path][1], path)

    def reject_pair(self, project=None, root=None):
        options = [] if project is None else ["--project", project]
        args = ["watch", "--once", "--root", self.root if root is None else root]
        if project is not None:
            args.append(project)
        reason = r"root|project|path|link|file|directory|AGENTS|local|live|stream"
        self.reject(self.run_args(*options, root=root), reason)
        self.reject(args, reason)

    def test_fm_132_live_paths(self):
        outside = self.project_at(self.ws.sandbox / "outside")
        self.project_at(self.project)
        for base in (outside, self.root, self.project, self.root / "no-agents"):
            write(base / LOG, jsonl(event("private-log-entry")))
        bad = self.root / "file"
        bad.touch()
        for path in ("", " ", self.root, outside, "absent", "no-agents",
                     "absent/../" + v2.PROJECT, "file/../" + v2.PROJECT):
            self.reject_pair(project=path)
        for root in ("", " ", bad, self.root / "absent", "file/..", "absent/.."):
            self.reject_pair(root=root)

    def test_fm_133_stream_links(self):
        source = self.ws.sandbox / "source"
        write(source / LOG, jsonl(event("private-link-target")))
        for entry in (LOG.parent.parent, LOG.parent, LOG):
            path = self.root / entry
            path.parent.mkdir(parents=True, exist_ok=True)
            if entry == LOG:
                path.mkdir()
                self.reject_pair()
                path.rmdir()
            else:
                path.touch()
                self.reject_pair()
                path.unlink()
            with self.subTest(entry=entry):
                self.ws.require_links()
                for target in (source / entry, self.root / "broken"):
                    path.symlink_to(target, target_is_directory=entry != LOG)
                    try:
                        self.reject_pair()
                    finally:
                        path.unlink()
        with self.subTest("hardlink"):
            try:
                os.link(source / LOG, self.log)
            except (OSError, NotImplementedError) as exc:
                self.skipTest(f"hardlink unavailable: {exc}")
            self.reject_pair()
            self.assertTrue(self.log.samefile(source / LOG))

    def test_fm_134_output_protection(self):
        saved = self.root / "existing"
        saved.write_bytes(b"protected")
        directory = self.root / "dir"
        directory.mkdir()
        write(self.log, jsonl(event("preserve")))

        def check(target):
            for flag, other in (("--raw-out", "--handoff-out"), ("--handoff-out", "--raw-out")):
                args = self.run_args(other, self.out, flag, target, provider=CLAUDE)
                self.reject(args, r"raw|handoff|output|link|exist|overwrite|root|path|file|dir|outside|alias")

        for target in (saved, directory, self.ws.sandbox / "outside"):
            check(target)
        with self.subTest("symlinks"):
            self.ws.require_links()
            alias = self.root / "alias"
            alias.symlink_to(directory, target_is_directory=True)
            check(alias / "new")
            check(str(alias) + "/../new")
            for target in (saved, directory / "absent"):
                link = self.root / "link"
                link.symlink_to(target)
                check(link)
                link.unlink()

    def test_fm_135_output_collision(self):
        (self.root / "dir").mkdir()
        for existing in (False, True):
            if existing:
                write(self.log, jsonl(event("preserve")))
            for raw, handoff in ((self.out, self.out), (self.out, "dir/../report.json"),
                                 (LOG, self.out), (self.out, self.log)):
                self.reject(self.run_args("--raw-out", raw, "--handoff-out", handoff, provider=CLAUDE),
                            "raw|handoff|stream|same|duplicate|conflict|output|path|log|report")

    @contextmanager
    def live_run(self):
        code = """
from pathlib import Path
import sys, time
print("first-visible", flush=True)
limit = time.monotonic() + 15
while not Path("release").exists():
    if time.monotonic() > limit:
        sys.exit(9)
    time.sleep(.01)
print("last-visible")
"""
        before = len(self.records()) if self.log.exists() else 0
        with self.running(self.run_args(code=code)) as proc:
            try:
                def visible():
                    if not self.log.exists():
                        return False
                    data = self.log.read_bytes()
                    return data.endswith(b"\n") and any(
                        b"first-visible" in line for line in data.splitlines()[before:]
                    )

                self.wait_until(proc, visible)
                rows = self.records()[before:]
                self.assertEqual(rows[0]["type"], "start")
                self.assertIn("first-visible", contents(rows))
                self.assertNotIn("end", [e["type"] for e in rows])
                self.assertIsNone(proc.poll())
                yield
            finally:
                (self.root / "release").touch()
            output, err = proc.communicate(timeout=TIMEOUT)
            self.check_exit(proc, 0, err.decode())
            self.assertNotIn(b"first-visible", output)
            self.assertNotIn(b"last-visible", output)

    def test_fm_136_run_live_flush(self):
        with self.live_run():
            prefix = self.log.read_bytes()
        self.assertTrue(self.log.read_bytes().startswith(prefix))
        rows = self.records()
        self.check_run(rows)
        self.assertEqual(contents(rows).count("first-visible"), 1)
        self.assertEqual(contents(rows).count("last-visible"), 1)

    def test_fm_137_run_mixed_streams(self):
        raw = self.root / "raw.bin"
        data = ("冒頭\n\n{broken\n".encode() + b"bad-utf8:\xff\n" +  # i18n fixture
                b"x" * 2048 * 128 + b"\nstdout-tail")
        code = """
import sys
data = sys.stdin.buffer.read()
sys.stderr.buffer.write(b'warning-start\\n' + b'w' * 2048 * 128 + b'\\nwarning-end\\n')
sys.stderr.flush()
sys.stdout.buffer.write(data)
"""
        proc = self.invoke(*self.run_args("--raw-out", raw, code=code), data=data)
        self.assertNotRegex(proc.stdout, "冒頭|stdout-tail|warning-start|warning-end")  # i18n fixture
        self.assertEqual(raw.read_bytes(), data)
        rows = self.records()
        self.check_run(rows)
        output = contents([e for e in rows if e.get("stream") != "stderr"])
        errors = contents([e for e in rows if e.get("stream") == "stderr"])
        self.assertRegex(output, r"(?s)冒頭.*\{broken.*bad-utf8:.*stdout-tail")  # i18n fixture
        self.assertRegex(errors, r"(?s)warning-start.*warning-end")
        self.assertNotIn("warning-start", output)
        self.assertNotIn("stdout-tail", errors)

    def test_fm_138_claude_events(self):
        def stream(kind, **fields):
            return {"type": "stream_event", "event": dict(type=kind, **fields)}

        def delta(index, kind, **fields):
            return stream("content_block_delta", index=index, delta=dict(type=kind, **fields))

        tool = {"type": "tool_use", "id": "t1", "name": "StructuredOutput", "input": {}}
        items = [
            {"type": "system", "subtype": "init"},
            {"type": "rate_limit_event", "rate_limit_info": {"status": "allowed"}},
            stream("message_start", message={"id": "m1", "role": "assistant", "content": []}),
            stream("content_block_start", index=0, content_block={"type": "text", "text": ""}),
            delta(0, "text_delta", text="増分甲"), delta(0, "text_delta", text="増分乙"),  # i18n fixture
            stream("content_block_stop", index=0),
            stream("content_block_start", index=1, content_block=tool),
            delta(1, "input_json_delta", partial_json='{"partial":'),
            delta(1, "input_json_delta", partial_json="true}"),
            {"type": "assistant", "message": {"id": "m1", "content": [
                {"type": "text", "text": "増分甲増分乙"}, dict(tool, input={"partial": True})]}},  # i18n fixture
            stream("content_block_stop", index=1), stream("message_stop"),
            {"type": "user", "message": {"content": [
                {"type": "tool_result", "tool_use_id": "t1", "content": "tool-reply"}]}},
            {"type": "assistant", "message": {"id": "m2", "content": [
                {"type": "text", "text": "完成のみ"}]}},  # i18n fixture
            result({"final": True}),
        ]
        rows = self.emit(jsonl(*items), "--handoff-out", self.out, provider=CLAUDE)
        self.assertEqual(json.loads(self.out.read_bytes()), {"final": True})
        texts = [contents([e]) for e in rows if e["type"] == "text"]
        for token in ("増分甲", "増分乙", "完成のみ"):  # i18n fixture
            self.assertEqual("".join(texts).count(token), 1)
        self.assertLess(next(i for i, s in enumerate(texts) if "増分甲" in s),  # i18n fixture
                        next(i for i, s in enumerate(texts) if "増分乙" in s))  # i18n fixture
        self.assertIn("StructuredOutput", contents(rows, "tool_use"))
        self.assertIn("tool-reply", contents(rows, "tool_result"))
        kinds = [e["type"] for e in rows]
        self.assertGreaterEqual(kinds[:kinds.index("text")].count("status"), 2)
        self.assertEqual(kinds[-2], "status")
        failed = self.emit(jsonl(result({}, True)), provider=CLAUDE)
        self.assertIn("error", [e["type"] for e in failed])

    def test_fm_139_codex_events(self):
        change = {"changes": [{"path": "edit.txt", "kind": "update"}]}
        items = [
            {"type": "thread.started", "thread_id": "thread"},
            {"type": "turn.started"},
            item("reasoning", text="公開要約"),  # i18n fixture
            item("command_execution", "started", 1, command="echo sample", status="in_progress"),
            item("command_execution", "completed", 1, command="echo sample", status="completed",
                 aggregated_output="exec-reply", exit_code=0),
            item("file_change", "started", 2, status="in_progress", **change),
            item("file_change", "completed", 2, status="completed", **change),
            item("agent_message", number=3, text="本文"),  # i18n fixture
            {"type": "turn.completed", "usage": {"input_tokens": 10}},
            {"type": "turn.failed", "error": {"message": "turn-failure"}},
            {"type": "error", "message": "provider-failure"},
        ]
        rows = self.emit(b"WARNING: sample\n" + jsonl(*items), provider=CODEX)
        self.assertIn("WARNING: sample", contents(rows))
        self.assertIn("公開要約", contents(rows, "status", "text"))  # i18n fixture
        self.assertIn("本文", contents(rows, "text"))  # i18n fixture
        self.assertIn("echo sample", contents(rows, "tool_use"))
        self.assertIn("exec-reply", contents(rows, "tool_result"))
        self.assertIn("edit.txt", contents(rows, "tool_use", "tool_result"))
        kinds = [e["type"] for e in rows]
        self.assertEqual([k for k in kinds if k.startswith("tool_")],
                         ["tool_use", "tool_result"] * 2)
        self.assertGreaterEqual(kinds[:kinds.index("tool_use")].count("status"), 2)
        self.assertEqual(kinds[-4:], ["status", "error", "error", "end"])
        for msg in ("turn-failure", "provider-failure"):
            self.assertIn(msg, contents(rows, "error"))

    def test_fm_140_run_exit(self):
        rows = self.emit(b"")
        self.assertEqual([e["type"] for e in rows].count("end"), 1)
        code = 'import sys; print("only-diagnostic", file=sys.stderr)'
        proc = self.invoke(*self.run_args(code=code))
        self.assertNotIn("only-diagnostic", proc.stdout)
        stderr_rows = self.records()[len(rows):]
        self.check_run(stderr_rows)
        self.assertIn("only-diagnostic", contents([e for e in stderr_rows if e.get("stream") == "stderr"]))
        for status in (7, 42):
            rows = self.emit(b"last-bytes", exit_code=status)
            self.assertEqual(contents(rows).count("last-bytes"), 1)
            for provider, data in ((CLAUDE, result({})), (CODEX, message("{}"))):
                self.emit(jsonl(data) if status == 7 else b"invalid\n", "--handoff-out", self.out,
                          provider=provider, exit_code=status)
                self.assertFalse(os.path.lexists(self.out))

    def test_fm_141_run_io_failure(self):
        missing = self.root / "missing-executable"
        denied = self.root / "denied"
        denied.mkdir()
        for path in (missing, denied):
            proc = self.invoke(*self.run_args(command=[path]), expected=1)
            self.assertRegex(proc.stderr, "(?i)" + re.escape(path.name) + "|execute|launch|permission|access|denied")
        if self.log.exists():
            self.log.unlink()
        setup = """
def fail_open(name, args):
    if name == 'open' and str(args[0]).endswith('stream.jsonl'):
        raise PermissionError('denied stream.jsonl')
sys.addaudithook(fail_open)
"""
        proc = self.invoke(*self.run_args(), setup=setup, expected=1)
        self.assertRegex(proc.stderr, r"(?i)denied|stream\.jsonl|log")
        self.assertFalse((self.root / "child-started").exists())
        self.assertFalse(self.log.exists())
        with self.subTest("append"):
            try:
                import resource
            except ImportError:
                self.skipTest("RLIMIT_FSIZE unavailable")
            # Limit just the isolated CLI so start fits but the next large line fails.
            setup = """
import resource, signal
signal.signal(signal.SIGXFSZ, signal.SIG_IGN)
resource.setrlimit(resource.RLIMIT_FSIZE, (4096, resource.getrlimit(resource.RLIMIT_FSIZE)[1]))
"""
            code = """
from pathlib import Path
import os, time
Path('child-pid').write_text(str(os.getpid()))
print("payload" * 5000, flush=True)
time.sleep(1)
"""
            proc = self.invoke(*self.run_args(code=code), setup=setup, expected=1)
            self.assertRegex(proc.stderr, "(?i)stream|log|file|writ|output|size|I/O")
            pid = int((self.root / "child-pid").read_text())
            with self.assertRaises(ProcessLookupError):
                os.kill(pid, 0)

    def test_fm_142_claude_handoff(self):
        obj = {"担当": "検証", "detail": [None, True, 0]}  # i18n fixture
        candidate = {"type": "assistant", "message": {"content": [
            {"type": "tool_use", "name": "StructuredOutput", "input": {"earlier": True}}]}}
        self.emit(jsonl(candidate, result({"old": True}), result(obj)),
                  "--handoff-out", self.out, provider=CLAUDE)
        self.assertEqual(json.loads(self.out.read_text(encoding="utf-8")), obj)
        empty = self.root / "empty.json"
        self.emit(jsonl(result({})), "--handoff-out", empty, provider=CLAUDE)
        self.assertEqual(json.loads(empty.read_bytes()), {})

    def test_fm_143_claude_handoff_reject(self):
        partial = {"type": "assistant", "message": {"content": [
            {"type": "tool_use", "name": "StructuredOutput", "input": {"ok": True}}]}}
        inputs = [jsonl(partial), jsonl({"type": "result", "is_error": False, "result": "{}"}),
                  jsonl(result({}), {"type": "result", "structured_output": {}})]
        inputs.extend(jsonl(result({}), result(value)) for value in (None, [], "{}", 1, False))
        inputs.extend(jsonl(result({}), result({}, flag)) for flag in (True, None, 0, "", "false"))
        for data in inputs:
            self.emit(data, "--handoff-out", self.out, provider=CLAUDE, expected=1)

    def test_fm_144_codex_handoff(self):
        obj = {"text": "日本語\n二行目", "nested": [{}]}  # i18n fixture
        data = jsonl(message('{"old":true}'), item("reasoning", text="{}"),
                     item("agent_message", number=2, text=json.dumps(obj, ensure_ascii=False)),
                     {"type": "turn.completed", "usage": {"output_tokens": 3}})
        self.emit(data, "--handoff-out", self.out, provider=CODEX)
        self.assertEqual(json.loads(self.out.read_text(encoding="utf-8")), obj)
        empty = self.root / "empty.json"
        self.emit(jsonl(message("{}")), "--handoff-out", empty, provider=CODEX)
        self.assertEqual(json.loads(empty.read_bytes()), {})

    def test_fm_145_codex_handoff_reject(self):
        inputs = [jsonl(item("reasoning", text="{}"), {"type": "turn.completed"})]
        inputs.extend(jsonl(message("{}"), item("agent_message", number=1, text=value))
                      for value in ("OK", "{", "[]", "null", "0", "true", '"text"', "```json\n{}\n```", {}))
        for data in inputs:
            self.emit(data, "--handoff-out", self.out, provider=CODEX, expected=1)

    def test_fm_146_handoff_atomic(self):
        # Detect direct writes and inspect the file at publication by rename or link.
        setup = """
import json
def observe(name, args):
    if name == 'open' and os.path.basename(str(args[0])) == 'report.json' and args[2] & (os.O_WRONLY | os.O_RDWR):
        raise AssertionError('direct write to final path')
    if name in ('os.rename', 'os.link') and os.path.basename(str(args[1])) == 'report.json':
        with open(args[0], encoding='utf-8') as f:
            assert json.load(f) == {'complete': True}
        if fail:
            raise OSError('handoff publish denied')
sys.addaudithook(observe)
"""
        target = self.root / "reports"
        target.mkdir()
        self.out = target / self.out.name
        data = jsonl(result({"complete": True}))
        options = ("--handoff-out", self.out)
        self.emit(data, *options, provider=CLAUDE, expected=1, setup="fail = True\n" + setup)
        self.assertEqual(list(target.iterdir()), [])
        self.emit(data, *options, provider=CLAUDE, setup="fail = False\n" + setup)
        self.assertEqual(list(target.iterdir()), [self.out])
        saved = self.out.read_bytes()
        self.assertEqual(json.loads(saved), {"complete": True})
        self.reject(self.run_args(*options, provider=CLAUDE), "report|exist|overwrite|handoff|output")
        self.assertEqual(self.out.read_bytes(), saved)

    def test_fm_147_watch_once(self):
        self.project_at(self.project)
        for path, label in ((self.log, "root"), (self.project / LOG, "project")):
            write(path, jsonl(event(label + "-first"),
                              event(label + "-last", role=ROLES[2], provider=CODEX)))
        for args, label, excluded in (([], "root", "project"), ([v2.PROJECT], "project", "root")):
            for flags in ([], ["--from-start", "--no-color"]):
                out = self.once(*args, *flags)
                self.assertNotIn(excluded + "-first", out)
                for suffix in ("-first", "-last"):
                    self.assertEqual(out.count(label + suffix), 1)
                header = r"\[\d{2}:\d{2}:\d{2}\]\s+"
                self.assertRegex(out, "(?is)" + header + r"\[implementer / claude-code\].*?" +
                                 label + "-first.*?" + header + r"\[qa-spec-controller / codex\].*?" +
                                 label + "-last")
        self.assertRegex(self.once(tty=True), r"\x1b\[[0-9;]*m")
        self.assertIn("root-first", self.once("--no-color", tty=True))

    def test_fm_148_watch_missing(self):
        self.once()
        self.assertFalse(self.log.parent.exists())
        with self.follow() as tick:
            tick()
            self.assertFalse(self.log.parent.exists())
            write(self.log, jsonl(event("new-file")))
            self.assertEqual(tick().count("new-file"), 1)
        self.log.write_bytes(b"")
        self.once("--from-start")

    def test_fm_149_watch_follow(self):
        for options in ([], ["--from-start"]):
            write(self.log, jsonl(event("previous")))
            with self.follow(*options) as tick:
                self.assertEqual(tick().count("previous"), int(bool(options)))
                with self.log.open("ab") as log:
                    log.write(jsonl(event("appended")))
                out = tick()
                self.assertEqual(out.count("appended"), 1)
                self.assertNotIn("previous", out)
                with self.live_run():
                    self.assertEqual(tick().count("first-visible"), 1)
                out = tick()
                self.assertEqual(out.count("last-visible"), 1)
                self.assertNotIn("first-visible", out)
                self.assertNotRegex(tick(), "visible|previous|appended")
            (self.root / "release").unlink()

    def test_fm_150_watch_malformed(self):
        data = (jsonl(event("before-ok")) + b'\n{broken\n\xff\xfe\n' +
                jsonl(None, 3, [], "bad", {"type": "text"},
                      event("unknown", type="future"), event("after-ok")))
        write(self.log, data)
        out = self.once()
        self.assertRegex(out, "(?s)before-ok.*after-ok")
        with self.follow("--from-start") as tick:
            self.assertRegex(tick(), "(?s)before-ok.*after-ok")
            line = jsonl(event("完成まで待機"))  # i18n fixture
            split = line.index("完".encode()) + 1  # i18n fixture
            with self.log.open("ab", buffering=0) as log:
                log.write(line[:split])
                self.assertNotIn("完成", tick())  # i18n fixture
                log.write(line[split:])
                self.assertEqual(tick().count("完成まで待機"), 1)  # i18n fixture
                self.assertNotIn("完成", tick())  # i18n fixture

    def test_fm_151_watch_truncate(self):
        write(self.log, jsonl(event("original" * 100)))
        with self.follow("--from-start") as tick:
            self.assertIn("original", tick())
            self.log.write_bytes(b"")
            tick()
            self.log.write_bytes(jsonl(event("restart-first"), event("restart-next")))
            out = tick()
            self.assertNotIn("original", out)
            self.assertEqual(out.count("restart-first"), 1)
            self.assertEqual(out.count("restart-next"), 1)
            self.assertLess(out.index("restart-first"), out.index("restart-next"))
            self.assertNotIn("restart", tick())

    def test_fm_152_watch_sanitize(self):
        unsafe = ("\x1b[2J\x1b[H\x1b[999m\x1b]52;c;YQ==\x07\x1b]8;;https://example.invalid\x1b\\"
                  "\x1b]8;;\x1b\\\x07\r\b\x9b2J")
        write(self.log, jsonl(event("本文" + unsafe), event("実行", type="tool_use", tool=unsafe),  # i18n fixture
                              event("結果" + unsafe, type="tool_result", summary=unsafe),  # i18n fixture
                              event("失敗" + unsafe, type="error", is_error=True),  # i18n fixture
                              event("見出し", role=unsafe, provider=unsafe, timestamp=unsafe),  # i18n fixture
                              event("正常終了")))  # i18n fixture
        for tty, flags in ((False, []), (True, []), (True, ["--no-color"])):
            setup = f"sys.stdout.isatty = lambda: {tty}"
            proc = self.invoke("watch", "--root", self.root, "--once", "--view", "raw", *flags, setup=setup)
            out = proc.stdout + proc.stderr
            self.assertIn("本文", proc.stdout)  # i18n fixture
            self.assertIn("正常終了", proc.stdout)  # i18n fixture
            self.assertNotIn("\x1b[999m", out)
            if tty and not flags:
                out = re.sub(r"\x1b\[[0-9;]*m", "", out)
            self.assertNotRegex(out.replace("\r\n", "\n"), r"[\x00-\x08\x0b-\x1f\x7f-\x9f]")

    def test_fm_153_watch_interval(self):
        for interval in ("0", "-1", "bad", "NaN", "inf", "-inf"):
            self.reject(["watch", "--root", self.root, "--poll-interval=" + interval],
                        "poll-interval|interval", usage=True)
        write(self.log, jsonl(event("positive")))
        with self.follow("--from-start") as tick:
            self.assertIn("positive", tick())

    def test_fm_154_watch_interrupt(self):
        for created in (False, True):
            if created:
                write(self.log, jsonl(event("waiting")))
            before = v2.snapshot(self.root)
            with self.follow() as tick:
                tick()
            self.assertEqual(v2.snapshot(self.root), before)

    def test_fm_158_large_json_line(self):
        size = 256 * 1024 + 1
        text = "assistant-begin" + "a" * size + "本文末尾"  # i18n fixture
        reply = "tool-begin" + "b" * size + "結果末尾"  # i18n fixture
        obj = {"large": "c" * size + "報告末尾"}  # i18n fixture
        data = jsonl({"type": "assistant", "message": {"id": "large", "content": [
            {"type": "text", "text": text}, {"type": "tool_use", "id": "t", "name": "tool", "input": {}}]}},
            {"type": "user", "message": {"content": [
                {"type": "tool_result", "tool_use_id": "t", "content": reply}]}}, result(obj))
        self.assertTrue(all(len(line) > 256 * 1024 for line in data.splitlines()))
        rows = self.emit(data, "--handoff-out", self.out, provider=CLAUDE)
        self.assertTrue(text in contents(rows, "text"), "Missing assistant text")
        self.assertTrue(reply in contents(rows, "tool_result"), "Missing tool result")
        self.assertEqual(json.loads(self.out.read_text(encoding="utf-8")), obj)
        out = self.once("--view", "raw")
        self.assertIn("assistant-begin", out)
        self.assertIn("tool-begin", out)

    def test_fm_159_doctor_live_git_boundary(self):
        self.ws.create("--skill-mode", "copy")
        self.emit(b"live\n", "--project", self.project, path=self.project / LOG)
        self.fixture.doctor()
        self.ws.git("check-ignore", "-q", "--", LOG.as_posix())
        self.ws.git("add", "-f", "--", LOG.as_posix())
        self.fixture.doctor("error", LOG.as_posix())

    def test_fm_160_unicode_path_crlf(self):
        name = "my-oss/検証 app"  # i18n fixture
        path = self.project_at(self.root / name) / LOG
        data = jsonl(message("最初の行"), item("agent_message", number=1, text="末尾の行")).replace(b"\n", b"\r\n")  # i18n fixture
        rows = self.emit(data, "--project", name, provider=CODEX, path=path)
        for text in (contents(rows, "text"), self.once(name, "--from-start", "--no-color")):
            self.assertRegex(text, "(?s)最初の行.*末尾の行")  # i18n fixture
            self.assertNotIn("\ufffd", text)
            self.assertNotIn("\r", text.replace("\r\n", "\n"))
        self.assertFalse(self.log.exists())

    def test_fm_161_publish_and_revalidate(self):
        # Create a competitor just before exclusive creation and audit deletion attempts.
        collision = """
from pathlib import Path
existing = None
def observe(name, args):
    global existing
    if name == 'open' and existing is None and args[2] & os.O_EXCL:
        path = Path(args[0])
        if path.parent.name == 'collision':
            existing = path
            path.write_bytes(b'original')
    if name == 'os.remove' and existing is not None and Path(args[0]) == existing:
        print('unlink-existing', file=sys.stderr)
sys.addaudithook(observe)
"""

        def check(case):
            directory = self.root / case
            directory.mkdir()
            target = directory / self.out.name
            code = "import sys\n"
            if case == "revalidate":
                # Occupy the destination after preflight and before child exit.
                code += "with open(sys.argv[1], 'xb') as f: f.write(b'original')\n"
            code += "sys.stdout.buffer.write(sys.stdin.buffer.read())"
            args = self.run_args("--handoff-out", target, provider=CODEX, code=code, args=[target])
            before = len(self.records()) if self.log.exists() else 0
            proc = self.invoke(*args, data=jsonl(message('{"ok":true}')), expected=1,
                               setup=collision if case == "collision" else "")
            self.assertRegex(proc.stderr, r"(?i)handoff|sav|exist|overwrite")
            if case == "collision":
                self.assertNotIn("unlink-existing", proc.stderr)
                self.assertFalse(os.path.lexists(target))
                self.assertEqual([p.read_bytes() for p in directory.iterdir()], [b"original"])
            else:
                self.assertEqual(target.read_bytes(), b"original")
            rows = self.records()[before:]
            self.assertIn("error", [e["type"] for e in rows])
            self.check_run(rows, CODEX, exit_code=0)

        self.fixture.variants(("collision", "revalidate"), check)

    def test_fm_162_stream_and_handoff_edges(self):
        # Keep the write end open after exit as if a grandchild had inherited stdout.
        hold_pipe = """
import subprocess
spawn = subprocess.Popen
reader, writer = os.pipe()
def launch(*args, **kwargs):
    kwargs['stdout'] = writer
    child = spawn(*args, **kwargs)
    child.stdout = os.fdopen(reader, 'rb', buffering=0)
    return child
subprocess.Popen = launch
"""

        def check(case):
            if case == "claude":
                delta = {"type": "stream_event", "event": {
                    "type": "content_block_delta", "index": 0,
                    "delta": {"type": "text_delta", "text": "甲"}}}  # i18n fixture
                assistant = {"type": "assistant", "message": {
                    "id": "m1", "content": [{"type": "text", "text": "甲"}]}}  # i18n fixture
                rows = self.emit(jsonl(delta, assistant), provider=CLAUDE)
                self.assertEqual(contents(rows, "text"), "甲")  # i18n fixture
                return

            target = self.root / (case + ".json")
            data = jsonl(message('{"old":true}'))
            if case == "unfinished":
                data += jsonl(item("agent_message", "started", number=1))
            code = "import sys; sys.stdout.buffer.write(sys.stdin.buffer.read())"
            args = self.run_args("--handoff-out", target, provider=CODEX, code=code)
            before = len(self.records()) if self.log.exists() else 0
            proc = self.invoke(*args, data=data, expected=(0, 1),
                               setup=hold_pipe if case == "U6" else "")
            rows = self.records()[before:]
            self.check_run(rows, CODEX, exit_code=0)
            self.assertIn('{"old":true}', contents(rows, "text"))
            if case == "U6":
                self.assertRegex(proc.stderr, r"(?i)cut short|cut off|truncat|pipe|clos|read|drain")
            self.assertEqual((proc.returncode, os.path.lexists(target)), (1, False), proc.stderr)
            self.assertRegex(proc.stderr, r"(?i)handoff|agent_message|response|cut short|truncat|read")
            self.assertIn("error", [e["type"] for e in rows])

        self.fixture.variants(("claude", "unfinished", "U6"), check)

    def test_fm_163_watch_flush_and_overflow(self):
        # Distinguish the actual flush point from the end of the first poll.
        probe = """
flush = sys.stdout.flush
def mark():
    flush()
    os.write(1, b'\\x00')
def stop(seconds):
    os.write(1, b'\\x01')
    raise KeyboardInterrupt
sys.stdout.flush = mark
time.sleep = stop
"""

        def check(case):
            if case == "flush":
                labels = ["row-one", "row-two", "row-three"]
                write(self.log, jsonl(*(event(label, type="status") for label in labels)))
                proc = self.invoke("watch", "--root", self.root, "--from-start", "--no-color",
                                   "--view", "raw", setup=probe, expected=130)
                output, boundary, _ = proc.stdout.partition("\x01")
                self.assertTrue(boundary)
                batches = [part for part in output.split("\0")[:-1] if part.strip()]
                self.assertEqual([re.findall(r"row-\w+", part) for part in batches],
                                 [[label] for label in labels])
            else:
                end = event("", type="end", exit_code=0, duration_ms=10**312)
                write(self.log, jsonl(event("before-end"), end, event("after-end")))
                self.assertRegex(self.once("--no-color"), "(?s)before-end.*after-end")

        self.fixture.variants(("flush", "overflow"), check)

    def test_fm_164_watch_incomplete_truncate(self):
        complete = jsonl(event("old-complete"))
        original = complete + jsonl(event("unfinished-" + "x" * 4096))[:-1]
        replacement = jsonl(event("new-first-line"), event("new-second-line"))
        self.assertLess(len(complete), len(replacement))
        self.assertLess(len(replacement), len(original))
        write(self.log, original)
        with self.follow("--from-start") as tick:
            first = tick()
            self.assertEqual(first.count("old-complete"), 1)
            self.assertNotIn("unfinished", first)
            self.log.write_bytes(replacement)
            out = tick()
            self.assertNotRegex(out, "old-complete|unfinished")
            self.assertEqual(re.findall("new-(?:first|second)-line", out),
                             ["new-first-line", "new-second-line"])
            self.assertNotRegex(tick(), "old-complete|unfinished|new-")


if __name__ == "__main__":
    unittest.main()
