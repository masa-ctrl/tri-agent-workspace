---
name: orchestrate-agents
description: >
  Tech Lead runbook for calling the agents assigned to the other seats in two stages,
  a read-only proposal followed by an approved execution, and then inspecting the results.
  Includes example commands for Claude Code (claude -p) and Codex (codex exec).
  Triggered when the Tech Lead is asked "Claude Codeに実装させて", "Codexにテストを書かせて",
  "エージェントに依頼して", "orchestrate agents".
---

# Orchestrate Agents Skill（2段階 CLI オーケストレーション）

Tech Lead が、Implementer と QA / Spec Controller を担当するエージェントに依頼し、成果物を検査するための手順である。
呼び出された側のエージェントは、このスキルを使ってさらに別のエージェントを起動しない。

## 担当の確認

最初に、プロジェクトのルートで各席の担当を確認する（Windows では `python3` を `py -3` に読み替える）。

```bash
python3 "<WORKSPACE_ROOT>/.devconfig/devctl.py" team show .
```

- 担当の優先順位は、今回の指定、個人設定（`.local/team.local.json`）、共有設定（`.tri-agent/team.json`）の順である。
- エラーになったら、担当を推測せず、設定を直してから進める。
- 同じサービスが複数の席を担当する場合も、席ごとに別のセッションを使う。1つのセッションに複数のロールを任せない。
- `model` は記録であり、自動では反映されない。使うモデルは利用者が選ぶ。
- `prompt` は、その席の依頼文に加える追加指示である。規約や承認内容は上書きできない。独立レビューの依頼文には加えない。

**旧形式のプロジェクト**: `.tri-agent/` がなく、`AGENTS.md` にも `.tri-agent/team.json` への参照がなければ、旧形式である。担当は `AGENTS.md` のロール表に、ロール固有の規約は `GEMINI.md`（Tech Lead）、`CLAUDE.md`（Implementer）、`qa-spec-controller` スキルに従う。`team show` が表示する担当は参考値なので、ロール表と違えばロール表を優先する。

### コマンド例の読み替え

以下の CLI コマンドは、Claude Code が Implementer、Codex が QA / Spec Controller を担当する場合の例である。
別の割当では、サービス名ではなくロールに合わせて権限を選ぶ。

| 作業 | 必要な権限とセッション |
|---|---|
| 設計、Failure Matrix の提案 | 読み取り専用 |
| 実装 | 承認した範囲への書き込み。`tests/` と `docs/specifications/` は変更禁止 |
| テスト作成 | `tests/` と `docs/specifications/` だけを変更してよい |
| 独立レビュー | 読み取り専用。必ず新しいセッションで行い、過去のセッションを再開しない |

- Claude Code に QA を任せる場合、実装用の `--disallowedTools` をそのまま使わない。テストへの書き込みを許可し、代わりに実装コードの編集を禁止する。
- このスキルに例のないサービスには、利用者が新しいセッションを開き、同じタスクファイルを渡す。確認していないコマンドを推測で実行しない。

## 適用する段階

`AGENTS.md` の「作業の3段階」で、着手前に段階を決める。

- **重要**: このスキルの全手順を行う。引き継ぎ JSON が必須なのは重要だけとし、`.local/handoff/<TASK_ID>-result.json` に保存する。
- **通常**: 方針の確認、実装、テストを行う。報告は簡潔な文章でよい。
- **軽微**: 1体で修正し、差分を報告する。

どの段階でも、未決事項は `open_questions` として報告させ、閉じるまで完了にしない。
重要の作業では、Tech Lead は実装を兼ねず、差し戻し後も自分で修正しない。

## 全体の流れ

1. タスクファイルを書く
2. **Stage 1**: 読み取り専用で提案させる
3. 提案を審査し、承認ファイルを書く
4. 検査の基準点を記録する
5. **Stage 2**: 書き込みを許可して実行させる
6. 成果物を検査し、合格または差し戻しを決める

設計と実行を1回にまとめると、承認待ちの文章を出して終了するか、未承認のまま実装が進む。必ず分ける。

標準的な順序は、QA の Matrix 提案、Tech Lead による反例の追加と承認、QA のテスト作成、Implementer の設計提案、承認、Implementer の実装、Tech Lead の検査、QA の独立レビューである。

## 準備

例は POSIX シェル用で、プロジェクトのルートから実行する。`<WORKSPACE_ROOT>` は、`.devconfig/` を含む上位ディレクトリの実際のパスに置き換える。

```bash
SCHEMA="<WORKSPACE_ROOT>/.devconfig/schemas/handoff.schema.json"
mkdir -p .local/tasks .local/handoff
```

CLI のオプションは更新されることがある。初回と更新後は `claude --help` と `codex exec --help` で確認する。

### タスクファイル

`.local/tasks/<TASK_ID>-<slug>.md` に次を書く。1ファイルには、1つの目的だけを含める。

- Task ID と、割り当てるロール（例: `implementer`、`qa-spec-controller`）
- ロール規約のパス（例: `.tri-agent/roles/implementer.md`。旧形式のプロジェクトでは「担当の確認」を参照）
- 必ず読む仕様書、Failure Matrix、テストのパス
- 変更してよい範囲と、変更してはいけない範囲
- 完了条件と、実行するテストコマンド
- 今回の Stage と、期待する出力

QA を任せる場合は、`qa-spec-controller` スキルを使うことも明記する。設定ファイルを置くだけでは、ロールは切り替わらない。

## Stage 1: 読み取り専用の提案

### 例: Claude Code（設計提案）

```bash
claude -p \
  --permission-mode dontAsk \
  --tools "Read,Glob,Grep,Bash" \
  --allowedTools "Read" "Glob" "Grep" "Bash(git status *)" "Bash(git diff *)" "Bash(git log *)" \
  --strict-mcp-config \
  --output-format json \
  < .local/tasks/IMPL-001-design.md \
  > .local/handoff/IMPL-001-design.json
```

出力 JSON の `result` が提案、`session_id` が Stage 2 で使うセッション ID である。

### 例: Codex（Failure Matrix の提案）

```bash
codex -a never exec \
  -C "$PWD" \
  --sandbox read-only \
  --ephemeral \
  -o .local/handoff/QA-001-matrix.md \
  - < .local/tasks/QA-001-matrix.md
```

`--ephemeral` はセッションを残さない。提案、テスト作成、レビューを独立させ、前の思い込みを引き継がせないために使う。

## 承認

提案を審査し、`.local/tasks/<TASK_ID>-approved.md` に次を書く。

- 承認、または条件付き承認
- 未決事項への回答（1つも残さない）
- Failure Matrix の場合は、Tech Lead が独立に考えて追加した反例と、承認版の保存先（`docs/specifications/`）
- 変更を許可するファイル
- Stage 2 の指示と完了条件

PM の専決事項（要件の変更、製品仕様の採否、重大な既知制限の受容、共通ルールの改定など）が含まれる場合は、PM の承認を得るまで進めない。
提案に問題があれば、指摘を書いて Stage 1 をやり直す。

## 検査の基準点を記録する

`git diff` には、未追跡ファイルの変更が表示されない。承認済みのテストと Failure Matrix は、Stage 2 の前にコミットしておく。
コミットできない場合は、ハッシュを記録する。

```bash
git status --short
git hash-object tests/test_example.py
```

既存の未コミット変更があれば控えておき、エージェントによる変更と区別する。

## Stage 2: 承認後の実行

### 例: Claude Code（実装）

Stage 1 と同じディレクトリから、同じセッションを再開する。

```bash
SESSION_ID="<Stage 1 の session_id>"

claude -p \
  --resume "$SESSION_ID" \
  --permission-mode acceptEdits \
  --permission-prompts none \
  --allowedTools "Bash(python3 -m unittest *)" "Bash(git status *)" "Bash(git diff *)" \
  --disallowedTools "Edit(tests/**)" "Edit(docs/specifications/**)" "Bash(git commit *)" "Bash(git push *)" \
  --strict-mcp-config \
  --max-budget-usd 5 \
  --output-format json \
  --json-schema "$(cat "$SCHEMA")" \
  < .local/tasks/IMPL-001-approved.md \
  > .local/handoff/IMPL-001-raw.json
```

許可するテストコマンドと予算の上限は、プロジェクトに合わせて変える。

`claude` の出力は、実行情報を含む外側の JSON である。引き継ぎ報告は `structured_output` だけなので、抽出して `.local/handoff/<TASK_ID>-result.json` に保存する。

```bash
python3 -c '
import json, sys
with open(sys.argv[1], encoding="utf-8") as f:
    raw = json.load(f)
report = raw.get("structured_output")
if raw.get("is_error") or not isinstance(report, dict):
    sys.exit("structured_output がありません: " + sys.argv[1])
with open(sys.argv[2], "x", encoding="utf-8") as f:
    json.dump(report, f, ensure_ascii=False, indent=2)
' .local/handoff/IMPL-001-raw.json .local/handoff/IMPL-001-result.json
```

抽出に失敗したら、引き継ぎがないものとして扱う。`IMPL-001-raw.json` を最終成果物にしない。
既存の報告は上書きしない。再作業では、枝番の付いた ID を使う。

### 例: Codex（テスト作成）

新しいセッションになるため、承認済みの Matrix のパスをタスクファイルに書いて渡す。

```bash
codex -a never exec \
  -C "$PWD" \
  --sandbox workspace-write \
  --ephemeral \
  --output-schema "$SCHEMA" \
  -o .local/handoff/QA-002-result.json \
  - < .local/tasks/QA-002-approved.md
```

`workspace-write` は `src/` への書き込みも許可する。変更範囲は、次の検査で確かめる。
`-o` には最後の応答だけが保存されるため、Codex では抽出の手順はいらない。

## 進行状況をライブで監視する

長い作業では、上のコマンドを `devctl.py run` で包み、別の端末の `devctl.py watch` で進行状況を監視できる。
2段階の手順、承認、権限の指定は変わらない。`run` は権限を与えず、承認の代わりにもならない。

最初に、別の端末で監視を始める。`run` は子の出力を画面に転送しないため、表示は `watch` に集約される。

```bash
python3 "<WORKSPACE_ROOT>"/.devconfig/devctl.py watch .
```

ログは、プロジェクトの `.local/live/stream.jsonl` に追記される。

### 例: Claude Code を監視付きで実行する

Claude Code には、`--output-format json` の代わりに `--output-format stream-json --verbose --include-partial-messages` を渡す。

**Stage 1**（読み取り専用）では、提案を読むために `--raw-out` を使う。

```bash
python3 "<WORKSPACE_ROOT>"/.devconfig/devctl.py run --project . \
  --role implementer --provider claude-code --task-id IMPL-001 \
  --raw-out .local/handoff/IMPL-001-design.jsonl \
  -- claude -p \
  --output-format stream-json --verbose --include-partial-messages \
  --permission-mode dontAsk \
  --tools "Read,Glob,Grep,Bash" \
  --allowedTools "Read" "Glob" "Grep" "Bash(git status *)" "Bash(git diff *)" "Bash(git log *)" \
  --strict-mcp-config \
  < .local/tasks/IMPL-001-design.md
```

生出力は1行1イベントの JSONL である。最後の `result` イベントから、提案と、Stage 2 で使うセッション ID を表示する。

```bash
python3 -c '
import json, sys
with open(sys.argv[1], encoding="utf-8") as f:
    events = [json.loads(line) for line in f if line.startswith("{")]
last = [e for e in events if e.get("type") == "result"][-1]
if last.get("is_error") is not False:
    sys.exit("Stage 1 が失敗しています: " + sys.argv[1])
print(last["result"])
print("session_id:", last["session_id"])
' .local/handoff/IMPL-001-design.jsonl
```

**Stage 2**（承認後の実行）では、`--handoff-out` を加える。`structured_output` の抽出と保存を `run` が行うため、手動の抽出はいらない。

```bash
python3 "<WORKSPACE_ROOT>"/.devconfig/devctl.py run --project . \
  --role implementer --provider claude-code --task-id IMPL-001 \
  --handoff-out .local/handoff/IMPL-001-result.json \
  -- claude -p \
  --output-format stream-json --verbose --include-partial-messages \
  --resume "$SESSION_ID" \
  --permission-mode acceptEdits \
  --permission-prompts none \
  --allowedTools "Bash(python3 -m unittest *)" "Bash(git status *)" "Bash(git diff *)" \
  --disallowedTools "Edit(tests/**)" "Edit(docs/specifications/**)" "Bash(git commit *)" "Bash(git push *)" \
  --strict-mcp-config \
  --max-budget-usd 5 \
  --json-schema "$(cat "$SCHEMA")" \
  < .local/tasks/IMPL-001-approved.md
```

### 例: Codex を監視付きで実行する

`codex exec` に `--json` を加え、`-o` の代わりに `--handoff-out` を使う。

```bash
python3 "<WORKSPACE_ROOT>"/.devconfig/devctl.py run --project . \
  --role qa-spec-controller --provider codex --task-id QA-002 \
  --handoff-out .local/handoff/QA-002-result.json \
  -- codex -a never exec --json \
  -C "$PWD" \
  --sandbox workspace-write \
  --ephemeral \
  --output-schema "$SCHEMA" \
  - < .local/tasks/QA-002-approved.md
```

Failure Matrix の提案と独立レビューでは、`--sandbox read-only` に変える。提案は文章なので、`--handoff-out` ではなく `--raw-out` を使う。

### 出力の使い分け

| 出力 | 内容 | 用途 |
|---|---|---|
| `.local/live/stream.jsonl` | 全サービス共通の形式に直したイベント | `watch` での監視 |
| `--raw-out` | 子の標準出力をそのまま保存した生出力 | Stage 1 の提案、失敗の調査 |
| `--handoff-out` | 抽出した最終報告の JSON object だけ | 引き継ぎ報告 |

- `--raw-out` と `--handoff-out` は新規ファイル限定で、既存の報告を上書きしない。再作業では枝番の付いた ID を使う。
- `run` は子の終了コードをそのまま返す。子が `0` で終わっても、最終報告を抽出できなければ `1` を返し、報告を保存しない。引き継ぎがないものとして扱う。
- `run` が確かめるのは、報告が JSON object であることまでである。成果物の検査を省略しない。
- ログと `--raw-out` の生出力には、機密情報が含まれることがある。共有せず、Git にも登録しない。
- `antigravity` では `--handoff-out` を使えない。

## 安全のための原則

| 設定 | 理由 |
|---|---|
| `--strict-mcp-config` | 利用者の環境にある無関係な MCP サーバー（メールなど）を読み込ませない |
| `--disallowedTools` | 承認済みのテストと Matrix の編集、コミット、push を防ぐ |
| `--permission-prompts none` | 許可していない操作を自動で拒否し、応答待ちで止まらないようにする |
| `--max-budget-usd` | 想定外の長時間実行による費用を抑える |

- `--dangerously-skip-permissions` など、権限の確認をすべて省く設定は使わない。
- `Edit(...)` の禁止は、シェルコマンド経由の書き込みまでは防げない。差分の検査を省略しない。
- 認証情報をタスクファイルに書かない。

## 成果物の検査

終了コードと引き継ぎ報告は、自己申告として扱う。必ず次を自分で確かめる。

```bash
git status --short
git diff --stat
git diff -- tests/
git diff --cached -- tests/
git hash-object tests/test_example.py
```

`git diff -- tests/` だけでは、ステージ済みの変更が表示されない。必ず `git diff --cached -- tests/` も実行する。

1. 変更が承認した範囲に収まっている（未追跡ファイルも確認する）
2. Implementer の作業後、`tests/` と承認版の Matrix に差分がなく、記録したハッシュも一致する
3. QA の作業後、`tests/` と、承認版の Matrix を置く `docs/specifications/` 以外に差分がない
4. テストを自分で再実行し、報告の件数と一致する
5. `SKIP`、未実行、`ACCEPTED` が `PASS` に含まれていない
6. `changed_files` が実際の差分と一致する
7. 実際の差分で段階を再判定し、必要な手順が抜けていない
8. `open_questions` がすべて閉じている

## 独立レビューの依頼

検査を通ったら、新しいセッションの QA に独立レビューを依頼する。

依頼文は次の定型とし、要件、Failure Matrix、差分の場所だけを書く。実装者の主張や、代理の予断（「問題ないはず」「ここが怪しい」など）は渡さない。

```text
Task ID: <TASK_ID>
ロール: qa-spec-controller（スキルの「C. 独立レビュー」に従う）
要件: <パス>
Failure Matrix: <パス>
差分: <基準コミットと対象パス>
```

Codex が担当する場合は、Stage 1 の Codex のコマンドに `--output-schema "$SCHEMA"` を加え、`-o` を `.local/handoff/<TASK_ID>-result.json` に変えて実行する。
このファイルを判定の原文とし、要約や書き換えをせずに保存する。読み取り専用で実行できなかった検証は、未検証として扱う。

## 合格と完了報告

独立レビューで重大な欠陥がなければ、`docs/STATUS.md` を更新する。コミットは、検査とレビューが終わってから行う。
重大な欠陥が見つかったら、Failure Matrix と回帰テストに追加し、修正を確認するまで閉じない。

PM への完了報告には、未検証の項目、Tech Lead が退けた重大な指摘と理由、QA の判定原文のパスを必ず書く。

## 差し戻しと中断

- `FM-xxx`、再現手順、期待、実際を書いた差し戻しファイルを作る。Implementer には同じセッションで渡してよい。QA / Spec Controller には新しいセッションで渡す。
- 再作業には `IMPL-001-R2` のような枝番の ID を使い、前の報告を残す。
- 承認済みテストが変更されていたら、内容にかかわらず差し戻す。
- 同じ問題を2回差し戻しても直らなければ、繰り返さずに設計と Failure Matrix を見直す。
- `status` が `blocked` または `needs_approval` なら、`open_questions` に答えてから再開する。
- 意図しない変更を取り消す前に、既存の未コミット変更が含まれていないか確かめる。
