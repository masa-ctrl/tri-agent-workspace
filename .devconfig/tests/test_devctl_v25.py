"""QA-V25-001 / v2.5-FM-1. English CLI contracts with isolated UTF-8 inputs."""

import json
import os
import re
import subprocess
import unittest
from unittest.mock import patch

import test_devctl_v2 as v2
import test_devctl_v24 as live


JAPANESE = re.compile(
    r"[\u3000-\u303f\u3040-\u30ff\u31f0-\u31ff\u3400-\u9fff\uf900-\ufaff"
    r"\uff01-\uff60\uff61-\uff9f\U00020000-\U000323af]"
)


class EnglishCLI(live.LiveCase):
    def setUp(self):
        super().setUp()
        self.ws.env.update(LC_ALL="C", LANG="C", LANGUAGE="C", PYTHONUTF8="1")

    def english(self, *texts):
        for text in texts:
            self.assertNotRegex(text, JAPANESE)

    def diagnostic(self, proc, pattern):
        self.english(proc.stdout, proc.stderr)
        self.assertRegex(proc.stderr, "(?i)" + pattern)

    def test_fm_169_help(self):
        for args in ((), ("bootstrap",), ("new-project",), ("sync-skills",),
                     ("team",), ("team", "show"), ("doctor",), ("run",), ("watch",)):
            proc = self.invoke(*args, "--help")
            self.english(proc.stdout, proc.stderr)
            self.assertRegex(proc.stdout, r"(?i)usage:.*devctl\.py")
            self.assertIn("--help", proc.stdout)
            self.assertNotRegex(proc.stdout, r"--(?:lang(?:uage)?|locale)\b")
        bad = self.invoke("new-project", "my-oss/app", "--team", "standard",
                          "--team", "standard", expected=(1, 2))
        self.diagnostic(bad, r"--team")
        self.assertFalse((self.root / "my-oss").exists())

    def test_fm_170_new_project(self):
        args = ("new-project", v2.PROJECT, "--skill-mode", "copy")
        before = v2.snapshot(self.root)
        eof = self.invoke(*args, expected=1)
        self.assertEqual(v2.snapshot(self.root), before)
        self.diagnostic(eof, r"input|stdin|non-interactive")
        self.assertRegex(eof.stdout, r"(?i)description|describe")

        proc = self.invoke(*args, "--non-interactive")
        self.english(proc.stdout, proc.stderr)
        self.assertRegex(proc.stdout, r"(?i)creat|generat")
        self.assertIn("team show", proc.stdout)
        roles = [f".tri-agent/roles/{role}.md" for role in live.ROLES]
        for name in (*v2.FILES, *roles):
            self.english(v2.read(self.project / name))
        before = v2.snapshot(self.root)
        duplicate = self.invoke(*args, "--non-interactive", expected=1)
        self.assertEqual(v2.snapshot(self.root), before)
        self.assertFalse(duplicate.stdout.strip())
        self.diagnostic(duplicate, r"already exists|exists|in use")

    def test_fm_171_bootstrap(self):
        original = b"private rules\n"
        (self.root / "AGENTS.md").write_bytes(original)
        proc = self.invoke("bootstrap", "--skill-mode", "copy")
        self.ws.assert_skills(self.root, "copy")
        backups = self.root / ".local/backups"
        self.assertIn(original, [p.read_bytes() for p in backups.rglob("*") if p.is_file()])
        self.diagnostic(proc, r"backup|backed up|back up")
        self.assertRegex(proc.stdout, r"(?i)copy|copied")
        self.assertRegex(proc.stdout, r"(?i)skill")
        self.assertIn("AGENTS.md", proc.stdout)

    def test_fm_172_sync_skills(self):
        self.project.mkdir(parents=True)
        deny = "def deny(*args, **kwargs): raise PermissionError('permission denied')\nos.symlink = deny"
        proc = self.invoke("sync-skills", v2.PROJECT, "--skill-mode", "auto", setup=deny)
        self.ws.assert_copied()
        self.diagnostic(proc, r"symlink|link")
        self.assertRegex(proc.stderr, r"(?i)copy|copied|copying")
        self.assertRegex(proc.stdout, r"(?i)skill")
        before = v2.snapshot(self.root)
        bad = self.invoke("sync-skills", v2.PROJECT, "--all", expected=(1, 2))
        self.assertEqual(v2.snapshot(self.root), before)
        self.diagnostic(bad, r"--all")

    def test_fm_173_doctor(self):
        self.ws.create("--skill-mode", "copy")
        for missing, status in ((None, "ok"), (".codex/config.toml", "warning"), ("CLAUDE.md", "error")):
            if missing:
                (self.project / missing).unlink()
            before = v2.snapshot(self.root)
            code = int(status == "error")
            plain = self.invoke("doctor", v2.PROJECT, expected=code)
            proc = self.invoke("doctor", v2.PROJECT, "--json", expected=code)
            self.assertEqual(v2.snapshot(self.root), before)
            report = json.loads(proc.stdout)
            self.fixture.check_report(proc, status)
            self.english(plain.stdout, plain.stderr, proc.stderr, json.dumps(report, ensure_ascii=False))
            self.assertRegex(plain.stdout, r"(?i)errors?")
            if missing:
                detail = [c["details"] for c in report["checks"] if c["status"] == status]
                self.assertIn(missing.split("/")[-1], str(detail))
                self.assertRegex(str(detail), r"(?i)missing|not found|does not exist|absent|required")

    def test_fm_174_team_show(self):
        self.ws.create("--skill-mode", "copy")
        args = ("team", "show", v2.PROJECT)
        before = v2.snapshot(self.root)
        plain = self.invoke(*args)
        machine = self.invoke(*args, "--json")
        self.assertEqual(v2.snapshot(self.root), before)
        self.english(plain.stdout, plain.stderr, machine.stderr)
        self.assertRegex(plain.stdout, r"(?i)provider|service")
        self.assertRegex(plain.stdout, r"(?i)session")
        self.assertEqual(set(json.loads(machine.stdout)["roles"]), set(live.ROLES))
        local = self.project / ".local/team.local.json"
        local.write_text('{"version":2,"roles":{}}', encoding="utf-8")
        before = v2.snapshot(self.root)
        bad = self.invoke(*args, "--json", expected=1)
        self.assertEqual(v2.snapshot(self.root), before)
        self.assertFalse(bad.stdout.strip())
        self.diagnostic(bad, r"version")
        self.assertIn(local.name, bad.stderr)

    def test_fm_175_run(self):
        args = self.run_args("--handoff-out", self.out, provider=live.CODEX, code="print('plain')")
        proc = self.invoke(*args, expected=1)
        self.assertFalse(self.out.exists())
        self.assertNotIn("plain", proc.stdout)
        rows = self.records()
        self.check_run(rows, provider=live.CODEX)
        errors = [row["text"] for row in rows if row["type"] == "error"]
        self.assertTrue(errors)
        self.english(*errors)
        self.diagnostic(proc, r"handoff|agent_message|response")
        before = v2.snapshot(self.root)
        bad = self.invoke(*self.run_args(task=" "), expected=(1, 2))
        self.assertEqual(v2.snapshot(self.root), before)
        self.diagnostic(bad, r"task[-_ ]?id")

    def test_fm_176_watch_labels(self):
        events = [
            live.event("", type="start"), live.event("", type="tool_use", tool="Read"),
            live.event("", type="tool_result", summary="finished"),
            live.event("pending", type="status"), live.event("problem", type="error", is_error=True),
            live.event("", type="end", exit_code=7, duration_ms=1500),
        ]
        live.write(self.log, live.jsonl(*events) + b"{broken\n")
        before = v2.snapshot(self.root)
        proc = self.invoke("watch", "--once", "--from-start", "--no-color", "--view", "raw")
        self.assertEqual(v2.snapshot(self.root), before)
        self.english(proc.stdout, proc.stderr)
        self.assertNotIn("\x1b", proc.stdout)
        labels = ("Start:", "Tool:", "Result:", "Status:", "Error:", "End:")
        values = (live.TASK, "Read", "finished", "pending", "problem", live.TASK)
        lines = proc.stdout.splitlines()
        self.assertEqual(len(lines), len(labels))
        for line, label, value in zip(lines, labels, values):
            self.assertRegex(line, r"\[implementer / claude-code\]\s+" + label + r"\s+.*" + value)
        self.assertRegex(lines[-1], r"\b7\b")

    def test_fm_177_unicode_round_trip(self):
        payload = "検証データ"  # i18n fixture
        self.ws.create("--description", payload, "--skill-mode", "copy")
        self.assertIn(payload, v2.read(self.project / "README.md"))
        child = "import sys; print(sys.argv[1]); print(sys.argv[1], file=sys.stderr)"
        raw = self.root / "raw.txt"
        proc = self.invoke(*self.run_args("--raw-out", raw, code=child, args=(payload,)))
        self.assertEqual(raw.read_text(encoding="utf-8"), payload + "\n")
        rows = self.records()
        self.check_run(rows)
        self.assertIn(payload, live.contents([r for r in rows if r.get("stream") == "stderr"]))
        shown = self.once("--no-color")
        self.assertEqual(shown.count(payload), 2)
        # An adjacent URL must stop at the delimiter before the local path.
        separators = "（「『【、。："  # i18n fixture
        self.fixture.paths(("https://example.invalid/a" + sep + "/home/example" for sep in separators),
                           "error")

        # Separate external errors from the surrounding framework messages.
        denied = self.project / ".local/cache"
        scandir = os.scandir

        def deny_cache(path="."):
            if str(path) == str(denied):
                raise PermissionError(13, payload, str(path))
            return scandir(path)

        before = v2.snapshot(self.root)
        with patch("os.scandir", deny_cache):
            scan = self.fixture.inject("doctor", self.project, "--json")
        failure = subprocess.CompletedProcess(["git"], 1, "", "fatal: " + payload)
        with patch("subprocess.run", return_value=failure):
            git = self.fixture.inject("doctor", self.project, "--json")
        self.assertEqual(v2.snapshot(self.root), before)
        external = [self.fixture.check_report(scan, "error", payload),
                    self.fixture.check_report(git, "error", "fatal: " + payload)]
        self.english(proc.stdout, proc.stderr, shown.replace(payload, ""),
                     *(detail.replace(payload, "") for detail in external))


if __name__ == "__main__":
    unittest.main()
