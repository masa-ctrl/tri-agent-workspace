"""QA-V23-001 / v2.3-FM-1. Check entry points, role policies and guidance."""

import re
import unittest

import test_pipeline_contract_v21 as v21


ROLES = v21.TEMPLATES / "roles"
QA = ROLES / "qa-spec-controller.md.template"
CLAUDE = v21.TEMPLATES / "CLAUDE.md.template"
GEMINI = v21.TEMPLATES / "GEMINI.md.template"


class RoleContract(unittest.TestCase):
    def doc(self, path, *terms):
        self.assertTrue(path.is_file(), path)
        text = v21.normalize(path.read_text(encoding="utf-8-sig"))
        for term in terms:
            self.assertRegex(text, "(?i)" + term, path)
        return text

    def test_fm_086_entries(self):
        self.doc(v21.COMMON, r"\.tri-agent/team\.json", r"\.tri-agent/roles/",
                 r"Tech Lead", "Implementer", "QA|verification")
        for path in (CLAUDE, GEMINI):
            entry = self.doc(path, r"AGENTS\.md")
            self.assertNotRegex(entry, r"(?i)(?:you are|\.md - \{\{PROJECT_NAME\}\})"
                                       r"\s*(?:the )?(?:Tech Lead|Implementer|QA)\b", path)
        self.assertRegex(CLAUDE.read_text(encoding="utf-8-sig"), r"(?m)^\s*@(?:\./)?AGENTS\.md\s*$")

    def test_fm_088_responsibilities(self):
        self.doc(v21.LEAD, v21.MATRIX_NAME, r"approv|review", v21.RETURN, "implement")
        self.doc(QA, "qa-spec-controller", r"skill", v21.MATRIX_NAME, r"test",
                 r"independent (?:review|verif)")
        for path in (v21.LEAD, v21.DEV, QA):
            self.assertNotRegex(self.doc(path), r"(?i)\b(?:antigravity|claude[- ]code|codex)\b", path)

    def test_fm_089_sessions(self):
        common = self.doc(v21.COMMON, r"(?:separate|distinct|different|independent).{0,30}sessions?")
        self.assertTrue(v21.together(common, (
            r"same|single|multiple", r"provider|service|agent", r"role|seat",
            r"explicit|specify|specified", r"confirm|ask|request|do not guess|stop|wait|require",
        ), 340), "Require an explicit role when one provider fills multiple seats")
        review = " ".join(self.doc(path) for path in (QA, v21.LEAD, v21.RUNBOOK, v21.COMMON))
        self.assertTrue(v21.together(review, (
            r"independent (?:review|verification)", r"fresh|new|separate|different", "session"
        ), 180), "Use a fresh session for independent review")

    def test_fm_090_guidance(self):
        for path in (v21.CONFIG.parent / "README.md", v21.README, v21.GUIDE, v21.RUNBOOK):
            guide = self.doc(path, r"team show|\.tri-agent/team\.json")
            self.assertNotRegex(guide, r"(?i)(?:edit|change|update) (?:the )?role table.{0,65}AGENTS\.md", path)
        self.doc(v21.README, "--team", "--assign", r"\.local/team\.local\.json", "standard",
                 r"precedence|override")
        self.doc(v21.RUNBOOK, r"example|sample", r"claude", r"codex")


if __name__ == "__main__":
    unittest.main()
