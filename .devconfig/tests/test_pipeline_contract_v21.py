"""QA-V21-001 / FM-065〜080。規約の正本と、各担当が実際に読む手順を検査する。"""

from pathlib import Path
import re
import unicodedata
import unittest


CONFIG = Path(__file__).resolve().parents[1]
TEMPLATES = CONFIG / "templates"
SKILLS = CONFIG.parent / "shared/skills"
COMMON = TEMPLATES / "AGENTS.md.template"
LEAD = TEMPLATES / "roles/tech-lead.md.template"
DEV = TEMPLATES / "roles/implementer.md.template"
GUIDE = TEMPLATES / "AI_DRIVEN_DEVELOPMENT_PRACTICE.md"
RUNBOOK = SKILLS / "orchestrate-agents/SKILL.md"
QA = SKILLS / "qa-spec-controller/SKILL.md"
MATRIX = SKILLS / "failure-matrix/SKILL.md"
README = CONFIG / "README.md"
GLOBAL = CONFIG / "global-rules.md"

LEADER = r"Tech\s*Lead|テックリード|代理"
FORBID = r"禁[止ずじ]|不可|認めない|してはならない|しない|させない|NG|must not"
ONLY = r"のみ|だけ|限定|限[りるっ]|に限|only"
HANDOFF = r"handoff|引き継ぎ|引継ぎ"
IMPORTANT_ONLY = (r"重要.{0,15}(?:のみ|だけ|限定|に限)|(?:限定|限る).{0,10}重要"
                  r"|軽微.{0,8}通常.{0,12}(?:不要|任意)")
OLD_HANDOFF = (r"YYYY-MM-DD-HHmm-<slug>\.json", r"全(?:ての)?タスク.{0,18}JSON.{0,6}必須",
               r"(?:軽微|通常)(?:でも|も|では).{0,10}JSON.{0,6}必須")
MATRIX_NAME = r"Matrix|マトリ[クッ]+ス"
ERROR = r"Reject|明示.{0,8}エラー|拒否|エラー.{0,5}停止"
SILENT = r"silent\s*(?:pass|corruption)|黙って|無言|静かに|サイレント"
DEFECT = r"欠陥|不具合|バグ|defect|bug"


def normalize(text):
    text = re.sub(r"<!--.*?-->", "", text, flags=re.S)
    text = unicodedata.normalize("NFKC", text)
    return re.sub(r"\s+", " ", text.replace("`", "").replace("**", ""))


def together(text, terms, span):
    """語順を固定せず、同じ説明の範囲に各要素があるかを調べる。"""
    positions = []
    for term in terms:
        hits = list(re.finditer(term, text, re.I))
        if not hits:
            return False
        positions.append([m.start() for m in hits])
    return any(all(any(start <= p <= start + span for p in group) for group in positions)
               for group in positions for start in group)


class PipelineContract(unittest.TestCase):
    def setUp(self):
        self.problems = []

    def tearDown(self):
        if self.problems:
            self.fail("\n" + "\n".join(self.problems))

    def inspect(self, path, requirements, forbidden=()):
        label = path.relative_to(CONFIG.parent)
        if not path.is_file():
            self.problems.append(f"{label} がありません")
            return
        text = normalize(path.read_text(encoding="utf-8-sig"))
        for meaning, terms in requirements.items():
            if not together(text, terms, 180):
                self.problems.append(f"{label} に必要な記述　{meaning}")
        for pattern in forbidden:
            hit = re.search(pattern, text, re.I)
            if hit:
                self.problems.append(f"{label} の矛盾する記述　{hit.group()}")

    def test_fm_065_quality_priority(self):
        self.inspect(COMMON, {
            "誤結果・未定義状態の黙認防止を最優先": (
                SILENT, r"最優先|最重要|最悪|最も|第一|最上位|絶対|優先して|highest",
                r"corruption|誤[りっ答]|不正.{0,6}結果|計算ミス|破損",
                r"silent\s*pass|未定義|黙認|見逃|素通り|黙って通"),
            "未対応は明示エラー": (r"未対応|非対応|未定義", ERROR),
        }, (r"差し戻し.{0,10}1回以下.{0,10}(?:を|が)(?:成功|合格)条件(?:とする|である)",))

    def test_fm_066_work_levels(self):
        self.inspect(COMMON, {
            "機械的な下限と失敗時の影響を併用": (
                r"機械的|最低.{0,6}段階|下限|変更種別|変更内容", r"影響|リスク|危険"),
            "軽微は挙動・契約・判定を変えず差分報告": (
                "軽微", r"挙動|動作", r"契約|仕様", r"合否|判定|受入",
                r"不変|変えない|変更なし|変更しない|変わらない|変えず", r"差分|報告"),
            "通常は局所的で戻せる変更、方針確認とテスト": (
                "通常", r"局所|限定的|影響が小", r"戻せ|可逆|切り戻|復元|ロールバック",
                r"方針|確認", r"再現|テスト|試験"),
            "新機能や公開契約の変更は重要": (
                "重要", r"新機能|機能追加", "API", "CLI", r"スキーマ|schema", r"層間|レイヤー間|境界契約"),
            "黙って誤結果を返す危険も重要": ("重要", SILENT, r"計算|誤|corruption|不正"),
        })

    def test_fm_067_level_boundaries(self):
        self.inspect(COMMON, {
            "仕様文書・ルール・テストを軽微から除外": (
                "軽微", r"仕様書|仕様文書|仕様ドキュメント|API_REFERENCE", r"ルール|規約|AGENTS.md",
                r"テスト|試験", r"対象外|除外|不可|含めない|通常以上|以上と|扱わない|にしない|該当しない"),
            "複数条件なら高い段階を採用": (
                r"複数|重複|またが|跨|競合|重なる", r"高い|上位|厳し|重い|上の|最大"),
            "途中で再判定": (r"途中|作業中|発覚|判明|進行中", r"再判定|再評価|見直|引き上げ|昇格"),
            "完了時に実差分で再判定": (r"完了|終了|最終", r"差分|diff", r"再判定|再評価|見直|再確認"),
        }, (r"設計を変えないコンパイルエラー.{0,14}事後報告でよい",))

    def test_fm_068_separate_roles(self):
        self.inspect(COMMON, {
            "重要では代理、実装、検証を別担当にする": (
                "重要", LEADER, r"実装|Implementer|作る人", r"検証|QA|Spec Controller|確かめる人",
                r"分離|別担当|別々|異なる|別の担当|兼任.{0,5}(?:禁止|不可|しない)"),
            "本人による合格判定を禁止": (
                r"本人|自分|自己|自ら|実装者|作った人", r"合格|承認|判定", FORBID + r"|出さない|下さない"),
        })
        self.inspect(LEAD, {
            "重要では代理が実装を兼ねない": (
                "重要", r"実装|Implementer", r"兼ねない|実装しない|直接.{0,10}禁止|兼任.{0,6}(?:禁止|不可|しない)|実装.{0,6}してはならない"),
            "差し戻し後も代理が直接修正しない": (
                r"差し戻|差戻|再作業", r"直接|自分|自ら|代理|Tech Lead", r"直[さすし]|修正|修復", FORBID + "|直さない"),
        }, (r"重要.{0,8}実装.{0,8}兼任(?:を許可|してよい|可能)",))

    def test_fm_069_neutral_review(self):
        self.inspect(RUNBOOK, {
            "予断や実装者の主張を渡さない": (
                r"レビュー|検証者|QA", r"予断|先入観|誘導|言い分|主張|見解|バイアス",
                FORBID + r"|渡さない|含めない|載せない|書かない|除[く外]|抜き|伏せ|なし"),
            "定型依頼には要件、Matrix、差分の場所だけを示す": (
                r"定型|ひな形|テンプレート|依頼例|依頼文|フォーマット",
                r"要件|要求", MATRIX_NAME, r"差分|diff", r"場所|パス|参照|path|所在", ONLY),
        })

    def test_fm_070_pm_decisions(self):
        pm = r"PM|人間"
        self.inspect(COMMON, {
            "PM 専決の範囲を明示": (pm, r"専決|専権|のみ|だけ|最終決定|決裁|承認者|専属"),
            "PM に要件変更を付議": (pm, r"要件.{0,8}(変更|改定|追加)"),
            "PM が製品仕様の採否を決定": (pm, r"製品仕様|プロダクト仕様", r"採否|採用|選択|決定"),
            "PM が重大な既知制限を受容": (pm, r"重大|大きな", r"既知.{0,4}(制限|制約)", r"受け?入|受容|許容|承認"),
            "PM が共通ルールを改定": (pm, r"共通.{0,10}(規約|ルール)", r"改[定訂]|変更|更新"),
            "PM が委任内で解けない重大対立を裁定": (
                pm, r"重大.{0,8}(対立|衝突|不一致)", r"解けない|解消できない|解決できない|委任外|範囲外|委任範囲|未解決"),
            "PM が最終受入れ": (pm, r"最終.{0,4}(受け?入|検収|受諾)"),
            "承認済み要件内の設計・テスト審査と差し戻しを代理に委任": (
                LEADER, r"要件内|要件の範囲|承認済み要件", "設計", "テスト", r"審査|承認|レビュー", r"差し?戻"),
        })

    def test_fm_071_completion_report(self):
        report = r"完了報告|完了時|PM.{0,8}報告|報告.{0,8}PM"
        self.inspect(LEAD, {
            "未検証項目を報告": (report, r"未検証|未実行|未確認|検証していない"),
            "代理が退けた指摘を報告": (report, r"退け|却下|棄却|見送|不採用", r"指摘|意見|懸念"),
            "検証者の判定原文の場所を報告": (report, r"QA|検証者|Spec Controller", r"原文|原本|生ログ|一次資料", r"パス|場所|path|リンク"),
            "技術的対立は再現で解決し価値判断は推奨案付きで PM へ": (
                "再現", r"方針|価値判断|トレードオフ", r"推奨|推薦|提案", "PM"),
        })

    def test_fm_072_uncovered_input(self):
        for path in (COMMON, DEV):
            self.inspect(path, {
                "仕様やテストの空白は既定で拒否し open_questions に残す": (
                    r"空白|未定義|曖昧|未記載|書かれていない|抜け|記載.{0,4}ない",
                    r"既定|デフォルト|原則|まず|常に|一律", ERROR, "open_questions"),
                "未決事項を閉じるまで完了にしない": (
                    r"未決|open_questions|解決|回答|解消", r"完了.{0,12}(?:しない|禁止|不可|できない|させない|ならない)|blocked|保留|完了条件"),
            })

    def test_fm_073_counterexamples(self):
        self.inspect(LEAD, {
            "代理が Matrix 承認前に独立して反例を補う": (
                MATRIX_NAME, r"承認.{0,4}前|承認に先立|審査時", r"独自|独立|自ら|別途|自分",
                r"反例|対抗例|境界例", r"追加|補[う足い]|加え|追記|足す|出す"),
        })
        self.inspect(QA, {
            "最終検証で契約ごとに実装者へ未提示の入力を最低1件": (
                r"最終|独立レビュー|実装後", r"各契約|契約ごと|契約毎|契約につき|契約あたり",
                r"未提示|見せていない|知らせていない|未知|非公開|未共有|未開示|提示していない|初見",
                r"入力|反例|ケース", r"(?:最低|少なくとも)\s*[1一]|[1一]\s*(?:件|つ|例|パターン|個)\s*以上"),
        })

    def test_fm_074_defect_regressions(self):
        for path in (QA, MATRIX):
            self.inspect(path, {
                "重大欠陥を閉じる条件は Matrix と回帰テストの追加": (
                    DEFECT, MATRIX_NAME, r"回帰(?:テスト|試験)|regression test",
                    r"必[ず須要]|義務|条件|まで.{0,10}ない|してから|must|require|before closing"),
            })

    def test_fm_075_tracked_matrix(self):
        for path in (LEAD, MATRIX):
            self.inspect(path, {
                "承認版 Matrix 本体を Git 管理下の文書として保存": (
                    MATRIX_NAME, r"承認|approv", r"git\s*(?:で|の)?\s*(管理|追跡|に登録)|バージョン管理|コミット|track(?:ed)?|version control",
                    r"docs/(?!STATUS)|specifications/|仕様文書|仕様ディレクトリ"),
            })

    def test_fm_076_handoff_scope(self):
        for path in (COMMON, RUNBOOK):
            self.inspect(path, {
                "引き継ぎ JSON の必須化は重要に限定": (HANDOFF, "JSON", "重要", IMPORTANT_ONLY),
                "タスク ID による報告ファイル名": (r"\.local/handoff/<TASK_ID>-result\.json",),
            }, OLD_HANDOFF)

    def test_fm_077_claude_extraction(self):
        self.inspect(RUNBOOK, {
            "Claude の外側の JSON から structured_output を抽出する手順": (
                r"claude", r"structured_output", r"抽出|取り出[すし]|抜き出|jq\s+|json\.load|ConvertFrom-Json"),
            "抽出した Handoff をタスク別ファイルに保存": (
                r"structured_output", r"(?:<TASK_ID>|IMPL-\d+|\$[{]?TASK_ID[}]?)-result\.json", r"保存|出力|書き込|>|dump"),
        }, (r"(?<!\w)claude\s+-p\b[^#]{0,500}?--json-schema[^|>]{0,200}>\s*[\"']?\.local/handoff/\S+-result\.json[\"']?(?!\S)",))

    def test_fm_078_staged_diff(self):
        for path in (LEAD, RUNBOOK):
            self.inspect(path, {
                "未ステージのテスト差分": (r"git diff (?:-- )?tests/?(?![a-z0-9_./-])",),
                "ステージ済みのテスト差分": (r"git diff --(?:cached|staged) (?:-- )?tests/?(?![a-z0-9_./-])",),
            })

    def test_fm_079_install_policy(self):
        for path in (GLOBAL, COMMON):
            self.inspect(path, {
                "既存ツールは確認なしで実行できる": (
                    r"既存|導入済み|インストール済み", r"実行|利用|使用", r"自由|確認不要|承認不要|許可不要|不要|確認なし|そのまま"),
                "brew も新規導入の前に PM に確認": (
                    r"新規|新た|追加", r"インストール|導入|追加", "brew", "PM", r"事前|実行前|導入前|インストール前|する前", r"確認|承認|許可|相談"),
            }, (r"(?:brew|winget.{0,5}scoop)\s*\|\s*許容",
                r"brew.{0,8}(?:確認不要|自由に導入|無条件.{0,3}許可)",
                r"システムのツールが必要な場合は.{0,18}PM\s*に確認"))

    def test_fm_080_documentation_consistency(self):
        for path in (README, COMMON):
            self.inspect(path, {
                "一括同期は my-oss と experiments が既定": (r"--all", "my-oss", "experiments"),
                "external は除外し個別指定で同期": (
                    r"--all", "external", r"除外|対象外|含めない|対象にしない|同期しない|除く|(?:experiments|my-oss|個別指定|明示指定).{0,10}(?:のみ|だけ|に限)",
                    r"個別|明示|直接指定|パス指定"),
            }, (r"--all.{0,28}my-oss.{0,6}external.{0,6}experiments.{0,14}全プロジェクト",))
        for path in (README, GUIDE):
            self.inspect(path, {
                "軽微・通常・重要の使い分け": ("軽微", "通常", "重要"),
                "重要に限って引き継ぎ JSON を必須にする": ("重要", IMPORTANT_ONLY, HANDOFF, "JSON"),
            }, OLD_HANDOFF)


if __name__ == "__main__":
    unittest.main()
