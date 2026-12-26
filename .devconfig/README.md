# .devconfig: rules, templates and the management CLI (v2.1)

[English](#english) | [日本語](#日本語)

## English

`.devconfig/` supplies the shared rules, project templates and management CLI for every project in the workspace.
It lives in the same Git repository as `shared/`, so one clone gives you everything.

`<WORKSPACE_ROOT>` is the parent directory of `.devconfig/`, which is the root of this repository. Nothing depends on a fixed location, so you can move it to another directory or machine.

### Requirements

- Python 3.9 or later, with no external packages
- Git
- macOS, Linux or Windows

### Commands

Run these from `<WORKSPACE_ROOT>`. On Windows, use `py -3` instead of `python3`.

```bash
python3 .devconfig/devctl.py bootstrap                     # prepare the workspace, safe to repeat
python3 .devconfig/devctl.py new-project my-oss/demo-app   # create a project
python3 .devconfig/devctl.py doctor my-oss/demo-app        # check a project
```

| Command | Purpose |
|---|---|
| `bootstrap` | Place the shared rules, skills and standard directories at the root |
| `new-project <category>/<name>` | Create a project, including its own Git repository and first commit |
| `sync-skills <project_path>` | Place the shared skills in one project |
| `sync-skills --all` | Do the same for every project directly under `my-oss` and `experiments`. Projects in `external` are skipped, so name them individually |
| `doctor [<project_path>] [--json]` | Check one project, or the whole workspace if no path is given |

All commands accept `--root <path>`. Exit codes are `0` for success, `1` for an error, and `1` or `2` for invalid arguments.
CLI messages are in Japanese. For automation, use the exit code and the `ok` and `status` fields of `doctor --json`.

### How skills are placed

| `--skill-mode` | Behavior |
|---|---|
| `auto` (default) | Create relative symlinks, or fall back to copies where symlinks are unavailable |
| `symlink` | Use symlinks only, and fail if they cannot be created |
| `copy` | Always copy, and record the result in `.local/synced-skills.json` |

After changing `shared/skills/`, run `sync-skills` again wherever copies are used.
Give project-specific skills names that differ from the shared ones, because a shared skill replaces one with the same name.

### Tests

```bash
python3 -B -m unittest discover -s .devconfig/tests -v
```

The tests are approved contracts. Do not edit them to match an implementation.

The Japanese section below covers the development lifecycle and the exact `doctor` rules in more detail.

---

## 日本語

`.devconfig/` は、ワークスペース内の全プロジェクトに、共通のルール、テンプレート、管理 CLI を供給する。
`shared/` と同じ Git リポジトリに含まれるので、1回の clone ですべて揃う。

`<WORKSPACE_ROOT>` は `.devconfig/` の親ディレクトリ、つまりこのリポジトリのルートを指す。場所は固定されておらず、別のディレクトリやマシンに移してもそのまま動く。

### 必要環境

- Python 3.9 以上（外部パッケージは不要）
- Git
- macOS、Linux、Windows のいずれか

### クイックスタート

`<WORKSPACE_ROOT>` で実行する。Windows では `python3` を `py -3` に読み替える。

```bash
# 1. ワークスペースを整備する（再実行しても安全）
python3 .devconfig/devctl.py bootstrap

# 2. プロジェクトを作成する
python3 .devconfig/devctl.py new-project my-oss/demo-app

# 3. 状態を検査する
python3 .devconfig/devctl.py doctor my-oss/demo-app
```

### 3エージェントの棲み分け

| ロール | 既定の担当 | 責務 | 固有の規約 |
|---|---|---|---|
| Tech Lead | Antigravity | 承認審査、タスク分配、成果物の検査 | `GEMINI.md` |
| Implementer | Claude Code | 設計提案と実装 | `CLAUDE.md` |
| QA / Spec Controller | Codex | Failure Matrix、テスト、独立レビュー | `qa-spec-controller` スキル |

表の担当は自由に入れ替えられる。呼び出し時に指定したロールを優先し、指定がなければプロジェクトの既定の担当に従う。既定の担当を変えるには、プロジェクトに生成された `AGENTS.md` のロール表を編集する。共有スキルは `.agents/skills/` と `.claude/skills/` の両方に同期される。

重要な作業では、設計審査・実装・検証をそれぞれ別のエージェントが担う。どの段階でも、作った本人が自分の成果物に合格判定を出してはならない。

全員に共通する規約は `AGENTS.md` に置く。`CLAUDE.md` は `@AGENTS.md` でこれを読み込む。
承認済み要件の範囲内の設計とテストは Tech Lead が審査する。要件の変更、共通ルールの改定、最終受入れなどは PM（人間）が決める。

### 作業の3段階

| 段階 | 対象 | 進め方 |
|---|---|---|
| 軽微 | 挙動、契約、合否の基準を変えない変更 | 1体で修正し、差分を報告する |
| 通常 | 影響が局所的で、元に戻せる変更 | 方針を確認し、テストする |
| 重要 | 新機能や公開契約の変更、誤った結果を黙って返す恐れがある変更 | 3ロールを分離し、全手順を行う |

引き継ぎ JSON が必須なのは、重要の作業だけである。詳しい判定条件は、生成される `AGENTS.md` に書かれている。

### ライフサイクル

「生成 → 開発 → 抽出 → 進化」を繰り返し、プロジェクトで得た知見を次のプロジェクトに生かす。

#### Step 1: 生成

作るものが決まっていれば、`new-project` を実行する。オプションを省略した項目は対話で入力する。

```bash
python3 .devconfig/devctl.py new-project my-oss/demo-app \
  --non-interactive \
  --description "タスク管理アプリ" \
  --tech-stack "TypeScript, React" \
  --naming ts
```

ラッパーの `new-project.sh`（macOS / Linux / Git Bash）と `new-project.ps1`（Windows PowerShell）も、同じ引数で使える。

まだ構想の段階なら、AI エージェントに相談してから作成を任せてもよい。

> 「React でタスク管理アプリを作りたい。技術選定から相談に乗ってほしい。方針が決まったら `devctl.py new-project` でプロジェクトを作って」

#### Step 2: 開発

重要の作業では、Tech Lead が `orchestrate-agents` スキルに従い、各エージェントを2段階で呼び出す。

1. **提案**: 読み取り専用で、設計または Failure Matrix を提案させる
2. **承認**: Tech Lead が審査し、承認内容をファイルに書く
3. **実行**: 書き込みを許可して作業させ、`handoff.schema.json` の形式で報告させる
4. **検査**: Tech Lead が `git status` と、ステージ前後の `git diff` を調べ、テストを再実行する

承認した Failure Matrix は、各プロジェクトの `docs/specifications/` に置いて Git で管理する。
進捗は、各プロジェクトの `docs/STATUS.md` で管理する。

#### Step 3: 抽出

プロジェクトの完了時や区切りで、エージェントに `/extract-knowledge` スキルの実行を依頼する。
汎用的な知見が `<WORKSPACE_ROOT>/shared/knowledge/drafts/` にドラフトとして保存される。

作業中の個別の発見には `record-learning`、フェーズの振り返りには `phase-retrospective` を使う。

#### Step 4: 進化

ドラフトは提案であり、そのままでは共通ルールにならない。

1. PM がドラフトを読み、提案ごとに採否を決める
2. 採用した提案を、`AGENTS.md.template`、`CLAUDE.md.template`、`GEMINI.md.template`、または `shared/skills/` に反映する
3. テストと `doctor` を実行する
4. 変更をコミットする

テンプレートの変更は、次に作るプロジェクトから反映される。既存のプロジェクトには自動で反映されない。

### コマンド一覧

すべてのコマンドで `--root <path>` を指定し、対象のワークスペースを変更できる。

| コマンド | 用途 |
|---|---|
| `new-project <category>/<name>` | プロジェクトを生成し、初回コミットまで行う |
| `sync-skills <project_path>` | 共有スキルを1つのプロジェクトに配置する |
| `sync-skills --all` | `my-oss` と `experiments` 直下のプロジェクトに配置する。`external` は対象外なので、個別に指定する |
| `bootstrap` | ルートの共通ルール、スキル、標準ディレクトリを整備する |
| `doctor [<project_path>] [--json]` | プロジェクト、または省略時はワークスペース全体を検査する |

終了コードは、成功が `0`、エラーが `1`、引数の誤りが `1` または `2` である。

#### スキルの配置方式

`--skill-mode` で選ぶ。

| 値 | 動作 |
|---|---|
| `auto`（既定） | 相対パスの symlink を作る。作れない環境ではコピーに切り替える |
| `symlink` | symlink だけを使い、作れなければエラーにする |
| `copy` | 常にコピーし、`.local/synced-skills.json` に記録する |

- コピーした環境では、`shared/skills/` を更新するたびに `sync-skills` を再実行する。
- 共有スキルと同名のものは置き換えられる。プロジェクト固有のスキルには、共有スキルと異なる名前を付ける。
- 同名でも、同期の記録がなく内容が異なる実体は、`.local/backups/` に退避してから置き換える。
- 配置したスキルは Git 管理外なので、プロジェクトを clone した後に `sync-skills` を実行する。
- 旧構成の一括リンクは、現在の `shared/skills/` を直接指すものだけを自動で移行する。別の場所を指すリンク、他のリンクを経由するリンク、切れたリンクがあれば、何も変更せずエラーにする。

#### doctor の判定

エラーが1件でもあれば終了コードは `1` になる。警告だけなら `0` である。

| 検査 | エラー | 警告 |
|---|---|---|
| 共有スキル | 共有元が0件。配布先、スキル、`SKILL.md` の欠落。独自のリンク | 共有元と異なるコピー、旧構成の一括リンク |
| 設定（プロジェクト指定時のみ） | - | `.claude/settings.json`、`.codex/config.toml` の欠落 |
| Git（プロジェクト指定時のみ） | スキルの配布先と `.local/` が追跡されている、または ignore から漏れている | - |
| リンク | 切れたリンク、走査できないディレクトリ | 絶対パスのリンク |
| ルール | 必須ファイルや `@AGENTS.md` の参照の欠落 | - |
| 共通資材（ワークスペースのみ） | 固定ホームパス、引き継ぎ用スキーマの不備 | - |

コピーとの差には、余分なファイルも含む。`doctor` は検査だけを行い、修復しない。

固定ホームパスの検査では、空白を含むユーザー名、`file:` 形式の URL、WSL のマウント先、日本語の文字に直結したパスを検出できない。

### 構成

```text
.devconfig/
├── devctl.py            # 管理 CLI の本体
├── new-project.sh       # POSIX 用ラッパー
├── new-project.ps1      # Windows PowerShell 用ラッパー
├── global-rules.md      # ワークスペース共通ルール
├── docs/specifications/ # 承認済みの Failure Matrix
├── schemas/             # 引き継ぎ報告の JSON Schema
├── templates/           # 新規プロジェクトのテンプレート
└── tests/               # devctl と規約文書の契約テスト
```

### テスト

```bash
python3 -B -m unittest discover -s .devconfig/tests -v
```

契約テストは一時ディレクトリで動き、リポジトリ自体を変更しない。
`tests/` は承認済みの契約である。実装に合わせて書き換えず、矛盾があれば Tech Lead に差し戻す。
