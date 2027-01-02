# shared/knowledge/

[English](#english) | [日本語](#日本語)

## English

Lessons, observations and improvement ideas that apply across projects.

### Adding an entry

- File name: `YYYY-MM-DD-<short-slug>.md`
- Language: English by default. To use another language, see the root [README](../../README.md#output-language).
- Never include credentials, personal data or absolute paths from your own machine.

**When an agent records something** with `record-learning` or `extract-knowledge`:

1. It saves a draft in `drafts/` and asks the PM (a human) to review it. Drafts are not tracked by Git.
2. After approval, rule changes are integrated into `.devconfig/templates/` or `shared/skills/` (never duplicated), and entries that retain evidence or recipes move to `shared/knowledge/` under the appropriate section of [INDEX.md](INDEX.md).

**When a person adds an entry**, they can create the file here directly and add the line to the index.

### Using the entries

Agents may look for related entries before starting work. Entries are background information: a project's `AGENTS.md`, `CLAUDE.md` and `GEMINI.md` always take priority.

---

## 日本語

プロジェクト横断のナレッジ（学び・気づき・改善候補）を蓄積する場所。

### ファイルの作り方と承認フロー

- ファイル名: `YYYY-MM-DD-<短いスラッグ>.md`
- 言語: 既定は英語。別の言語を使う場合は、ルートの [README](../../README.md#出力言語を変える) を参照する
- 個人環境の絶対パス、個人情報、認証情報は書かない
- **エージェントが記録する場合（`record-learning` / `extract-knowledge` スキル）**:
  1. まず `drafts/` にドラフト（提案）として保存し、PM（人間）のレビューを求める。ドラフトは Git で追跡しない
  2. PM 承認後、規則本体はテンプレート・スキルへ統合し、根拠・実例・固有レシピを残す場合は `shared/knowledge/` 直下へ移動して [INDEX.md](INDEX.md) の該当区分へ登録する
- **人間が直接追加する場合**:
  - `shared/knowledge/` 直下にファイルを作成し、`INDEX.md` に1行追記してよい

### 参照ルール

- 各エージェントは作業開始時に関連するナレッジがないか確認してよい
- ここの内容は「参考情報」であり、各プロジェクトのルール（`AGENTS.md` / `CLAUDE.md` / `GEMINI.md`）が常に優先される
