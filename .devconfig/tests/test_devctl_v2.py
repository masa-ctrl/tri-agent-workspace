"""QA-001 / v2.0-spec. Read static contracts in place and run the CLI in isolation."""

import importlib.util
import io
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch


CONFIG = Path(__file__).resolve().parents[1]
TEMPLATES = CONFIG / "templates"
SKILLS = CONFIG.parent / "shared" / "skills"
SCHEMA = Path("schemas", "handoff.schema.json")
RULES = ("AGENTS.md", "CLAUDE.md", "GEMINI.md")
TARGETS = (Path(".agents", "skills"), Path(".claude", "skills"))
CODEX = Path(".codex", "skills")
REQUIRED_SKILLS = {
    "failure-matrix", "phase-retrospective", "record-learning",
    "extract-knowledge", "qa-spec-controller", "orchestrate-agents",
}
PROJECT = "my-oss/sample"  # Use the CLI spelling here and Path for filesystem access.
DIRECTORIES = (
    "src", "tests", "docs", "scripts", "third_party", ".claude/agents",
    ".codex/agents", ".agents", ".local/build", ".local/cache",
    ".local/handoff", ".local/tasks",
)
FILES = RULES + (
    "README.md", "LICENSE", "docs/STATUS.md", "docs/AI_DRIVEN_DEVELOPMENT_PRACTICE.md",
    ".gitignore", ".gitattributes", ".editorconfig", ".claude/settings.json",
    ".codex/config.toml",
)


def read(path):
    return path.read_text(encoding="utf-8-sig")


def snapshot(root):
    """Include empty directories and dangling links without following symlinks."""
    entries = {}
    for path in root.rglob("*"):
        if path.is_symlink():
            value = ("link", os.readlink(path))
        elif path.is_dir():
            value = ("dir",)
        else:
            value = ("file", path.read_bytes())
        entries[path.relative_to(root)] = value
    return entries


def yaml_field(header, key):
    """Read a top-level SKILL.md string (plain, quoted, folded or literal)."""
    hits = [i for i, line in enumerate(header) if line.startswith(key + ":")]
    if len(hits) != 1:
        return None
    index = hits[0]
    raw = header[index][len(key) + 1:]
    if raw and not raw[0].isspace():
        return None
    value = raw.strip()
    if re.fullmatch(r"[>|][+-]?(?:\s+#.*)?", value):
        block = []
        for line in header[index + 1:]:
            if line and not line.startswith(" "):
                break
            block.append(line.strip())
        return " ".join(block).strip()
    if value.startswith('"'):
        try:
            result, end = json.JSONDecoder().raw_decode(value)
        except ValueError:
            return None
        if re.fullmatch(r"(?:\s+#.*)?", value[end:]):
            return result.strip()
        return None
    if value.startswith("'"):
        match = re.fullmatch(r"'((?:[^']|'')*)'(?:\s+#.*)?", value)
        return match.group(1).replace("''", "'").strip() if match else None
    value = re.split(r"\s+#", value, 1)[0]
    if (re.match(r"^(?:[#\[\]{}!&*@`%]|[-?:](?:\s|$))", value)
            or re.search(r":(?:\s|$)", value)
            or value.lower() in {"null", "~", "true", "false"}
            or re.fullmatch(r"[-+]?\d+(?:\.\d+)?", value)):
        return None
    return value


class StaticContract(unittest.TestCase):
    def test_portable_sources(self):
        paths = [CONFIG / name for name in (
            "global-rules.md", "new-project.sh", "new-project.ps1",
        )]
        paths.extend(p for p in TEMPLATES.rglob("*") if p.is_file() and p.name != ".DS_Store")
        paths.extend(SKILLS.glob("*/SKILL.md"))
        problems = []
        for path in paths:
            if not path.is_file():
                problems.append(f"{path.name} missing")
                continue
            for number, line in enumerate(read(path).splitlines(), 1):
                if re.search(r"~/development_projects|/users/", line.replace("\\", "/"), re.I):
                    problems.append(f"{path.relative_to(CONFIG.parent)}:{number}")
        self.assertFalse(problems, ", ".join(problems))

    def test_templates(self):
        names = (
            "AGENTS.md.template", "CLAUDE.md.template", "GEMINI.md.template",
            "README.md.template", "STATUS.md.template", "AI_DRIVEN_DEVELOPMENT_PRACTICE.md",
            "gitignore.template", "gitattributes.template", "editorconfig.template",
            "claude-settings.json.template", "codex-config.toml.template",
        )
        self.assertEqual([n for n in names if not (TEMPLATES / n).is_file()
                          or not read(TEMPLATES / n).strip()], [])

    def test_wrappers(self):
        problems = []
        for name, forward in (("new-project.sh", r'"\$(?:@|\{@\})"'),
                              ("new-project.ps1", r"(?i)@(?:args|\w*args\w*)\b|\$args\b")):
            path = CONFIG / name
            if not path.is_file():
                problems.append(f"{name} missing")
                continue
            code = "\n".join(line for line in read(path).splitlines()
                             if not line.lstrip().startswith("#"))
            for pattern in (r"devctl\.py\b", r"\bnew-project\b", forward):
                if not re.search(pattern, code):
                    problems.append(f"{name} missing {pattern}")
        self.assertFalse(problems, problems)

    def test_skill_frontmatter(self):
        problems = []
        for name in sorted(REQUIRED_SKILLS):
            path = SKILLS / name / "SKILL.md"
            if not path.is_file():
                problems.append(f"{name} missing")
                continue
            lines = read(path).splitlines()
            if lines[:1] != ["---"] or "---" not in lines[1:]:
                problems.append(f"{name} missing YAML delimiters")
                continue
            header = lines[1:lines.index("---", 1)]
            if yaml_field(header, "name") != name:
                problems.append(f"{name} invalid name")
            if not yaml_field(header, "description"):
                problems.append(f"{name} invalid description")
        self.assertFalse(problems, problems)

    def test_handoff_schema(self):
        path = CONFIG / SCHEMA
        self.assertTrue(path.is_file(), path)
        schema = json.loads(read(path))

        def strict_fields(obj, names):
            self.assertEqual(obj["type"], "object")
            self.assertIs(obj["additionalProperties"], False)
            self.assertIsInstance(obj["required"], list)
            self.assertCountEqual(obj["required"], names)
            self.assertEqual(set(obj["properties"]), set(names))
            return obj["properties"]

        roles = ["tech-lead", "implementer", "qa-spec-controller"]
        enums = {
            "from_role": roles, "to_role": roles + ["pm"],
            "status": ["completed", "needs_approval", "needs_review", "blocked"],
        }
        strings = ["task_id", "matrix_version", "handoff_markdown_path", "next_action"]
        arrays = ["changed_files", "blocking_defects", "accepted_limitations", "open_questions"]
        fields = strict_fields(schema, strings + list(enums) + arrays + ["tests"])
        for key in strings + list(enums):
            self.assertEqual(fields[key]["type"], "string", key)
        self.assertEqual(fields["task_id"]["minLength"], 1)
        for key, values in enums.items():
            self.assertCountEqual(fields[key]["enum"], values, key)
        for key in arrays:
            self.assertEqual(fields[key]["type"], "array", key)
            self.assertEqual(fields[key]["items"]["type"], "string", key)
        counts = ["passed", "failed", "skipped", "not_run"]
        tests = strict_fields(fields["tests"], ["command"] + counts)
        self.assertEqual(tests["command"]["type"], "string")
        for key in counts:
            self.assertEqual(tests[key]["type"], "integer", key)
            self.assertEqual(tests[key]["minimum"], 0, key)


class Workspace(unittest.TestCase):
    def setUp(self):
        self.assertTrue((CONFIG / "devctl.py").is_file(), "v2 CLI missing: .devconfig/devctl.py")
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.sandbox = Path(temp.name).resolve()
        self.root = self.sandbox / "QA workspace"
        self.config = self.root / ".devconfig"
        self.cli = self.config / "devctl.py"
        self.project = self.root / PROJECT
        self.skills = self.root / "shared" / "skills"
        ignore = shutil.ignore_patterns(".git", "__pycache__", ".DS_Store")
        shutil.copytree(CONFIG, self.config, ignore=ignore)
        shutil.copytree(SKILLS, self.skills, ignore=ignore)
        self.names = sorted(p.name for p in self.skills.iterdir() if (p / "SKILL.md").is_file())
        self.assertTrue(self.names, "shared skills missing")
        # Isolate the parent repository, signing settings and user identity.
        self.env = {k: v for k, v in os.environ.items()
                    if not k.startswith("GIT_") and k not in ("EMAIL", "PYTHONPATH")}
        self.env.update(
            HOME=str(self.sandbox), USERPROFILE=str(self.sandbox),
            XDG_CONFIG_HOME=str(self.sandbox), GIT_CONFIG_GLOBAL=os.devnull,
            GIT_CONFIG_NOSYSTEM="1", GIT_CEILING_DIRECTORIES=str(self.sandbox),
            PYTHONDONTWRITEBYTECODE="1", PYTHONUTF8="1",
        )

    def command(self, cwd, args, expected=0):
        result = subprocess.run(
            args, cwd=cwd, env=self.env, stdin=subprocess.DEVNULL,
            capture_output=True, encoding="utf-8", errors="replace", timeout=60,
        )
        codes = (expected,) if isinstance(expected, int) else expected
        self.assertIn(result.returncode, codes, f"{args}\n{result.stdout}\n{result.stderr}")
        return result

    def cli_result(self, *args, expected=0):
        return self.command(self.root, [sys.executable, self.cli, *args, "--root", self.root],
                            expected)

    def devctl(self, *args, expected=0):
        result = self.cli_result(*args, expected=expected)
        return result.stdout

    def git(self, *args, expected=0):
        return self.command(self.project, ["git", *args], expected).stdout

    def create(self, *args):
        self.devctl("new-project", PROJECT, "--non-interactive", *args)
        self.assertTrue(self.project.is_dir())

    def sync(self, mode):
        self.devctl("sync-skills", self.project, "--skill-mode", mode)

    def require_links(self):
        probe = self.sandbox / "probe"
        try:
            probe.symlink_to(self.root, target_is_directory=True)
        except (OSError, NotImplementedError) as exc:
            self.skipTest(f"directory symlink unavailable: {exc}")
        probe.unlink()

    def assert_link(self, path, source):
        self.assertTrue(path.is_symlink(), path)
        self.assertFalse(Path(os.readlink(path)).is_absolute(), path)
        self.assertEqual(path.resolve(strict=True), source.resolve(strict=True))

    def assert_skills(self, base, mode):
        self.assertFalse((base / CODEX).is_symlink() or (base / CODEX).exists())
        for target in TARGETS:
            parent = base / target
            self.assertTrue(parent.is_dir() and not parent.is_symlink(), parent)
            for name in self.names:
                dest, source = parent / name, self.skills / name
                if mode == "symlink" or (mode == "auto" and dest.is_symlink()):
                    self.assert_link(dest, source)
                else:
                    self.assertTrue(dest.is_dir() and not dest.is_symlink(), dest)
                    self.assertEqual(snapshot(dest), snapshot(source), dest)

    def assert_copied(self):
        self.assert_skills(self.project, "copy")
        manifest = self.project / ".local" / "synced-skills.json"
        self.assertTrue(manifest.is_file(), manifest)
        data = json.loads(read(manifest))
        self.assertIsInstance(data, dict)

        # Section 3.2 allows both lists and mappings keyed by skill name.
        def tokens(obj):
            if isinstance(obj, dict):
                for key, value in obj.items():
                    yield key
                    yield from tokens(value)
            elif isinstance(obj, list):
                for item in obj:
                    yield from tokens(item)
            elif isinstance(obj, str):
                yield obj

        self.assertFalse((set(self.names) | {"copy"}) - set(tokens(data)))

    def test_new_project(self):
        self.create()
        for name in DIRECTORIES:
            self.assertTrue((self.project / name).is_dir(), name)
        for name in FILES:
            self.assertTrue((self.project / name).is_file(), name)
        self.assert_skills(self.project, "auto")
        for path in self.project.rglob("*"):
            if ".git" not in path.relative_to(self.project).parts and path.is_file():
                self.assertNotRegex(read(path), r"\{\{[^{}]*\}\}", str(path))
        self.assertEqual(self.git("rev-list", "--count", "HEAD").strip(), "1")

    def test_literal_values(self):
        description = "開発 R&D | C++/Rust & Python \\path\n次の行"  # i18n fixture
        stack = "技術 A&B | C/D \\tools"  # i18n fixture
        phase = "検証フェーズ 42"  # i18n fixture
        self.create("--description", description, "--tech-stack", stack, "--phase", phase)
        docs = [read(self.project / p) for p in FILES if Path(p).suffix == ".md"]
        for value in (description, stack):
            self.assertTrue(any(value in doc for doc in docs), value)
        self.assertIn(phase, read(self.project / "docs" / "STATUS.md"))
        json.loads(read(self.project / ".claude" / "settings.json"))

    def reject(self, name):
        before = snapshot(self.sandbox)
        result = self.cli_result("new-project", name, "--non-interactive", expected=(1, 2))
        self.assertEqual(snapshot(self.sandbox), before, name)
        diagnostic = result.stderr + result.stdout
        self.assertTrue(diagnostic.strip(), name)
        self.assertNotIn("Traceback (most recent call last)", diagnostic)

    def test_reject_invalid_shape(self):
        for name in ("single", "badname", "a/b/c", "a//b", "my-oss/", ".hidden/app",
                     "my-oss/.hidden", ""):
            with self.subTest(name=name):
                self.reject(name)

    def test_reject_duplicate(self):
        self.project.mkdir(parents=True)
        (self.project / "README.md").write_text("keep", encoding="utf-8")
        self.reject(PROJECT)

    def test_reject_windows_characters(self):
        for char in ':*?"<>|':
            for name in (f"my-oss/bad{char}name", f"bad{char}name/sample"):
                with self.subTest(name=name):
                    self.reject(name)

    def test_reject_traversal(self):
        absolute = self.sandbox / "abs" / "path"
        for name in ("../escape", "my-oss/..", "./escape", "my-oss/.",
                     r"..\escape/app", absolute.as_posix()):
            with self.subTest(name=name):
                self.reject(name)

    def test_relative_links(self):
        self.require_links()
        self.project.mkdir(parents=True)
        self.sync("symlink")
        self.assert_skills(self.project, "symlink")

    def test_copy_mode(self):
        self.project.mkdir(parents=True)
        self.sync("copy")
        self.assert_copied()

    def test_auto_fallback(self):
        # Exercise the isolated entry point without depending on internal function names.
        previous = Path.cwd()
        self.addCleanup(os.chdir, previous)
        os.chdir(self.root)
        for error in (OSError("WinError 1314: privilege not held"), NotImplementedError()):
            with self.subTest(error=type(error).__name__):
                self.project = self.root / "my-oss" / type(error).__name__
                self.project.mkdir(parents=True)
                argv = [str(self.cli), "sync-skills", str(self.project),
                        "--skill-mode", "auto", "--root", str(self.root)]
                spec = importlib.util.spec_from_file_location("__main__", self.cli)
                module = importlib.util.module_from_spec(spec)
                with patch.dict(os.environ, self.env, clear=True), \
                        patch.dict(sys.modules, {"__main__": module}), \
                        patch.object(sys, "path", [str(self.config), *sys.path]), \
                        patch.object(sys, "argv", argv), \
                        patch.object(sys, "stdout", io.StringIO()), \
                        patch.object(sys, "stderr", io.StringIO()) as stderr, \
                        patch("os.symlink", side_effect=error) as symlink:
                    try:
                        spec.loader.exec_module(module)
                    except SystemExit as exit_status:
                        self.assertIn(exit_status.code, (None, 0), stderr.getvalue())
                    symlink.assert_called()
                self.assert_copied()

    def test_migrate_legacy_links(self):
        self.require_links()
        before = snapshot(self.skills)
        for target in (*TARGETS, CODEX):
            path = self.project / target
            path.parent.mkdir(parents=True)
            path.symlink_to(self.skills, target_is_directory=True)
        self.sync("symlink")
        self.assertEqual(snapshot(self.skills), before)
        self.assert_skills(self.project, "symlink")

    def test_preserve_custom_skills(self):
        custom = {}
        for target in TARGETS:
            path = self.project / target / "my-custom" / "SKILL.md"
            path.parent.mkdir(parents=True)
            custom[path] = f"独自スキル {target}".encode("utf-8")  # i18n fixture
            path.write_bytes(custom[path])
        for _ in range(2):
            self.sync("copy")
            self.assert_skills(self.project, "copy")
            for path, content in custom.items():
                self.assertFalse(path.parent.is_symlink() or path.is_symlink())
                self.assertEqual(path.read_bytes(), content)

    def test_git_boundaries(self):
        self.create()
        tracked = {Path(p) for p in self.git("ls-files", "-z").split("\0") if p}
        self.assertTrue(tracked)
        for target in (*TARGETS, CODEX, Path(".local")):
            self.assertFalse([p for p in tracked if target == p or target in p.parents])
            self.git("check-ignore", "-q", "--", (target / "probe").as_posix())
        for name in ("package-lock.json", "Makefile"):
            self.git("check-ignore", "--no-index", "-q", "--", name, expected=1)
        self.assertTrue((self.project / ".gitattributes").is_file())

    def test_line_endings(self):
        self.create()
        for name in ("run.sh", "tool.py"):
            output = self.git("check-attr", "-z", "text", "eol", "--", name)
            parts = output.rstrip("\0").split("\0")
            attrs = dict(zip(parts[1::3], parts[2::3]))
            self.assertNotEqual(attrs["text"], "unset", name)
            self.assertIn(attrs["eol"], ("lf", "unspecified"), name)
            self.assertTrue(attrs["eol"] == "lf" or attrs["text"] in ("set", "auto"), name)

    def test_role_contract(self):
        self.create()
        agents, claude, gemini = (read(self.project / name) for name in RULES)
        self.assertIn("@AGENTS.md", claude)
        self.assertNotRegex(
            agents, r"(?im)project context for testers/QA|QA/tester context|"
                    r"^\**Verifier & Tester \(QA / Spec Controller\)|"
                    r"(?:Codex|QA)[\s-]*only|you are\s*\**(?:the )?(?:Codex|QA)\b",
        )
        self.assertRegex(agents, r"(?i)approv")
        self.assertRegex(agents, r"(?i)Tech Lead")
        self.assertRegex(agents, r"(?i)PM|user|human")
        self.assertIn("AGENTS.md", gemini)
        lead = self.project / ".tri-agent/roles/tech-lead.md"
        self.assertTrue(lead.is_file(), lead)
        self.assertRegex(read(lead), r"(?i)Tech Lead")
        self.assertRegex(read(lead), r"(?i)approv|review|orchestrat|delegat|gatekeep")
        self.assertTrue(read(self.project / "docs" / "STATUS.md").strip())

    def check_bootstrap(self, mode):
        self.devctl("bootstrap", "--skill-mode", mode)
        for folder in ("shared/skills", "shared/knowledge/drafts", "shared-tools",
                       "my-oss", "external", "experiments"):
            self.assertTrue((self.root / folder).is_dir(), folder)
        source = self.config / "global-rules.md"
        for name in RULES:
            path = self.root / name
            if mode == "auto" and path.is_symlink():
                self.assert_link(path, source)
            else:
                self.assertFalse(path.is_symlink(), path)
                self.assertEqual(path.read_bytes(), source.read_bytes())
        self.assert_skills(self.root, mode)

    def test_bootstrap_auto(self):
        self.check_bootstrap("auto")

    def test_bootstrap_copy(self):
        self.check_bootstrap("copy")

    def doctor(self, ok, *, workspace=False):
        args = [] if workspace else [self.project]
        report = json.loads(self.devctl("doctor", *args, "--json", expected=0 if ok else 1))
        self.assertIs(report["ok"], ok)
        self.assertIsInstance(report["checks"], list)
        self.assertIsInstance(report["errors"], list)
        self.assertEqual(bool(report["errors"]), not ok, report)

    def test_doctor_project(self):
        self.create()
        self.doctor(True)

    def test_doctor_missing_import(self):
        self.create()
        self.doctor(True)
        path = self.project / "CLAUDE.md"
        text = read(path)
        self.assertIn("@AGENTS.md", text)
        path.write_text(text.replace("@AGENTS.md", ""), encoding="utf-8")
        self.doctor(False)

    def test_doctor_broken_link(self):
        self.require_links()
        self.create("--skill-mode", "symlink")
        self.doctor(True)
        path = self.project / TARGETS[0] / self.names[0]
        self.assertTrue(path.is_symlink())
        path.unlink()
        path.symlink_to("missing-target", target_is_directory=True)
        self.assertFalse(path.exists())
        self.doctor(False)

    def test_doctor_tracked_link(self):
        self.require_links()
        self.create("--skill-mode", "symlink")
        self.doctor(True)
        path = TARGETS[0] / self.names[0]
        self.assertTrue((self.project / path).is_symlink())
        self.git("add", "-f", "--", path.as_posix())
        self.git("ls-files", "--error-unmatch", "--", path.as_posix())
        self.doctor(False)

    def test_doctor_workspace(self):
        self.devctl("bootstrap")
        self.doctor(True, workspace=True)

    def test_doctor_hardcoded_paths(self):
        self.devctl("bootstrap")
        self.doctor(True, workspace=True)
        for path, marker in (
            (self.config / "templates" / "README.md.template", "~/development_projects"),
            (self.skills / self.names[0] / "SKILL.md", "/Users/example/work"),
        ):
            with self.subTest(file=path.name):
                original = path.read_bytes()
                try:
                    path.write_bytes(original + f"\n{marker}\n".encode("utf-8"))
                    self.doctor(False, workspace=True)
                finally:
                    path.write_bytes(original)

    def test_doctor_invalid_schema(self):
        self.devctl("bootstrap")
        self.doctor(True, workspace=True)
        (self.config / SCHEMA).write_text("{", encoding="utf-8")
        self.doctor(False, workspace=True)


if __name__ == "__main__":
    unittest.main()
