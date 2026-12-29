"""QA-V25-001 / v2.5-FM-1. Source language, public guides and internal links."""

import html
import io
import re
import subprocess
import tokenize
import unittest
from urllib.parse import unquote, urlsplit

import test_devctl_v2 as v2
from test_devctl_v25 import JAPANESE
import test_pipeline_contract_v21 as docs


ROOT = docs.CONFIG.parent
VERSIONS = ("2", "21", "23", "24", "25", "26", "27")
CLI_TESTS = {docs.CONFIG / f"tests/test_devctl_v{v}.py" for v in VERSIONS}
MATRICES = {docs.CONFIG / f"docs/specifications/v2.{v}-failure-matrix.md" for v in "134567"}
TEMPLATES = {
    docs.TEMPLATES / name for name in (
        "AGENTS.md.template", "CLAUDE.md.template", "GEMINI.md.template", "README.md.template",
        "STATUS.md.template", "AI_DRIVEN_DEVELOPMENT_PRACTICE.md", "claude-settings.json.template",
        "codex-config.toml.template", "editorconfig.template", "gitattributes.template",
        "gitignore.template", "roles/tech-lead.md.template", "roles/implementer.md.template",
        "roles/qa-spec-controller.md.template",
    )
}
ENGLISH = (
    {docs.CONFIG / name for name in (
        "devctl.py", "lib/__init__.py", "lib/live.py", "lib/team.py", "new-project.sh",
        "global-rules.md", "schemas/handoff.schema.json", "schemas/live-stream.schema.json",
        "schemas/team.schema.json",
    )}
    | TEMPLATES | MATRICES | CLI_TESTS
    | {docs.CONFIG / f"tests/test_pipeline_contract_v2{v}.py" for v in "134567"}
    | {docs.SKILLS / skill / "SKILL.md" for skill in v2.REQUIRED_SKILLS}
)
READMES = (ROOT / "README.md", docs.README)
KNOWLEDGE = ROOT / "shared/knowledge"
GUIDES = (*READMES, ROOT / "CHANGELOG.md", ROOT / "CONTRIBUTING.md", ROOT / "SECURITY.md",
          KNOWLEDGE / "README.md", KNOWLEDGE / "2026-12-26-multi-agent-pipeline-v2.1.md")
JA = r"\u65e5\u672c\u8a9e"
MARKER = "# i18n fixture"


def fixture_lines(source):
    """Permit only single-line string tokens followed by the exact fixture comment."""
    marked = set()
    strings = {}
    for token in tokenize.generate_tokens(io.StringIO(source).readline):
        line, col = token.start
        if token.type == tokenize.COMMENT and token.string == MARKER:
            marked.add(line)
        if token.type in (tokenize.STRING, getattr(tokenize, "FSTRING_MIDDLE", None)):
            if line == token.end[0] and not token.string.isascii():
                strings.setdefault(line, []).append((col, token.end[1]))
    return {line: strings.get(line, []) for line in marked}


def source_issues(path):
    source = v2.read(path)
    permitted = fixture_lines(source) if path in CLI_TESTS else {}
    for number, line in enumerate(source.splitlines(), 1):
        spans = permitted.get(number, [])
        for start, end in reversed(spans):
            line = line[:start] + line[end:]
        if JAPANESE.search(line) or (number in permitted and not spans):
            yield f"{path.relative_to(ROOT)}:{number}"


def markdown_text(source):
    """Remove fenced examples and comments while retaining inline heading text."""
    fence = None
    visible = []
    for line in source.splitlines():
        if fence:
            if re.fullmatch(r" {0,3}" + fence + r"\s*", line):
                fence = None
            continue
        opening = re.match(r" {0,3}(`{3,}|~{3,})", line)
        if opening:
            marks = opening[1]
            fence = marks[0] + "{%d,}" % len(marks)
            continue
        visible.append(line)
    return re.sub(r"<!--.*?-->", "", "\n".join(visible), flags=re.S)


def anchors(text):
    """Generate GitHub-style heading IDs, including duplicate suffixes."""
    found = set()
    lines = text.splitlines()
    for i, line in enumerate(lines):
        header = re.match(r"^ {0,3}#{1,6}\s+(.+)", line)
        if header:
            title = re.sub(r"\s+#+\s*$", "", header[1])
        elif i and re.fullmatch(r" {0,3}(?:=+|-+)\s*", line) and lines[i - 1].strip():
            title = lines[i - 1]
        else:
            continue
        title = re.sub(r"\[([^]]*)\]\([^)]*\)", r"\1", title)
        title = re.sub(r"<[^>]*>", "", html.unescape(title))
        slug = re.sub(r"[^\w -]", "", title.strip().lower()).replace(" ", "-")
        candidate = slug
        index = 0
        while candidate in found:
            index += 1
            candidate = f"{slug}-{index}"
        found.add(candidate)
    found.update(re.findall(r'<(?:a|h[1-6])\b[^>]*\b(?:id|name)=["\']([^"\']+)', text, re.I))
    return found


def destinations(text):
    """Read inline links, images and reference definitions outside examples."""
    text = re.sub(r"(`+)(.+?)\1", "code", text)
    target = r"<([^>\n]+)>|((?:\\.|[^\s()\\]|\([^()\n]*\))+)"
    links = re.compile(r"(?m)(?:\]\(\s*|^ {0,3}\[[^\]\n]+\]:\s*)(?:" + target + ")")
    for match in links.finditer(text):
        yield re.sub(r"\\([() ])", r"\1", match[1] or match[2])


def link_issues(documents):
    headings = {path: anchors(text) for path, text in documents.items()}
    for source, text in documents.items():
        for href in destinations(text):
            url = urlsplit(html.unescape(href))
            if url.scheme or url.netloc:
                continue
            path = unquote(url.path)
            base = ROOT if path.startswith("/") else source.parent
            target = (base / path.lstrip("/")).resolve() if path else source
            problem = f"{source.relative_to(ROOT)} -> {href}"
            if not target.is_relative_to(ROOT) or not target.exists():
                yield problem
            elif url.fragment:
                if target.is_dir():
                    target /= "README.md"
                if unquote(url.fragment) not in headings.get(target, set()):
                    yield problem


class EnglishContracts(unittest.TestCase):
    def test_fm_165_english_sources(self):
        self.assertEqual(len(ENGLISH), 48)
        issues = []
        for path in sorted(ENGLISH):
            if not path.is_file():
                issues.append(f"Missing {path.relative_to(ROOT)}")
            else:
                hits = list(source_issues(path))
                if hits:
                    issues.append(f"{hits[0]} ({len(hits)} offending lines)")
        if issues:
            self.fail("Unexpected Japanese or misplaced fixture marker at\n" + "\n".join(issues))

    def test_fm_166_english_defaults(self):
        # The existing Windows wrapper has a separate PowerShell 5.1 ASCII constraint.
        for name in ("devctl.py", "new-project.ps1"):
            self.assertTrue((docs.CONFIG / name).read_bytes().isascii(), name)
        for path, subject in ((docs.COMMON, "response|reply|report|output"),
                              (docs.SKILLS / "record-learning/SKILL.md", "entries|entry|knowledge|record"),
                              (docs.SKILLS / "phase-retrospective/SKILL.md", "retrospective|review")):
            text = docs.normalize(v2.read(path))
            self.assertTrue(docs.together(text, ("English", subject), 140), path)
            self.assertNotRegex(text, r"(?i)(?:write|respond|report).{0,55}in Japanese\b", path)

    def test_fm_168_bilingual_structure(self):
        for path in GUIDES:
            parts = re.split(r"(?m)^## (English|" + JA + r")\s*$", v2.read(path))
            self.assertEqual(parts[1::2], ["English", "\u65e5\u672c\u8a9e"], path)
            self.assertRegex(parts[2], r"[A-Za-z]{3}", path)
            self.assertRegex(parts[4], JAPANESE, path)
        index = v2.read(KNOWLEDGE / "INDEX.md")
        self.assertRegex(index, r"^# [A-Za-z]", "English-first knowledge index")
        self.assertRegex(index, JAPANESE)
        issues = ROOT / ".github/ISSUE_TEMPLATE"
        templates = set(issues.glob("*.md"))
        self.assertTrue({issues / "bug_report.md", issues / "feature_request.md"} <= templates)
        for path in (*sorted(templates), ROOT / ".github/pull_request_template.md"):
            source = v2.read(path)
            headings = re.findall(r"(?m)^## .+$", source)
            self.assertTrue(headings, path)
            if path.parent == issues:
                for field in ("name", "about"):
                    self.assertRegex(source, rf"(?m)^{field}: .+", path)
            else:
                self.assertRegex(source, r"(?m)^- \[ \] .+", path)
            for line in headings + re.findall(r"(?m)^(?:(?:name|about): |- \[ \] ).+$", source):
                english, sep, japanese = line.partition(" / ")
                self.assertTrue(sep, line)
                self.assertNotRegex(english, JAPANESE)
                self.assertRegex(english, r"[a-zA-Z]", line)
                self.assertRegex(japanese, JAPANESE, line)

    def test_fm_178_language_customization(self):
        for path in READMES:
            english = docs.normalize(re.split(r"(?m)^## " + JA + r"\s*$", v2.read(path))[0])
            self.assertTrue(docs.together(english, (r"CLI|devctl", r"messages?|diagnostics?|output", "English"), 170),
                            f"{path.name} must describe English CLI diagnostics")
            self.assertTrue(docs.together(english, (
                r"agent|response|repl(?:y|ies)|report", "language|Japanese", r"customi[sz]|edit|change|configure|adjust",
                r"template|AGENTS\.md", r"skills?|SKILL\.md",
            ), 650), f"{path} must explain how to change agent output via templates and skills")
            self.assertNotRegex(english, r"(?i)devctl(?:\.py)? [^.]{0,60}--(?:lang(?:uage)?|locale)\b")

    def test_fm_179_no_stale_language_claims(self):
        stale = (
            r"(?:CLI (?:messages|diagnostics|output)|rules|templates).{0,50}(?:are|is) (?:written )?in Japanese",
            r"Japanese by default|default language is Japanese|contract tests.{0,45}Japanese phrases",
            r"(?:CLI|\u30eb\u30fc\u30eb|\u65e2\u5b9a).{0,35}\u306f" + JA + r"\u3067(?:\u3042|\u66f8)",
            r"\u65e2\u5b9a\u306f" + JA,
            r"\u5951\u7d04\u30c6\u30b9\u30c8.{0,35}" + JA + r"\u306e\u8a9e\u53e5",
        )
        for path in (*GUIDES, KNOWLEDGE / "INDEX.md"):
            for line in v2.read(path).splitlines():
                self.assertNotRegex(line, "(?i)" + "|".join(stale), path)

    def test_fm_180_link_and_anchor_integrity(self):
        tracked = subprocess.check_output(["git", "ls-files", "-z", "--", "*.md"], cwd=ROOT)
        paths = {ROOT / name for name in tracked.decode("utf-8").split("\0") if name}
        self.assertIn(ROOT / "README.md", paths)
        # Include the approved matrix even before its first commit.
        documents = {path: markdown_text(v2.read(path)) for path in paths | MATRICES}
        broken = sorted(link_issues(documents))
        self.assertFalse(broken, "Broken Markdown destinations\n" + "\n".join(broken))


if __name__ == "__main__":
    unittest.main()
