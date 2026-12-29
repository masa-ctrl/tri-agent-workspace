# Changelog

[English](#english) | [日本語](#日本語)

## English

### v2.4.0 (2026-12-29)

- Added `devctl.py run` to wrap non-interactive CLI runs (`claude -p --output-format stream-json`, `codex exec --json`, etc.), streaming normalized JSONL events to `.local/live/stream.jsonl` while supporting atomic `--handoff-out` extraction and `--raw-out` capture
- Added `devctl.py watch` to follow `.local/live/stream.jsonl` in real time in a terminal pane, with ANSI control sanitization, wait-before-create, truncation recovery, `--from-start`, `--once`, and `--no-color`
- Added `.devconfig/schemas/live-stream.schema.json` (`version: 1`) for the shared live event stream format
- Updated `orchestrate-agents` skill and `.devconfig/README.md` with live streaming orchestration examples
- Added `v2.4-FM-2` Failure Matrix (`FM-128`–`FM-164`) and 36 contract tests (163 total tests across the suite)

### v2.3.0 (2026-12-28)

This release includes the role changes from v2.2 and the team settings from v2.3.

#### v2.2 Roles separated from tools

- Role rules now live in each project's `.tri-agent/roles/`, one file per seat
- `CLAUDE.md` and `GEMINI.md` are neutral entry points and no longer imply a role
- Critical work separates the three seats by session, so one service can fill several seats. Independent reviews always use a new session

#### v2.3 Team settings

- `.tri-agent/team.json` assigns the three seats, and `.local/team.local.json` holds personal overrides
- `new-project --team` offers seven presets and `custom`, and `--assign ROLE=PROVIDER` changes single seats
- `team show` prints the resolved assignments, with `--json` for automation
- `doctor <project_path>` checks the team settings and role files, and rejects invalid settings
- `team.schema.json` describes the settings format
- The first commit always includes the entry files, `.gitignore`, team settings and role files, even if personal Git excludes match them. `doctor` reports any that are missing from the Git index
- `new-project` rejects a repeated `--team`, and removes an empty category directory it created if project creation fails

Existing projects are not changed. They keep working with their current rules, and `doctor` shows a migration notice as a warning.

### v2.1: initial public release

The first public version. Earlier versions were used privately.

- Management CLI `devctl.py` with `bootstrap`, `new-project`, `sync-skills` and `doctor`, using only the Python standard library
- Rules for three separate seats: Tech Lead, Implementer and QA / Spec Controller
- Three work levels, so that only critical changes need the full process
- Six shared skills and eleven project templates
- JSON Schema for handoff reports
- Contract tests for the CLI, the rules and the public package, with CI for Ubuntu, macOS and Windows
- Lessons learned from developing `cuda2metal`

---

## 日本語

### v2.4.0（2026-12-29）

- 非対話 CLI（`claude -p --output-format stream-json` や `codex exec --json` 等）をラップ実行し、正規化した JSONL イベントを `.local/live/stream.jsonl` へリアルタイム追記しつつ `--handoff-out` のアトミック抽出と `--raw-out` 保存を行える `devctl.py run` を追加
- `.local/live/stream.jsonl` を統合ターミナル等でリアルタイム追尾表示する `devctl.py watch` を追加（端末制御文字の無害化、ログ未作成時の待機、切り詰め再追尾、`--from-start` / `--once` / `--no-color` に対応）
- 共通ライブイベントログのスキーマ `.devconfig/schemas/live-stream.schema.json`（`version: 1`）を追加
- `orchestrate-agents` スキルと `.devconfig/README.md` にライブ配信付き 2 段階オーケストレーション手順を追記
- `v2.4-FM-2` Failure Matrix（`FM-128`〜`FM-164`）と 36 件の契約テストを追加（全体で計 163 件）

### v2.3.0（2026-12-28）

今回のリリースには、v2.2 のロール分離と v2.3 のチーム設定を含む。

#### v2.2 ロールとツールの分離

- ロール固有の規約を、各プロジェクトの `.tri-agent/roles/` に1席1ファイルで置く
- `CLAUDE.md` と `GEMINI.md` は中立な入口とし、担当するロールを決めない
- 重要の作業では、3席をセッション単位で分離する。1つのサービスが複数の席を担当できる。独立レビューは必ず新しいセッションで行う

#### v2.3 チーム設定

- `.tri-agent/team.json` で3席の担当を決め、`.local/team.local.json` で個人用に上書きする
- `new-project --team` で7つのプリセットと `custom` を選べる。`--assign ROLE=PROVIDER` で1席ずつ変更できる
- `team show` で解決済みの担当を表示する。自動化には `--json` を使う
- `doctor <project_path>` がチーム設定とロール規約を検査し、不正な設定をエラーにする
- 設定の形式を `team.schema.json` で定義する
- 入口のファイル、`.gitignore`、チーム設定、ロール規約は、個人の Git 除外設定に一致しても初回コミットに必ず入る。インデックスにないものは `doctor` が報告する
- `new-project` は `--team` の重複を拒否する。プロジェクトの作成に失敗したときは、自分が作った空のカテゴリも取り除く

既存のプロジェクトは変更しない。現在の規約のまま使え、`doctor` は移行の案内を警告として表示する。

### v2.1: 最初の公開版

最初の公開版である。これより前の版は非公開で使用していた。

- 管理 CLI `devctl.py`（`bootstrap`、`new-project`、`sync-skills`、`doctor`）。Python の標準ライブラリだけで動く
- Tech Lead、Implementer、QA / Spec Controller の3席を分離するルール
- 重要な変更だけに全手順を求める、作業の3段階
- 6つの共有スキルと、11種類のプロジェクトテンプレート
- 引き継ぎ報告の JSON Schema
- CLI、規約文書、公開パッケージの契約テストと、Ubuntu、macOS、Windows の CI
- `cuda2metal` の開発で得た知見
