"""QA-V23-001 / v2.3-FM-1。共通の入口、ロール規約、利用ガイドの整合性。"""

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
                 r"Tech Lead|テックリード", "Implementer|実装", "QA|検証")
        for path in (CLAUDE, GEMINI):
            entry = self.doc(path, r"AGENTS\.md")
            self.assertNotRegex(entry, r"(?i)(?:ここには|あなたは|you are|\.md - \{\{PROJECT_NAME\}\})"
                                       r"\s*(?:the )?(?:Tech Lead|Implementer|QA)\b", path)
        self.assertRegex(CLAUDE.read_text(encoding="utf-8-sig"), r"(?m)^\s*@(?:\./)?AGENTS\.md\s*$")

    def test_fm_088_responsibilities(self):
        self.doc(v21.LEAD, v21.MATRIX_NAME, r"承認|審査", r"差し?戻", "実装|Implementer")
        self.doc(QA, "qa-spec-controller", r"スキル|skill", v21.MATRIX_NAME, r"テスト|試験",
                 r"独立.{0,10}(?:レビュー|検証)|independent review")
        for path in (v21.LEAD, v21.DEV, QA):
            self.assertNotRegex(self.doc(path), r"(?i)\b(?:antigravity|claude[- ]code|codex)\b", path)

    def test_fm_089_sessions(self):
        common = self.doc(v21.COMMON, r"別.{0,10}セッション|セッション.{0,16}(?:分|別|独立)")
        self.assertTrue(v21.together(common, (
            r"同じ|同一|複数", r"プロバイダ|サービス|provider|エージェント|複数席",
            r"ロール|役割|担当", r"明示|指定", r"確認|尋ね|求め|推測しない|決めつけない|停止|待つ|必須",
        ), 230), "同一サービスが複数席のとき、担当を推測せず指定を求める手順")
        review = " ".join(self.doc(path) for path in (QA, v21.LEAD, v21.RUNBOOK, v21.COMMON))
        self.assertTrue(v21.together(review, (
            r"独立レビュー|独立検証|独立したレビュー", r"新し[いく]|新規|新たな|別の|独立した", "セッション"
        ), 120), "独立レビュー用の新しいセッション")

    def test_fm_090_guidance(self):
        for path in (v21.CONFIG.parent / "README.md", v21.README, v21.GUIDE, v21.RUNBOOK):
            guide = self.doc(path, r"team show|\.tri-agent/team\.json")
            self.assertNotRegex(guide, r"(?i)AGENTS\.md.{0,8}ロール表を編集|edit the role table.{0,65}AGENTS\.md", path)
        self.doc(v21.README, "--team", "--assign", r"\.local/team\.local\.json", "standard",
                 r"優先|上書き|precedence|override")
        self.doc(v21.RUNBOOK, r"例|example", r"claude", r"codex")


if __name__ == "__main__":
    unittest.main()
