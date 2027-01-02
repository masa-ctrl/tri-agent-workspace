# Changelog

[English](#english) | [日本語](#日本語)

## English

### v2.8.0 (2027-01-02)

This release streamlines human-in-the-loop governance, tightens verification practices from real three-seat runs, and prevents rule bloat as teams promote lessons.

- **Five-item PM authority & pre-start charter**: Consolidated PM-reserved decisions from six items to five (folding external-impact product policies into requirements and undetectable-error premises into known limitations). The Tech Lead now decides specification details directly when none of three objective criteria apply (Silent Corruption, irreversibility, or changing agreed requirements). Critical work uses a one-page pre-start charter (omitted for Standard and Light) paired with a fourth completion report item listing delegated decisions and how mistakes would surface
- **Two-step work-level criteria**: Defined explicit Step 1 Critical triggers (including few-line changes that could silently alter values) and five required Step 2 Standard conditions, aligned across `AGENTS.md.template`, `v2.1-failure-matrix.md` and `test_pipeline_contract_v21.py`
- **Stronger verification & orchestration skills**:
  - `orchestrate-agents`: Unified standard CLI examples around `devctl.py run`, deduplicated canonical rule copies, added pre-request command/tool checks, Stage 1 mandatory three sections (literal deviations, what to retire, inputs where both toolchains succeed with different values), `--resume` cumulative budget guidance, and read-only consultation before returning
  - `failure-matrix` & `qa-spec-controller`: Added one-line primary verification layer tables (no Cartesian expansion), three-point negative controls for core contracts, mandatory-rule vs example self-checks, structured downstream-impact defect reporting, and a one-line handoff table for read-only unexecuted counterexamples
- **Revision-first knowledge promotion (anti-bloat)**: Updated `phase-retrospective`, `extract-knowledge` and `record-learning` to check existing rules before promoting, prefer in-place editing/merging/pruning over appending, keep one canonical home per rule, and triage pending `drafts/` during retrospectives. Categorized `shared/knowledge/INDEX.md` and added a bilingual article on safety nets, the three pre-approximation questions, long-running CLI practices and `DYLD_INSERT_LIBRARIES` dynamic verification
- **Included from `main` since v2.7.0**: Symlink-race hardening in `lib/live.py`, natural-language project creation guidance in `README.md`, optional `ui-design-spec` and `ui-quality-qa` shared skills, and the bilingual UI/UX & Visual QA learning article

Existing projects are not modified automatically. If your shared skills are placed as copies, run `bootstrap` and `sync-skills` again.

### v2.7.0 (2026-12-30)

This release completes the timeline: `watch` can now show what all three seats say to each other, including decisions made outside a CLI run.

- Added `devctl.py post`. It appends one decision, finding or plan to the event log, with `--text` or `--text-file`. `--to-role` and `--to-provider` name the recipient
- Added `run --from-role` and `--from-provider`. Used together with `--prompt-file`, they record who sent the prompt
- `watch` shows the sender and recipient as `[tech-lead / antigravity -> implementer / claude-code]`, and posts as `Message:`, in every view
- Posts are recorded in full, so do not put secrets in them. The input checks and the owner-only log (`chmod 600`) are the same as for `--prompt-file`
- The speaker of a post is self-reported. A post never replaces approval, which stays in `.local/tasks/<TASK_ID>-approved.md`
- Fixed values such as `--role=--`, which older Python versions accepted without checking the choices. `run`, `post` and `watch --view` now reject them
- `live-stream.schema.json` stays at `version: 1` and gains the `message` type and the sender and recipient fields. Existing logs remain readable
- Updated the guides and the `orchestrate-agents` skill with `post` and the sender options
- Added the `v2.7-FM-1` Failure Matrix (`FM-234`–`FM-284`) and 50 contract tests (279 total tests across the suite)

A `watch` that is already running skips posts, so restart it after updating. If your shared skills are placed as copies, run `bootstrap` and `sync-skills` again.

### v2.6.0 (2026-12-30)

This release makes `watch` read like a conversation, and lets you record the prompt next to the replies.

- Added `watch --view {compact,chat,raw}`. `compact` shows the conversation, one line per tool call, failures and diagnostics. `chat` shows only the conversation and errors. `raw` shows every event
- **`watch` now uses `compact` by default.** To see every event as in v2.5, use `--view raw`. The log itself still keeps every event
- `compact` and `chat` show a handoff report as a readable summary. This does not mean that the report was saved or approved
- Added `run --prompt-file <path>`. It sends a UTF-8 file of up to 1 MiB to the command's stdin and records the full text as a `prompt` event. Do not put secrets in this file. Without the option, stdin is inherited and not recorded, as before
- `--prompt-file` rejects links, files outside the workspace and files that overlap the log or an output. It also requires that only the owner can access an existing log (`chmod 600`)
- A failed run now ends with `End: (failed)`. `watch` skips log lines that are not valid UTF-8, with a warning
- `live-stream.schema.json` stays at `version: 1` and gains the `prompt` type. Existing logs remain readable
- Updated the guides and the `orchestrate-agents` skill with `--view` and `--prompt-file`
- Added the `v2.6-FM-2` Failure Matrix (`FM-182`–`FM-233`) and 51 contract tests (229 total tests across the suite)

If your shared skills are placed as copies, run `bootstrap` and `sync-skills` again.

### v2.5.0 (2026-12-29)

This release makes the framework English-native.

- The CLI messages and help, rules, project templates, shared skills, schema descriptions and code comments are now in English. The guides stay bilingual, with English first
- Agents respond in English by default. To use another language, edit the "Language policy" section of the project's `AGENTS.md`. The CLI has no language setting
- `watch` labels are now `Start:`, `Tool:`, `Result:`, `Status:`, `Error:` and `End:`. Qualifiers follow the label, as in `Result: (failed) Bash`
- Commands, options, exit codes, JSON keys and the log format have not changed. If you match the text of CLI messages, switch to exit codes or `doctor --json`
- `.devconfig/README.md` now covers the work levels, the lifecycle and the `doctor` rules in English too
- Added the `v2.5-FM-1` Failure Matrix (`FM-165`–`FM-181`) and 15 contract tests (178 total tests across the suite)

Existing projects are not changed. If your shared rules or skills are placed as copies, run `bootstrap` and `sync-skills` again.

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

### v2.8.0（2027-01-02）

このリリースでは、3席分離の実戦運用で得た知見をもとに、PM 承認フローの軽量化、検証・オーケストレーション手順の強化、およびスキル・ナレッジ肥大化を防ぐ「照合・改定優先」の昇格ルールを導入した。

- **PM 専決 5 項目化と着手前まとめ合意**: PM 専決を 6 項目から 5 項目へ整理し（利用者へ重大な影響を与える製品方針・既定値は要件へ、誤り検知不能な前提は既知制限へ吸収）、客観 3 条件（Silent Corruption・不可逆・合意要件変更）に該当しない仕様詳細は Tech Lead が即決できるようにした。重要作業のみ着手前に 1 枚の「まとめ合意」を結び（通常・軽微は省略）、完了報告 4 点目（Tech Lead 裁定した主要仕様と誤っていた場合の現れ方）で事後透明性を担保する
- **「重要 / 通常」2 ステップ判定基準**: Step 1（重要条件：数行でも黙って値が変わる変更を含む）と Step 2（通常 5 条件の全充足）を明文化し、`AGENTS.md.template`・`v2.1-failure-matrix.md`・`test_pipeline_contract_v21.py` を完全整合した
- **検証・オーケストレーションスキルの強化**:
  - `orchestrate-agents`: 標準コマンド例を `devctl.py run` へ一本化して重複を圧縮し、依頼書作成前チェック（実測コマンド一致・検証道具疎通）、Stage 1 必須 3 欄（正本字義差・やめるもの・両処理系成功で値が変わる入力）、`--resume` 累計予算注意、差し戻し前の読み取り専用相談を追加
  - `failure-matrix` / `qa-spec-controller`: 主検証層 × 最小代表セットの 1 行表（直積展開禁止）、核心契約の負の対照 3 点、必須条件 vs 推奨例の整合自己確認、後段実測影響の分離報告、read-only 未実行反例の 1 行引継ぎ表を追加
- **肥大化を防ぐ照合・改定優先の昇格ルール**: `phase-retrospective`・`extract-knowledge`・`record-learning` を改定し、追記偏重をやめて既存規約との照合・置換・統合優先、1 規則 1 正本、振り返り時の未決 `drafts/` 棚卸しを導入。`shared/knowledge/INDEX.md` を状態分類し、安全網・近似前の 3 つの質問・長時間 CLI 運用・`DYLD_INSERT_LIBRARIES` 動的実証レシピのバイリンガル記事を追加
- **v2.7.0 以降の `main` 反映分を含む**: `lib/live.py` の symlink race 対策強化、`README.md` の自然言語プロジェクト作成ガイド、任意の `ui-design-spec` / `ui-quality-qa` 共有スキル、および UI/UX・Visual QA 学び記事

既存のプロジェクトは自動で変更されない。共有スキルをコピーで配置している場合は、`bootstrap` と `sync-skills` を再実行する。

### v2.7.0（2026-12-30）

このリリースで、CLI の外で行った判断も含め、3席のやり取りを `watch` で1つの時系列として読めるようにした。

- `devctl.py post` を追加した。判断、所見、方針を `--text` または `--text-file` で渡し、イベントログに1件追記する。宛先は `--to-role` と `--to-provider` で示す
- `run --from-role` と `--from-provider` を追加した。`--prompt-file` と一緒に指定し、依頼の送信元を記録する
- `watch` は、どの表示モードでも送信元と宛先を `[tech-lead / antigravity -> implementer / claude-code]` の形で示し、投稿を `Message:` と表示する
- 投稿は全文を記録するため、機密情報を書かない。入力の検査と、ログを所有者だけに制限する条件（`chmod 600`）は `--prompt-file` と同じである
- 投稿の発言者は自己申告である。投稿は承認の代わりにならず、正式な承認はこれまでどおり `.local/tasks/<TASK_ID>-approved.md` による
- 古い Python で、`--role=--` のような値が選択肢の検査を通っていた問題を直した。`run`、`post`、`watch --view` はこれを拒否する
- `live-stream.schema.json` は `version: 1` のまま、種別 `message` と、送信元と宛先の項目を加えた。既存のログもそのまま読める
- ガイドと `orchestrate-agents` スキルに、`post` と送信元の指定方法を加えた
- `v2.7-FM-1` Failure Matrix（`FM-234`〜`FM-284`）と 50 件の契約テストを追加した（全体で計 279 件）

起動中の `watch` は投稿を読み飛ばすため、更新後に起動し直す。共有スキルをコピーで配置している場合は、`bootstrap` と `sync-skills` を再実行する。

### v2.6.0（2026-12-30）

このリリースで、`watch` の表示を会話として読める形にし、依頼文も返答と並べて記録できるようにした。

- `watch --view {compact,chat,raw}` を追加した。`compact` は会話、ツール実行の1行要約、失敗、診断を表示する。`chat` は会話とエラーだけ、`raw` は全イベントを表示する
- **`watch` の既定の表示を `compact` に変えた。** v2.5 と同じく全イベントを見るには `--view raw` を使う。ログには、これまでどおり全イベントが残る
- `compact` と `chat` は、引き継ぎ報告を読みやすく整形する。整形された表示は、報告の保存や承認が済んだことを意味しない
- `run --prompt-file <path>` を追加した。1 MiB 以下の UTF-8 ファイルを子の標準入力に送り、全文を `prompt` イベントとして記録する。このファイルに機密情報を書かない。省略時は、これまでどおり標準入力を引き継ぎ、記録しない
- `--prompt-file` は、リンク、ワークスペース外のファイル、ログや出力先と重なるファイルを拒否する。既存のログには、所有者だけがアクセスできる権限（`chmod 600`）を求める
- 失敗した run の終了を `End: (failed)` と表示する。`watch` は、UTF-8 として不正なログの行を警告して読み飛ばす
- `live-stream.schema.json` は `version: 1` のまま、種別 `prompt` を加えた。既存のログもそのまま読める
- ガイドと `orchestrate-agents` スキルに、`--view` と `--prompt-file` の使い方を加えた
- `v2.6-FM-2` Failure Matrix（`FM-182`〜`FM-233`）と 51 件の契約テストを追加した（全体で計 229 件）

共有スキルをコピーで配置している場合は、`bootstrap` と `sync-skills` を再実行する。

### v2.5.0（2026-12-29）

このリリースで、フレームワークの標準言語を英語にした。

- CLI のメッセージとヘルプ、ルール、プロジェクトのテンプレート、共有スキル、スキーマの説明、コードコメントを英語にした。ガイドは引き続き英語と日本語を併記し、英語を先に置く
- エージェントの応答は、既定で英語になる。別の言語を使うには、プロジェクトの `AGENTS.md` にある「Language policy」の節を編集する。CLI に言語を切り替える設定はない
- `watch` の見出しを `Start:`、`Tool:`、`Result:`、`Status:`、`Error:`、`End:` に変えた。補足は `Result: (failed) Bash` のように見出しの後に付く
- コマンド、オプション、終了コード、JSON のキー、ログの形式は変わらない。CLI の文言を照合している場合は、終了コードか `doctor --json` に切り替える
- `.devconfig/README.md` の英語版にも、作業の3段階、ライフサイクル、`doctor` の判定を加えた
- `v2.5-FM-1` Failure Matrix（`FM-165`〜`FM-181`）と 15 件の契約テストを追加した（全体で計 178 件）

既存のプロジェクトは変更しない。共通ルールやスキルをコピーで配置している場合は、`bootstrap` と `sync-skills` を再実行する。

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
