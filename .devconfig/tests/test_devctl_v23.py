"""QA-V23-001 / v2.3-FM-6. Check CLI I/O and isolated project state."""

from contextlib import contextmanager
import itertools
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import unittest
from unittest.mock import patch

import test_devctl_v2 as v2
import test_devctl_v21 as v21


LEAD, DEV, QA = SEATS = ("tech-lead", "implementer", "qa-spec-controller")
A, C, X = PROVIDERS = ("antigravity", "claude-code", "codex")
PRESETS = {
    "standard": (A, C, X), "claude-codex": (X, C, X),
    "antigravity-claude": (A, C, A), "antigravity-codex": (A, X, A),
    "antigravity-only": (A, A, A), "claude-only": (C, C, C), "codex-only": (X, X, X),
}
TEAM = Path(".tri-agent/team.json")
LOCAL = Path(".local/team.local.json")
ROLES = Path(".tri-agent/roles")
REQUIRED_TRACKED = (TEAM.as_posix(), *((ROLES / f"{r}.md").as_posix() for r in SEATS),
                    *v2.RULES, ".gitignore")
SECRET = "QA_VALUE_NOT_FOR_DIAGNOSTICS"


def team(providers=PROVIDERS):
    return {"version": 1, "roles": {r: {"provider": p} for r, p in zip(SEATS, providers)}}


def local(**fields):
    return {"version": 1, "roles": {LEAD: fields}}


def write(path, data):
    path.write_bytes(data if isinstance(data, bytes) else json.dumps(data, ensure_ascii=False).encode())


@contextmanager
def observe_mkdir(interrupt):
    # Path.mkdir may delegate to os.mkdir depending on Python version. Intercept each call once.
    active = False

    def wrap(operation):
        def create(path, *args, **kwargs):
            nonlocal active
            if active:
                return operation(path, *args, **kwargs)
            active = True
            try:
                return interrupt(Path(path).absolute(), lambda: operation(path, *args, **kwargs))
            finally:
                active = False
        return create

    with patch.object(Path, "mkdir", wrap(Path.mkdir)), patch("os.mkdir", wrap(os.mkdir)):
        yield


class TeamContract(unittest.TestCase):
    def setUp(self):
        self.fixture = v21.DevctlContract()
        self.addCleanup(self.fixture.doCleanups)
        self.fixture.setUp()
        self.ws = self.fixture.ws
        self.root, self.project = self.ws.root, self.ws.project
        self.shared, self.local = self.project / TEAM, self.project / LOCAL
        self.templates = self.ws.config / "templates/roles"

    def create(self, *args, name=v2.PROJECT):
        self.ws.devctl("new-project", name, "--non-interactive", "--skill-mode", "copy", *args)
        return self.root / name

    def saved(self, base):
        path = base / TEAM
        self.assertTrue(path.is_file() and not path.is_symlink(), path)
        data = json.loads(v2.read(path))
        self.assertIs(type(data.get("version")), int)
        return data

    def show(self, *args, path=None, cwd=None, plain=False):
        before = v2.snapshot(self.ws.sandbox)
        cmd = [sys.executable, self.ws.cli, "team", "show", self.project if path is None else path,
               *args, "--root", self.root]
        if not plain:
            cmd.append("--json")
        result = self.ws.command(cwd or self.root, cmd)
        self.assertEqual(v2.snapshot(self.ws.sandbox), before)
        if plain:
            return result.stdout
        data = json.loads(result.stdout)
        self.assertIs(type(data.get("version")), int)
        return data

    def reject(self, *args, usage=False, markers=()):
        before = v2.snapshot(self.ws.sandbox)
        result = self.ws.cli_result(*args, expected=(1, 2) if usage else 1)
        self.assertEqual(v2.snapshot(self.ws.sandbox), before)
        self.assertTrue(result.stderr.strip())
        self.assertFalse(result.stdout.strip(), result.stdout)
        self.assertNotIn("Traceback", result.stderr)
        self.assertNotIn(SECRET, result.stderr)
        for marker in markers:
            self.assertIn(marker, result.stderr)

    def broken(self, *markers, args=()):
        before = v2.snapshot(self.ws.sandbox)
        self.reject("team", "show", self.project, "--json", *args, markers=markers)
        diagnostic = self.fixture.doctor("error", *markers)
        self.assertNotIn(SECRET, diagnostic)
        self.assertEqual(v2.snapshot(self.ws.sandbox), before)

    def invalid(self, path, data, *markers, args=()):
        original = path.read_bytes() if path.exists() else None
        try:
            write(path, data)
            self.broken(path.name, *markers, args=args)
        finally:
            if original is None:
                path.unlink()
            else:
                path.write_bytes(original)

    def test_fm_085_roles(self):
        self.create()
        for role in SEATS:
            path = self.project / ROLES / f"{role}.md"
            self.assertTrue(path.is_file() and not path.is_symlink(), path)
            self.assertTrue(v2.read(path).strip(), role)
            self.assertNotRegex(v2.read(path), r"\{\{[^{}]*\}\}", role)

    def test_fm_087_implementer(self):
        path = self.create("--naming", "rust", "--skill-level", "advanced") / ROLES / f"{DEV}.md"
        self.assertTrue(path.is_file(), path)
        text = v2.read(path)
        for term in ("snake_case", "PascalCase", "advanced", r"before (?:you )?(?:implement|cod|writ)|pre-implementation",
                     r"approv|review", r"(?:never|do not|must not|forbid|prohibit).{0,70}(?:edit|change|modify|weaken).{0,40}tests?"
                     r"|tests?.{0,60}(?:immutable|unchanged|must not be (?:edited|changed|modified))"):
            self.assertRegex(text, "(?i)" + term)

    def test_fm_091_standard(self):
        self.assertEqual(self.saved(self.create()), team())
        self.fixture.doctor()
        self.assertEqual(self.saved(self.create("--team", "standard", name="my-oss/explicit")), team())

    def test_fm_092_presets(self):
        for name, providers in PRESETS.items():
            project = self.create("--team", name, name="my-oss/" + name)
            self.assertEqual(self.saved(project), team(providers), name)
            self.assertEqual(self.show(path=project), team(providers), name)

    def test_fm_093_invalid_preset(self):
        self.create("--team", "standard")
        for name in ("", "unknown", "Standard", "codex", "claude-only "):
            self.reject("new-project", "fresh/sample", "--non-interactive", "--team", name, usage=True)

    def test_fm_094_tracking(self):
        self.create()
        files = set(self.ws.git("ls-tree", "-r", "--name-only", "HEAD").splitlines())
        for path in (TEAM, *(ROLES / f"{role}.md" for role in SEATS)):
            self.assertIn(path.as_posix(), files)
        self.assertNotIn(LOCAL.as_posix(), files)
        self.assertFalse(self.local.exists())
        write(self.local, local(model="example"))
        self.ws.git("check-ignore", "-q", "--", LOCAL.as_posix())
        self.fixture.doctor()

    def test_fm_095_display(self):
        self.create("--team", "codex-only")
        data = team((X, X, X))
        data["roles"][QA].update(model="test-model", prompt="追加指示")  # i18n fixture
        write(self.shared, data)
        self.assertEqual(self.show(path=v2.PROJECT), data)
        self.assertEqual(self.show(path=".", cwd=self.project), data)
        self.assertEqual(self.show(), data)
        text = self.show(plain=True)
        for term in (*SEATS, X, "test-model", "追加指示"):  # i18n fixture
            self.assertIn(term, text)
        self.assertRegex(text, r"(?i)(?:provider|service).{0,15}1|1.{0,15}(?:provider|service)")
        self.assertRegex(text, r"(?i)session")

    def test_fm_096_combinations(self):
        self.create()
        self.assertTrue(self.shared.is_file())
        for providers in itertools.product(PROVIDERS, repeat=3):
            write(self.shared, team(providers))
            self.assertEqual(self.show(), team(providers))
        # Use a non-preset combination and reverse the seat order on the command line.
        custom = self.create("--team", "custom", "--assign", QA + "=" + C,
                             "--assign", DEV + "=" + A, "--assign", LEAD + "=" + X,
                             name="my-oss/combo")
        self.assertEqual(self.saved(custom), team((X, A, C)))

    def test_fm_097_literals(self):
        self.create()
        self.assertTrue(self.shared.is_file())
        data = team()
        data["roles"][DEV].update(model="a/b:2", prompt=' 指示 "一"\n二 & | \\ `cmd` $(echo x) {{raw}} ')  # i18n fixture
        write(self.shared, data)
        self.assertEqual(self.show(), data)
        self.fixture.doctor()

    def test_fm_098_local(self):
        self.create()
        self.assertTrue(self.shared.is_file())
        data = team()
        data["roles"][LEAD].update(model="old", prompt="keep")
        data["roles"][QA].update(model="other")
        write(self.shared, data)
        for fields in ({"prompt": "追加"}, {"provider": A}, {"provider": C, "model": "new"}):  # i18n fixture
            write(self.local, local(**fields))
            expected = self.saved(self.project)
            expected["roles"][LEAD].update(fields)
            self.assertEqual(self.show(), expected)
            self.assertEqual(self.saved(self.project), data)

    def test_fm_099_priority(self):
        base = self.create("--team", "claude-only", "--assign", LEAD + "=" + X)
        self.assertEqual(self.saved(base), team((X, C, C)))
        write(self.local, local(provider=A, model="only-a", prompt="keep"))
        expected = team((A, C, C))
        expected["roles"][LEAD].update(model="only-a", prompt="keep")
        self.assertEqual(self.show(), expected)
        override = team((C, X, C))
        override["roles"][LEAD]["prompt"] = "keep"
        self.assertEqual(self.show("--assign", DEV + "=" + X, "--assign", LEAD + "=" + C), override)
        self.assertEqual(self.show(), expected)

    def test_fm_100_legacy(self):
        self.create()
        folder = self.project / TEAM.parent
        if folder.exists():
            shutil.rmtree(folder)
        rules = {"AGENTS.md": "旧プロジェクト", "GEMINI.md": "旧 Tech Lead",  # i18n fixture
                 "CLAUDE.md": "@AGENTS.md\n旧 Implementer"}  # i18n fixture
        for name, value in rules.items():
            (self.project / name).write_text(value, encoding="utf-8")
        self.assertEqual(self.show(), team())
        write(self.local, local(provider=X))
        self.assertEqual(self.show(), team((X, C, X)))
        self.assertEqual(self.show("--assign", LEAD + "=" + C), team((C, C, X)))
        before = v2.snapshot(self.project)
        result = self.ws.cli_result("doctor", self.project, "--json")
        self.assertIs(json.loads(result.stdout)["ok"], True)
        self.assertEqual(v2.snapshot(self.project), before)
        self.ws.sync("copy")
        self.assertFalse(folder.exists())
        for path, value in rules.items():
            self.assertEqual(v2.read(self.project / path), value)
        self.assertEqual(self.show(), team((X, C, X)))

    def test_fm_101_incomplete(self):
        self.create()
        self.assertTrue(self.shared.is_file())
        docs = [self.project / ROLES / f"{r}.md" for r in SEATS]
        for path in (*docs, self.shared, self.project / ROLES):
            backup = self.root / "backup"
            path.rename(backup)
            self.broken(path.name)
            if backup.is_file():
                path.mkdir()
                self.broken(path.name)
                path.rmdir()
            else:
                path.touch()
                self.broken(path.name)
                path.unlink()
            backup.rename(path)
        for path in docs:
            self.invalid(path, b" \t\n")
        self.local.mkdir()
        self.broken(self.local.name)

    def test_fm_102_malformed(self):
        self.create()
        self.assertTrue(self.shared.is_file())
        valid = json.dumps(team(), separators=(",", ":"))
        for path in (self.shared, self.local):
            for payload in (b"", b"{", b"\xff", b"[]", b"null", b"false",
                            valid.replace('"version":1', '"version":1,"version":1').encode(),
                            valid.replace('"provider":', '"provider":"codex","provider":', 1).encode()):
                self.invalid(path, payload)

    def test_fm_103_version(self):
        self.create()
        self.assertTrue(self.shared.is_file())
        for path in (self.shared, self.local):
            for value in (None, 0, 2, True, 1.0, "1"):
                data = team()
                if value is None:
                    del data["version"]
                else:
                    data["version"] = value
                self.invalid(path, data)

    def test_fm_104_shape(self):
        self.create()
        self.assertTrue(self.shared.is_file())
        for data in ({}, {"version": 1}, {"version": 1, "roles": []}, {"version": 1, "roles": {}}):
            self.invalid(self.shared, data)
        for role in SEATS:
            data = team()
            del data["roles"][role]
            self.invalid(self.shared, data)
            for value in ({}, None, [], {"model": "missing-provider"}):
                data["roles"][role] = value
                self.invalid(self.shared, data)
        for keys in ((), ("roles",), ("roles", DEV)):
            data = team()
            target = data
            for key in keys:
                target = target[key]
            target["unknown"] = SECRET
            self.invalid(self.shared, data)

    def test_fm_105_values(self):
        self.create()
        self.assertTrue(self.shared.is_file())
        for path in (self.shared, self.local):
            for key in ("provider", "model", "prompt"):
                values = ["", " \t\n", None, 1, True, [], {}]
                if key == "provider":
                    values.extend(["Codex", "codex ", SECRET])
                for value in values:
                    data = team()
                    data["roles"][DEV][key] = value
                    self.invalid(path, data, DEV, key)

    def test_fm_106_invalid_local(self):
        self.create()
        for data in ({}, {"version": 1}, {"version": 1, "roles": {}}, local(),
                     {"version": 1, "roles": {"other": {"provider": A}}},
                     local(unknown=SECRET), dict(local(model="a"), unknown=SECRET)):
            self.invalid(self.local, data)
        self.invalid(self.local, local(provider=SECRET), args=("--assign", LEAD + "=" + C))

    def test_fm_107_paths(self):
        self.create()
        self.assertEqual(self.show(), team())
        outside = self.ws.sandbox / "outside"
        outside.mkdir()
        (outside / "AGENTS.md").write_text("legacy", encoding="utf-8")
        for path in (self.root, outside, self.root / "missing", "", self.project / "src"):
            self.reject("team", "show", path, "--json")

    def test_fm_108_links(self):
        self.ws.require_links()
        self.create()
        self.assertTrue(self.shared.is_file())
        write(self.local, local(prompt=SECRET))
        for relative in (TEAM, LOCAL, ROLES / f"{DEV}.md", ROLES, TEAM.parent, LOCAL.parent):
            path = self.project / relative
            target = self.ws.sandbox / "outside"
            path.rename(target)
            for dest in (target, "missing", path.name):
                path.symlink_to(dest, target_is_directory=target.is_dir())
                self.broken(path.name)
                path.unlink()
            target.rename(path)

    def test_fm_109_passive(self):
        # Reading configuration must never launch an agent, even when it is on PATH.
        tools = self.ws.sandbox / "bin"
        tools.mkdir()
        for name in ("claude", "codex", "antigravity", "agy", "gemini"):
            exe = tools / (name + ".cmd" if os.name == "nt" else name)
            exe.write_bytes(b"exit 1\n")
            exe.chmod(0o755)
        self.ws.env["PATH"] = os.pathsep.join([str(tools), self.ws.env.get("PATH", "")])
        popen = subprocess.Popen

        def only_git(args, *rest, **kwargs):
            self.assertIsInstance(args, (list, tuple))
            self.assertIn(Path(args[0]).name.lower(), ("git", "git.exe"))
            return popen(args, *rest, **kwargs)

        with patch("subprocess.Popen", only_git), patch("os.system", side_effect=AssertionError):
            invoke = self.fixture.inject
            result = invoke("new-project", v2.PROJECT, "--non-interactive", "--skill-mode", "copy")
            self.assertEqual(result.returncode, 0, result.stderr)
            write(self.local, local(prompt=SECRET))
            result = invoke("team", "show", self.project, "--json")
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(json.loads(result.stdout)["roles"][LEAD]["prompt"], SECRET)
            result = invoke("doctor", self.project, "--json")
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertNotIn(SECRET, result.stdout + result.stderr)
            write(self.local, local(provider=SECRET, prompt=SECRET))
            for args in (("team", "show"), ("doctor",)):
                result = invoke(*args, self.project, "--json")
                self.assertEqual(result.returncode, 1)
                self.assertNotIn(SECRET, result.stdout + result.stderr)

    def test_fm_110_rollback(self):
        template = self.templates / f"{LEAD}.md.template"
        self.assertTrue(template.is_file(), template)
        original = template.read_bytes()
        args = ("new-project", v2.PROJECT, "--non-interactive", "--skill-mode", "copy")
        template.unlink()
        self.reject(*args)
        template.write_bytes(b"{{UNKNOWN_ROLE_VALUE}}")
        self.reject(*args)
        template.write_bytes(original)

        sibling = self.project.parent / "keep"
        sibling.parent.mkdir()
        sibling.write_bytes(b"keep")
        before = v2.snapshot(self.root)
        # Inject through the public API because Path.open delegates differently across Python versions.
        original_open = Path.open
        attempts = []

        def deny(path, mode="r", *extra, **kwargs):
            if ("w" in mode and path.match(TEAM.as_posix())
                    and path.absolute().parents[2] == self.project.parent):
                attempts.append(path)
                raise PermissionError("write denied")
            return original_open(path, mode, *extra, **kwargs)

        with patch.object(Path, "open", deny):
            result = self.fixture.inject(*args)
        self.assertTrue(attempts)
        self.assertEqual(result.returncode, 1)
        self.assertTrue(result.stderr.strip())
        self.assertNotIn("Traceback", result.stderr)
        self.assertEqual(v2.snapshot(self.root), before)

    def test_fm_111_layers(self):
        self.create()
        self.assertTrue(self.shared.is_file())
        write(self.local, local(provider=C, model="only-c"))
        args = ("--assign", LEAD + "=" + A)
        self.invalid(self.shared, team((SECRET, C, X)), args=args)
        data = team()
        data["roles"][LEAD].update(model="old-a", prompt="retain")
        write(self.shared, data)
        del data["roles"][LEAD]["model"]
        self.assertEqual(self.show(*args), data)

    def test_fm_112_lost_team(self):
        self.create()
        self.assertIn(TEAM.as_posix(), v2.read(self.project / "AGENTS.md"))
        shutil.rmtree(self.project / TEAM.parent)
        self.broken(TEAM.parent.name)

    def test_fm_113_schema(self):
        for role in SEATS:
            template = self.templates / f"{role}.md.template"
            self.assertTrue(template.is_file(), template)
            original = template.read_bytes()
            template.write_bytes(b"   \n\t")
            self.reject("new-project", v2.PROJECT, "--non-interactive")
            template.write_bytes(original)

        path = self.ws.config / "schemas/team.schema.json"
        self.assertTrue(path.is_file(), path)
        schema = json.loads(v2.read(path))

        def resolve(node):
            if "$ref" in node:
                target = schema
                for key in node["$ref"].split("/")[1:]:
                    target = target[key]
                return target
            return node

        self.assertCountEqual(schema["required"], ("version", "roles"))
        version = resolve(schema["properties"]["version"])
        self.assertEqual(version.get("const", version.get("enum", [None])[0]), 1)
        roles = resolve(schema["properties"]["roles"])
        self.assertCountEqual(roles["required"], SEATS)
        self.assertCountEqual(roles["properties"], SEATS)
        for seat in SEATS:
            role = resolve(roles["properties"][seat])
            self.assertCountEqual(role["required"], ["provider"])
            self.assertCountEqual(role["properties"], ("provider", "model", "prompt"))
            self.assertCountEqual(resolve(role["properties"]["provider"])["enum"], PROVIDERS)

    def test_fm_114_assignments(self):
        self.create("--assign", LEAD + "=" + X)
        self.assertEqual(self.show(), team((X, C, X)))
        new = ("new-project", "fresh/sample", "--non-interactive")
        show = ("team", "show", self.project, "--json")
        for value in ("", "=", "other=codex", "tech-lead=unknown", "tech-lead=", "=codex",
                      "tech-lead", "tech-lead=codex=codex"):
            for cmd in (new, show):
                self.reject(*cmd, "--assign", value, usage=True)
        for value in (C, X):
            for cmd in (new, show):
                self.reject(*cmd, "--assign", DEV + "=" + C, "--assign", DEV + "=" + value, usage=True)
        self.reject(*new, "--team", "custom", usage=True)
        self.reject(*new, "--team", "custom", "--assign", QA + "=" + A,
                    "--assign", DEV + "=" + C, usage=True)

    def test_fm_115_personal_excludes(self):
        excludes = self.ws.sandbox / "personal-excludes"
        self.ws.env.update(GIT_CONFIG_COUNT="1", GIT_CONFIG_KEY_0="core.excludesFile",
                           GIT_CONFIG_VALUE_0=str(excludes))

        def check(case):
            name, patterns = case
            excludes.write_text("\n".join(patterns) + "\n", encoding="utf-8")
            project = self.create(name=f"my-oss/{name}")
            count = self.ws.command(project, ["git", "rev-list", "--count", "HEAD"])
            self.assertEqual(count.stdout.strip(), "1")
            head = self.ws.command(project, ["git", "ls-tree", "-r", "--name-only", "HEAD"])
            paths = set(head.stdout.splitlines())
            self.assertFalse(set(REQUIRED_TRACKED) - paths)
            for forbidden in v21.FORBIDDEN:
                prefix = forbidden.as_posix()
                self.assertFalse([p for p in paths if p == prefix or p.startswith(prefix + "/")])

        self.fixture.variants([
            ("file", ["team.json"]), ("folder", [".tri-agent/"]),
            ("contents", [".tri-agent/**", *v2.RULES, ".gitignore"]),
        ], check)

    def test_fm_116_missing_index(self):
        self.create()
        self.fixture.doctor()
        clone = self.root / "my-oss/copy"
        shutil.copytree(self.project, clone, ignore=shutil.ignore_patterns(".git"))

        def compatible(project):
            before = v2.snapshot(project)
            result = self.ws.cli_result("doctor", project, "--json")
            self.assertIs(json.loads(result.stdout)["ok"], True)
            self.assertEqual(v2.snapshot(project), before)

        compatible(clone)
        legacy = self.root / "my-oss/legacy"
        shutil.copytree(self.project, legacy)
        self.ws.command(legacy, ["git", "rm", "--cached", "-q", "--", *REQUIRED_TRACKED])
        shutil.rmtree(legacy / TEAM.parent)
        (legacy / "AGENTS.md").write_text("旧プロジェクト", encoding="utf-8")  # i18n fixture
        compatible(legacy)

        def check(missing):
            self.ws.git("rm", "--cached", "-q", "--", *missing)
            try:
                for path in missing:
                    self.assertTrue((self.project / path).is_file(), path)
                before = v2.snapshot(self.project)
                self.fixture.doctor("error", *missing)
                self.assertEqual(v2.snapshot(self.project), before)
            finally:
                self.ws.git("add", "-f", "--", *missing)

        self.fixture.variants([(path,) for path in REQUIRED_TRACKED] + [REQUIRED_TRACKED], check)

    def test_fm_117_parent_rollback(self):
        mkdir = os.mkdir

        def check(category):
            target = self.root / category / "sample"
            if category == "existing":
                target.parent.mkdir()
            expected = v2.snapshot(self.root)
            attempts = []

            def interrupt(path, proceed):
                nonlocal expected
                if not attempts and path.parent == target.parent:
                    self.assertTrue(target.parent.is_dir())
                    attempts.append(path)
                    if category != "race":
                        raise PermissionError("project mkdir denied")
                    # Compete for the final path even when generation uses a temporary sibling.
                    mkdir(target)
                    (target / "keep").write_bytes(b"other project")
                    expected = v2.snapshot(self.root)
                return proceed()

            with observe_mkdir(interrupt):
                result = self.fixture.inject("new-project", f"{category}/sample", "--non-interactive")
            self.assertTrue(attempts)
            self.assertEqual(result.returncode, 1)
            self.assertTrue(result.stderr.strip())
            self.assertNotIn("Traceback", result.stderr)
            after = v2.snapshot(self.root)
            self.assertFalse([p for p in expected.keys() | after.keys() if expected.get(p) != after.get(p)])

        self.fixture.variants(("existing", "race", "fresh"), check)

    def test_fm_118_duplicate_team(self):
        def check(first):
            self.reject("new-project", f"{first}/sample", "--non-interactive",
                        "--team", first, "--team", "standard", usage=True)

        self.fixture.variants(("standard", "codex-only", "custom"), check)

    def test_fm_119_replaced_directories(self):
        mkdir = os.mkdir

        def check(category):
            parent = self.root / category
            expected = None
            identities = {}

            def interrupt(target, proceed):
                nonlocal expected
                replaced = target.parent
                if category == "project":
                    if target.name != "src" or replaced.parent != parent:
                        return proceed()
                elif replaced != parent:
                    return proceed()
                moved = replaced.with_name("moved-" + category)
                replaced.rename(moved)
                mkdir(replaced)
                if category == "project":
                    (replaced / "keep").write_bytes(b"keep")
                identities.update({p: p.stat() for p in (replaced, moved)})
                expected = v2.snapshot(self.root)
                raise PermissionError("mkdir denied")

            with observe_mkdir(interrupt):
                result = self.fixture.inject("new-project", f"{category}/sample", "--non-interactive")
            self.assertIsNotNone(expected)
            self.assertEqual(result.returncode, 1)
            self.assertTrue(result.stderr.strip())
            self.assertNotIn("Traceback", result.stderr)
            after = v2.snapshot(self.root)
            self.assertFalse([p for p in expected.keys() | after.keys() if expected.get(p) != after.get(p)])
            for path, original in identities.items():
                self.assertTrue(os.path.samestat(original, path.stat()), path.name)

        self.fixture.variants(("project", "parent"), check)

    def test_fm_120_intermediate_paths(self):
        self.create()
        for base in (Path(), self.root):
            self.assertEqual(self.show(path=base / v2.PROJECT / "src/.."), team())

        def check(case):
            base, relative = case
            self.reject("team", "show", base / relative, "--json")

        invalid = ("my-oss/missing/../sample", "my-oss/sample/AGENTS.md/..")
        self.fixture.variants(itertools.product((Path(), self.root), invalid), check)

    def test_fm_121_alias_targets(self):
        self.ws.require_links()
        self.create()
        write(self.local, local(prompt=SECRET))
        expected = team()
        expected["roles"][LEAD]["prompt"] = SECRET
        parent = self.project.parent
        (parent / "valid").symlink_to("sample", target_is_directory=True)
        for path in ("my-oss/valid", "my-oss/sample/src/.."):
            self.assertEqual(self.show(path=path), expected)

        invalid = []
        for name, target in (("bad", "missing/../sample"), ("badfile", "sample/AGENTS.md/..")):
            alias, chain = parent / name, parent / ("chain-" + name)
            alias.symlink_to(target, target_is_directory=True)
            chain.symlink_to(name, target_is_directory=True)
            # Some operating systems, including Windows, may collapse .. in the link target.
            invalid.extend(p.relative_to(self.root) for p in (alias, chain) if not p.is_dir())
        if not invalid:
            self.skipTest("The OS resolved all aliases to existing directories")
        self.fixture.variants(invalid, lambda path: self.reject("team", "show", path, "--json"))

    def test_fm_122_explicit_root(self):
        self.create()
        write(self.local, local(prompt=SECRET))
        cmd = [sys.executable, self.ws.cli, "team", "show", v2.PROJECT, "--json"]

        def invoke(*args):
            before = v2.snapshot(self.ws.sandbox)
            result = self.ws.command(self.root, [*cmd, *args], expected=(0, 1, 2))
            self.assertEqual(v2.snapshot(self.ws.sandbox), before)
            return result

        for args in ((), ("--root", "my-oss/..")):
            result = invoke(*args)
            self.assertEqual(result.returncode, 0)
            self.assertEqual(json.loads(result.stdout)["roles"][LEAD]["prompt"], SECRET)

        def check(root):
            result = invoke("--root", root)
            self.assertIn(result.returncode, (1, 2))
            self.assertEqual(result.stdout, "")
            self.assertTrue(result.stderr.strip())
            self.assertNotIn("Traceback", result.stderr)
            self.assertNotIn(SECRET, result.stderr)

        self.fixture.variants(("missing/..", ".devconfig/devctl.py/../..", ""), check)

    def publication_conflict(self, timing, kind):
        parent = self.root / f"{timing}-{kind}"
        project, moved = parent / "sample", parent / "moved"
        mkdir = os.mkdir
        building = expected = None
        identities = {}

        def occupy():
            nonlocal expected
            if project.exists():
                project.rename(moved)
                identities[moved] = moved.stat()
            if kind == "file":
                project.write_bytes(b"keep")
            else:
                mkdir(project)
                if kind == "filled":
                    (project / "AGENTS.md").write_bytes(b"other rules")
                    (project / "keep").write_bytes(b"keep")
            identities[project] = project.stat()
            # Only the competing and displaced objects may remain after cleanup.
            expected = {p: v for p, v in v2.snapshot(parent).items()
                        if p.parts[0] in (project.name, moved.name)}

        def before_publish(target):
            if timing == "publish" and expected is None and target == project:
                occupy()

        def create(target, proceed):
            nonlocal building
            before_publish(target)
            if building is None and target.parent == parent:
                building = target
                proceed()
                if timing == "early":
                    occupy()
                return
            if building is not None and target == building / "src":
                if timing == "early":
                    raise PermissionError("src mkdir denied")
                if timing == "src" and expected is None:
                    occupy()
            return proceed()

        def observe(operation):
            def rename(src, dst, *args, **kwargs):
                before_publish(Path(dst).absolute())
                return operation(src, dst, *args, **kwargs)
            return rename

        with observe_mkdir(create), patch("os.rename", observe(os.rename)), \
                patch("os.replace", observe(os.replace)), patch("subprocess.Popen", wraps=subprocess.Popen) as calls:
            result = self.fixture.inject("new-project", f"{parent.name}/sample", "--non-interactive")
        self.assertIsNotNone(expected)
        self.assertEqual(result.returncode, 1)
        self.assertTrue(result.stderr.strip())
        self.assertNotIn("Traceback", result.stderr)
        self.assertNotRegex(result.stdout, r"(?i)project.*(?:created|published)|(?:created|published).*project|success")
        self.assertFalse(any("commit" in call.args[0] for call in calls.call_args_list))
        self.assertEqual(v2.snapshot(parent), expected)
        for path, original in identities.items():
            self.assertTrue(os.path.samestat(original, path.stat()), path.name)

    def test_fm_123_publish_conflict(self):
        cases = [("src", kind) for kind in ("empty", "filled", "file")]
        self.fixture.variants(cases + [("publish", "empty")], lambda case: self.publication_conflict(*case))

    def test_fm_124_early_conflict(self):
        self.fixture.variants(("empty", "filled", "file"), lambda kind: self.publication_conflict("early", kind))

    def test_fm_125_git_identity(self):
        config = self.ws.sandbox / "gitconfig"
        config.write_bytes(b'[includeIf "gitdir:**/my-oss/sample/.git"]\n    path = project-identity\n')
        (config.parent / "project-identity").write_bytes(b"[user]\n    name = Project Contributors\n")
        self.ws.env["GIT_CONFIG_GLOBAL"] = str(config)
        self.create()
        self.assertEqual(self.ws.git("log", "--format=%an%n%cn").splitlines(), ["Project Contributors"] * 2)

    def test_fm_126_commit_failure(self):
        self.ws.env.update(GIT_CONFIG_COUNT="1", GIT_CONFIG_KEY_0="commit.gpgSign",
                           GIT_CONFIG_VALUE_0="invalid-bool")
        before = v2.snapshot(self.ws.sandbox)
        result = self.ws.cli_result("new-project", v2.PROJECT, "--non-interactive", expected=1)
        self.assertEqual(v2.snapshot(self.ws.sandbox), before)
        self.assertTrue(result.stderr.strip())
        self.assertNotIn("Traceback", result.stderr)
        self.assertEqual(result.stdout, "")

    def test_fm_127_license_author(self):
        config = self.ws.sandbox / "gitconfig"
        config.write_bytes(b'[user]\n    name = Workspace Contributors\n'
                           b'[includeIf "gitdir:**/my-oss/*/.git"]\n    path = project-identity\n')
        (config.parent / "project-identity").write_bytes(b"[user]\n    name = Project Contributors\n")

        def check(case):
            name, expected, *args = case
            self.ws.env["GIT_CONFIG_GLOBAL"] = os.devnull if name == "unset" else str(config)
            project = self.create(*args, name="my-oss/" + name)
            text = self.ws.command(project, ["git", "show", "HEAD:LICENSE"]).stdout
            self.assertNotIn("Workspace Contributors", text)
            self.assertRegex(text, r"(?m)^Copyright \(c\) \d{4} " + expected + "$")

        self.fixture.variants([
            ("sample", "Project Contributors"),
            ("explicit", "Explicit Contributors", "--author", "Explicit Contributors"),
            ("unset", "Project Contributors"),
        ], check)


if __name__ == "__main__":
    unittest.main()
