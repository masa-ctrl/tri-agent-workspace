"""QA-V21-001 / v2.1. Reuse only the v2 sandbox and CLI calls."""

import errno
import io
import json
import os
from pathlib import Path
import runpy
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import test_devctl_v2 as v2


TARGETS = (*v2.TARGETS, v2.CODEX)
MANIFEST = Path(".local/synced-skills.json")
FORBIDDEN = (*TARGETS, Path(".local"))


class DevctlContract(unittest.TestCase):
    def setUp(self):
        # Workspace copies .devconfig, so create the sandbox outside that source tree.
        self.ws = v2.Workspace()
        self.addCleanup(self.ws.doCleanups)
        with patch.object(tempfile, "tempdir", str(v2.CONFIG.parent)):
            self.ws.setUp()
        self.root = self.ws.root
        self.project = self.ws.project
        self.skills = self.ws.skills
        self.name = self.ws.names[0]

    def variants(self, inputs, check):
        """Exercise all inputs for one ID and count failures by method."""
        failures = []
        for item in inputs:
            try:
                check(item)
            except AssertionError as exc:
                failures.append(f"{item!r}: {exc}")
        if failures:
            self.fail("\n".join(failures))

    def reject(self, *args):
        before = v2.snapshot(self.root)
        result = self.ws.cli_result(*args, expected=(0, 1, 2))
        after = v2.snapshot(self.root)
        changed = sorted(str(k) for k in before.keys() | after.keys()
                         if before.get(k) != after.get(k))
        self.assertFalse(changed, f"Changes on rejection (exit {result.returncode}): {changed[:5]}")
        self.assertIn(result.returncode, (1, 2), result.stdout)
        message = result.stderr + result.stdout
        self.assertTrue(message.strip())
        self.assertNotIn("Traceback", message)

    def check_report(self, result, status, *markers):
        self.assertNotIn("Traceback", result.stderr)
        try:
            data = json.loads(result.stdout)
        except ValueError:
            self.fail(f"Invalid doctor --json output: {result.stdout} {result.stderr}")
        error = status == "error"
        self.assertEqual(result.returncode, int(error), (status, markers, data))
        self.assertIs(data["ok"], not error)
        self.assertIsInstance(data["errors"], list)
        self.assertEqual(bool(data["errors"]), error, data)
        self.assertIsInstance(data["checks"], list)
        states = {check["status"] for check in data["checks"]}
        self.assertIn(status, states, (markers, data))
        self.assertLessEqual(states, {"ok", "warning", "error"})
        if not error:
            self.assertNotIn("error", states)
        if status == "ok":
            self.assertEqual(states, {"ok"}, data)
        details = [c for c in data["checks"] if c["status"] == status]
        if error:
            details.extend(data["errors"])
        diagnostic = json.dumps(details, ensure_ascii=False).replace("\\\\", "/")
        for marker in markers:
            self.assertIn(str(marker), diagnostic)
        return diagnostic

    def doctor(self, status="ok", *markers, workspace=False):
        args = [] if workspace else [self.project]
        result = self.ws.cli_result("doctor", *args, "--json", expected=(0, 1))
        return self.check_report(result, status, *markers)

    def create(self):
        self.ws.create("--skill-mode", "copy")
        self.doctor()

    def test_fm_029_all_internal(self):
        for category, marker in (("my-oss", ".git"), ("experiments", "AGENTS.md")):
            base = self.root / category / "sample"
            base.mkdir(parents=True)
            (base / marker).touch()
        self.ws.devctl("sync-skills", "--all", "--skill-mode", "copy")
        for category in ("my-oss", "experiments"):
            self.ws.assert_skills(self.root / category / "sample", "copy")

    def test_fm_030_all_excludes_external(self):
        external = self.root / "external"
        for marker in (".git", "AGENTS.md"):
            base = external / marker.strip(".")
            base.mkdir(parents=True)
            (base / marker).touch()
        before = v2.snapshot(external)
        self.ws.devctl("sync-skills", "--all", "--skill-mode", "copy")
        after = v2.snapshot(external)
        self.assertEqual(len(after), len(before), "File inventory changed in external")
        self.assertEqual(after, before)

    def test_fm_031_external_explicit(self):
        base = self.root / "external/sample"
        base.mkdir(parents=True)
        self.ws.devctl("sync-skills", "external/sample", "--skill-mode", "copy")
        self.ws.assert_skills(base, "copy")

    def test_fm_032_direct_legacy_links(self):
        self.ws.require_links()
        before = v2.snapshot(self.skills)
        for kind in ("relative", "absolute"):
            base = self.root / "my-oss" / kind
            for target in TARGETS:
                link = base / target
                link.parent.mkdir(parents=True)
                dest = os.path.relpath(self.skills, link.parent) if kind == "relative" else self.skills
                link.symlink_to(dest, target_is_directory=True)
            self.ws.devctl("sync-skills", base, "--skill-mode", "copy")
            self.ws.assert_skills(base, "copy")
            self.assertEqual(v2.snapshot(self.skills), before)

    def protected_links(self, destination):
        self.ws.require_links()

        def check(target):
            base = self.root / "my-oss" / target.parts[0].lstrip(".")
            link = base / target
            link.parent.mkdir(parents=True)
            link.symlink_to(destination(link), target_is_directory=True)
            self.reject("sync-skills", base, "--skill-mode", "copy")

        self.variants(TARGETS, check)

    def test_fm_033_custom_link(self):
        other = self.root / "other/shared/skills"
        other.mkdir(parents=True)
        (other / "keep").write_bytes(b"custom")
        self.protected_links(lambda link: other)

    def test_fm_034_claude_via_agents(self):
        self.ws.require_links()
        agents, claude = (self.project / p for p in v2.TARGETS)
        agents.parent.mkdir(parents=True)
        agents.symlink_to(self.skills, target_is_directory=True)
        claude.parent.mkdir(parents=True)
        claude.symlink_to(Path("..", ".agents", "skills"), target_is_directory=True)
        self.reject("sync-skills", self.project, "--skill-mode", "copy")

    def test_fm_035_indirect_ancestor(self):
        self.ws.require_links()
        alias = self.root / "alias"
        alias.symlink_to(self.skills.parent, target_is_directory=True)
        self.protected_links(lambda link: alias / "skills")

    def test_fm_036_dangling_link(self):
        self.protected_links(lambda link: "does-not-exist")

    def test_fm_037_cyclic_link(self):
        self.protected_links(lambda link: link.name)

    def test_fm_038_bootstrap_protects_custom_link(self):
        self.ws.require_links()
        link = self.root / v2.CODEX
        link.parent.mkdir()
        other = self.root / "custom"
        other.mkdir()
        link.symlink_to(other, target_is_directory=True)
        self.reject("bootstrap", "--skill-mode", "copy")

    def test_fm_039_clone_without_skills(self):
        self.create()
        for target in v2.TARGETS:
            shutil.rmtree(self.project / target)
        (self.project / MANIFEST).unlink()
        self.assertRegex(self.doctor("error"), r"(?i)skill|\.agents|\.claude")

    def test_fm_040_missing_shared_skill(self):
        self.create()

        def check(target):
            path = self.project / target / self.name
            shutil.rmtree(path)
            try:
                self.doctor("error", self.name)
            finally:
                shutil.copytree(self.skills / self.name, path)

        self.variants(v2.TARGETS, check)

    def compare_copies(self, changes, status):
        # Exercise both destinations with and without a manifest, including binary assets.
        source = self.skills / self.name
        asset = source / "fixtures/nested/data.bin"
        asset.parent.mkdir(parents=True, exist_ok=True)
        asset.write_bytes(b"\x00\xffA")
        self.create()
        manifest = self.project / MANIFEST
        original = manifest.read_bytes()

        def check(case):
            target, recorded, variant = case
            if recorded:
                manifest.write_bytes(original)
            else:
                manifest.unlink(missing_ok=True)
            self.doctor()
            path = self.project / target / self.name
            try:
                changes[variant](path)
                before = v2.snapshot(path)
                self.doctor(status, self.name)
                self.assertEqual(v2.snapshot(path), before)
            finally:
                shutil.rmtree(path)
                shutil.copytree(source, path)

        self.variants([(p, b, v) for p in v2.TARGETS for b in (False, True) for v in changes], check)

    def test_fm_041_missing_skill_md(self):
        self.compare_copies({"missing": lambda p: (p / "SKILL.md").unlink()}, "error")

    def test_fm_042_missing_settings(self):
        self.create()
        (self.project / ".claude/settings.json").unlink()
        self.doctor("warning", "settings.json")

    def test_fm_043_missing_config(self):
        self.create()
        (self.project / ".codex/config.toml").unlink()
        self.doctor("warning", "config.toml")

    def test_fm_044_copy_content(self):
        def edit(file):
            data = file.read_bytes()
            file.write_bytes(data[:-1] + bytes([data[-1] ^ 1]))

        self.compare_copies({
            "main": lambda p: edit(p / "SKILL.md"),
            "asset": lambda p: edit(p / "fixtures/nested/data.bin"),
        }, "warning")

    def test_fm_045_copy_inventory(self):
        self.compare_copies({
            "extra": lambda p: (p / "fixtures/nested/extra.bin").write_bytes(b"extra"),
            "missing": lambda p: (p / "fixtures/nested/data.bin").unlink(),
        }, "warning")

    def test_fm_046_custom_skill_exempt(self):
        self.create()
        for target in v2.TARGETS:
            custom = self.project / target / "private-skill"
            custom.mkdir()
            (custom / "SKILL.md").write_bytes(b"private")
            (custom / "extra").touch()
        self.doctor()
        (self.project / MANIFEST).unlink()
        self.doctor()

    def git_cases(self, state):
        self.create()
        ignore = self.project / ".gitignore"
        original = ignore.read_bytes()

        def check(target):
            relative = (target / "nested" / "検査 probe.txt").as_posix()  # i18n fixture
            path = self.project / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b"probe")
            try:
                if state == "ignored":
                    self.ws.git("check-ignore", "-q", "--", relative)
                    self.doctor()
                    return
                if state == "untracked":
                    # Keep every other forbidden path ignored.
                    ignore.write_text("".join(f"/{p.as_posix()}\n" for p in FORBIDDEN
                                              if p != target), encoding="utf-8")
                    exposed = self.ws.git("ls-files", "--others", "--exclude-standard", "-z")
                    self.assertIn(relative, exposed.split("\0"))
                else:
                    self.ws.git("add", "-f", "--", relative)
                    self.ws.git("ls-files", "--error-unmatch", "--", relative)
                    if state == "committed":
                        self.ws.git("-c", "user.name=QA", "-c", "user.email=qa@example.invalid",
                                    "commit", "-qm", "fixture")
                        self.ws.git("diff", "--cached", "--quiet")
                self.doctor("error", target.as_posix())
            finally:
                ignore.write_bytes(original)
                if state in ("staged", "committed"):
                    self.ws.git("rm", "--cached", "-q", "--", relative)
                    if state == "committed":
                        self.ws.git("-c", "user.name=QA", "-c", "user.email=qa@example.invalid",
                                    "commit", "-qm", "restore fixture")
                path.unlink()

        self.variants(FORBIDDEN, check)

    def test_fm_047_ignored(self):
        self.git_cases("ignored")

    def test_fm_048_untracked(self):
        self.git_cases("untracked")

    def test_fm_049_staged(self):
        self.git_cases("staged")

    def test_fm_050_committed(self):
        self.git_cases("committed")

    def test_fm_051_hardlinked_manifest(self):
        self.project.mkdir(parents=True)
        manifest = self.project / MANIFEST
        manifest.parent.mkdir()
        other = self.root / "keep"
        other.write_bytes(b"old")
        try:
            os.link(other, manifest)
        except (OSError, NotImplementedError) as exc:
            self.skipTest(f"hardlink unavailable: {exc}")
        self.reject("sync-skills", self.project, "--skill-mode", "copy")
        self.assertTrue(manifest.samefile(other))

    def inject(self, *args):
        """Run the copied CLI in process only for OS fault injection."""
        argv = [str(self.ws.cli), *map(str, args), "--root", str(self.root)]
        stdout, stderr = io.StringIO(), io.StringIO()
        previous = Path.cwd()
        try:
            os.chdir(self.root)
            with patch.dict(os.environ, self.ws.env, clear=True), \
                    patch.object(sys, "argv", argv), patch.object(sys, "stdout", stdout), \
                    patch.object(sys, "stderr", stderr), \
                    patch.object(sys, "path", [str(self.ws.config), *sys.path]):
                try:
                    runpy.run_path(str(self.ws.cli), run_name="__main__")
                except SystemExit as exc:
                    code = exc.code
                else:
                    code = 0
        finally:
            os.chdir(previous)
        return subprocess.CompletedProcess(argv, code, stdout.getvalue(), stderr.getvalue())

    def manifest_replacement(self, fail):
        self.project.mkdir(parents=True)
        self.ws.sync("copy")
        manifest = self.project / MANIFEST
        old = manifest.read_bytes()
        local = v2.snapshot(manifest.parent)
        added = self.skills / "extra-skill"
        added.mkdir()
        (added / "SKILL.md").write_bytes(b"new")
        # Immediately before replacement, both the old and complete new versions must be readable.
        attempts = []

        def observe(operation):
            def rename(src, dst, *args, **kwargs):
                if Path(dst).absolute() == manifest:
                    self.assertTrue(manifest.is_file())
                    self.assertEqual(manifest.read_bytes(), old)
                    candidate = Path(src)
                    self.assertFalse(candidate.samefile(manifest))
                    payload = candidate.read_bytes()
                    self.assertIn(added.name, json.dumps(json.loads(payload)))
                    attempts.append(payload)
                    if fail:
                        raise PermissionError(errno.EACCES, "replacement denied", str(dst))
                return operation(src, dst, *args, **kwargs)
            return rename

        with patch("os.replace", observe(os.replace)), patch("os.rename", observe(os.rename)):
            result = self.inject("sync-skills", self.project, "--skill-mode", "copy")
        self.assertTrue(attempts, "Manifest replacement was never attempted")
        self.assertNotIn("Traceback", result.stderr)
        if fail:
            self.assertIn(result.returncode, (1, 2))
            self.assertRegex(result.stderr, r"(?i)denied|permission|synced-skills|manifest")
        else:
            self.assertEqual(result.returncode, 0, result.stderr)
            local[Path(manifest.name)] = ("file", attempts[-1])
        self.assertEqual(v2.snapshot(manifest.parent), local)

    def test_fm_052_atomic_success(self):
        self.manifest_replacement(False)

    def test_fm_053_atomic_failure(self):
        self.manifest_replacement(True)

    def test_fm_054_windows_superscripts(self):
        names = [prefix + n for prefix in ("COM", "LPT") for n in "¹²³"]  # i18n fixture
        self.variants([path for name in names for path in
                       (f"my-oss/{name}", f"{name}/sample", f"my-oss/{name.lower()}.txt")],
                      self.ws.reject)

    def test_fm_055_flattened_links(self):
        before = v2.snapshot(self.skills)
        old = {}
        for target in TARGETS:
            path = self.project / target
            path.parent.mkdir(parents=True)
            old[target] = Path(os.path.relpath(self.skills, path.parent)).as_posix().encode()
            path.write_bytes(old[target])
        result = self.ws.cli_result("sync-skills", self.project, "--skill-mode", "copy")
        self.assertRegex(result.stderr + result.stdout, r"(?i)backup|backed up|back up")
        self.ws.assert_copied()
        self.assertEqual(v2.snapshot(self.skills), before)
        backups = self.project / ".local/backups"
        for target, data in old.items():
            saved = [p.read_bytes() for p in backups.rglob("skills")
                     if p.is_file() and not p.is_symlink() and p.parent.name == target.parent.name]
            self.assertIn(data, saved, target)

    def empty_source(self):
        for name in self.ws.names:
            shutil.rmtree(self.skills / name)
        (self.skills / "incomplete").mkdir(exist_ok=True)

    def test_fm_056_empty_sync(self):
        self.project.mkdir(parents=True)
        (self.project / "AGENTS.md").touch()
        self.empty_source()
        for target in (self.project, "--all"):
            self.reject("sync-skills", target, "--skill-mode", "copy")

    def test_fm_057_empty_initialization(self):
        self.empty_source()
        self.reject("new-project", v2.PROJECT, "--non-interactive")
        self.reject("bootstrap")

    def test_fm_058_empty_doctor(self):
        self.ws.devctl("bootstrap", "--skill-mode", "copy")
        self.create()
        self.doctor(workspace=True)
        self.empty_source()

        def check(root):
            diagnostic = self.doctor("error", workspace=root)
            self.assertRegex(diagnostic, r"(?i)skill|shared")

        self.variants((True, False), check)

    def paths(self, samples, status):
        self.ws.devctl("bootstrap", "--skill-mode", "copy")
        self.doctor(workspace=True)
        path = self.ws.config / "templates/README.md.template"
        original = path.read_bytes()

        def check(sample):
            path.write_bytes(original + f"\n{sample}\n".encode())
            markers = (path.name,) if status == "error" else ()
            self.doctor(status, *markers, workspace=True)

        self.variants(samples, check)

    def test_fm_059_home_regressions(self):
        self.paths(("-isystem/home/example/include", "cc -I/Users/example/include",
                    "/home/example", r"C:\Users\example"), "error")

    def test_fm_060_home_boundaries(self):
        self.paths(("/Users/開発者/work", "/home/開発者", "|/Users/example/work|",  # i18n fixture
                    "</home/example>", "**/Users/開発者/work**"), "error")  # i18n fixture

    def test_fm_061_relative_and_url(self):
        self.paths(("https://example.invalid/Users/example/work", "docs/home/example",
                    "./Users/example/work", "<WORKSPACE_ROOT>/shared/skills"), "ok")

    def test_fm_062_local_broken_link(self):
        self.ws.require_links()
        self.create()
        link = self.project / ".local/build/dangling"
        link.symlink_to("missing", target_is_directory=True)
        self.doctor("error", link.name)
        self.assertTrue(link.is_symlink())

    def test_fm_063_local_scan_denied(self):
        self.create()
        denied = self.project / ".local/cache/denied"
        denied.mkdir()
        scandir = os.scandir
        attempts = []

        def scan(path="."):
            if not isinstance(path, int) and Path(path).absolute() == denied:
                attempts.append(path)
                raise PermissionError(errno.EACCES, "scan denied", str(path))
            return scandir(path)

        with patch("os.scandir", scan):
            result = self.inject("doctor", self.project, "--json")
        self.assertTrue(attempts, "Directory scan denial was never triggered")
        self.check_report(result, "error", denied.name)

    def test_fm_064_import_boundary(self):
        self.create()
        path = self.project / "CLAUDE.md"
        for valid in ("@AGENTS.md", "@./AGENTS.md"):
            path.write_text(valid + "\n", encoding="utf-8")
            self.doctor()

        def check(text):
            path.write_text(text + "\n", encoding="utf-8")
            self.doctor("error", "AGENTS.md")

        self.variants(("@AGENTS.md-old", "@AGENTS.md.bak", "@AGENTS.mdx",
                       "prefix@AGENTS.md", "`@AGENTS.md`"), check)

    def test_fm_081_shared_source_symlink(self):
        self.ws.require_links()

        def check(case):
            command, target = case
            # An accidental unlink must not affect the next combination.
            fixture = DevctlContract()
            self.addCleanup(fixture.doCleanups)
            fixture.setUp()
            other = fixture.root / "other/skills"
            other.parent.mkdir()
            fixture.skills.rename(other)
            fixture.skills.symlink_to(Path("..", "other", "skills"), target_is_directory=True)
            args = (fixture.project,) if command == "sync-skills" else ()
            link = (fixture.project if args else fixture.root) / target
            link.parent.mkdir(parents=True)
            link.symlink_to(other, target_is_directory=True)
            self.assertTrue(link.samefile(fixture.skills))
            fixture.reject(command, *args, "--skill-mode", "copy")

        self.variants([(cmd, p) for cmd in ("sync-skills", "bootstrap") for p in TARGETS], check)

    def test_fm_082_import_in_code_or_with_prefix(self):
        self.create()
        path = self.project / "CLAUDE.md"

        def check(text):
            path.write_text(text + "\n", encoding="utf-8")
            self.doctor("error", "AGENTS.md")

        self.variants(("`例 @AGENTS.md のみ`", "```\n@./AGENTS.md\n```",  # i18n fixture
                       "@@AGENTS.md", "docs/@AGENTS.md"), check)

    def test_fm_083_emphasized_home_paths(self):
        self.paths(("**-isystem/home/試験/include**", "__/home/試験/include__"), "error")  # i18n fixture

    def test_fm_084_url_path_delimiters(self):
        self.paths(("https://example.invalid/v1/paths=/home/example",
                    "https://example.invalid/a;/Users/abc/work"), "ok")


if __name__ == "__main__":
    unittest.main()
