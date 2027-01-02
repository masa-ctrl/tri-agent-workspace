# .devconfig: rules, templates and the management CLI (v2.8)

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
| `team show <project_path> [--assign ROLE=PROVIDER] [--json]` | Show who fills each seat, including personal overrides |
| `doctor [<project_path>] [--json]` | Check one project, or the whole workspace if no path is given |
| `run [options] -- <command> [args...]` | Run an agent CLI and record its progress. See [Live runs](#live-runs) |
| `post [options]` | Add a decision, finding or plan to the same log. See [Posting decisions and findings](#posting-decisions-and-findings) |
| `watch [<project_path>] [options]` | Show the recorded progress in another terminal |

All commands accept `--root <path>`. Exit codes are `0` for success, `1` for an error, and `1` or `2` for invalid arguments. `run` returns the exit code of the command it ran.
CLI messages are in English, and their wording can change. For automation, use the exit code and the `ok` and `status` fields of `doctor --json`.

### Changing the output language

The CLI has no language setting, but you can change the language that agents respond in. To use Japanese, for example, edit the "Language policy" section of the project's `AGENTS.md`. The shared skills follow it too.

To change the default for every new project, edit `templates/AGENTS.md.template` and the lines about language in `shared/skills/*/SKILL.md`. The contract tests require English defaults here (`FM-165` and `FM-166` in `test_pipeline_contract_v25.py`), so update the Failure Matrix and the tests together with the text, as a critical change.

### Team settings

The three seats in every project are `tech-lead`, `implementer` and `qa-spec-controller`. Each seat is filled by `antigravity`, `claude-code` or `codex`, and one service can fill several seats.

#### Create a project with a team

`--team` picks a preset and can be given only once. `--assign` changes one seat and can be repeated for different seats. With `custom`, assign all three.

```bash
# Preset (standard if omitted)
python3 .devconfig/devctl.py new-project my-oss/preset-app --team claude-codex

# Preset with one seat changed
python3 .devconfig/devctl.py new-project my-oss/review-app --team claude-only --assign qa-spec-controller=codex

# Any combination
python3 .devconfig/devctl.py new-project my-oss/custom-app --team custom \
  --assign tech-lead=codex --assign implementer=antigravity --assign qa-spec-controller=claude-code
```

| Preset | `tech-lead` | `implementer` | `qa-spec-controller` |
|---|---|---|---|
| `standard` | `antigravity` | `claude-code` | `codex` |
| `claude-codex` | `codex` | `claude-code` | `codex` |
| `antigravity-claude` | `antigravity` | `claude-code` | `antigravity` |
| `antigravity-codex` | `antigravity` | `codex` | `antigravity` |
| `antigravity-only` | `antigravity` | `antigravity` | `antigravity` |
| `claude-only` | `claude-code` | `claude-code` | `claude-code` |
| `codex-only` | `codex` | `codex` | `codex` |

The first commit always includes `.gitignore`, `AGENTS.md`, `CLAUDE.md`, `GEMINI.md`, `.tri-agent/team.json` and the three role files, even if your personal Git excludes match them. Other generated files follow your personal excludes.

`new-project` prepares the files in a temporary directory inside the category, moves them to the final path, then adds `LICENSE` and makes the first commit there. The copyright holder in `LICENSE` is the `--author` value, or else the Git `user.name` in effect at the final path, or `Project Contributors` if neither is set. If something else appears at that path first, even an empty directory, the command fails and leaves it untouched. Do not move or edit the category or the new project from another process until the command finishes. If the command is killed, a `.devctl-*` directory may remain. Before deleting it, make sure no `new-project` is running, check that its contents and timestamp match the interrupted run, and delete only that directory.

#### Change the team for everyone

Edit `.tri-agent/team.json` in the project. It is tracked by Git and always lists all three seats.

```json
{
  "version": 1,
  "roles": {
    "tech-lead": { "provider": "antigravity" },
    "implementer": { "provider": "claude-code" },
    "qa-spec-controller": { "provider": "codex" }
  }
}
```

#### Change it only for yourself

Create `.local/team.local.json` in the project and write only what differs. Git ignores this file.

```json
{
  "version": 1,
  "roles": {
    "implementer": { "provider": "codex", "prompt": "Explain each change briefly." }
  }
}
```

| Key | Meaning |
|---|---|
| `provider` | The service that fills the seat |
| `model` (optional) | A note of the model to use. It is not verified, and you switch models yourself |
| `prompt` (optional) | Extra instructions for the seat. They cannot override the project rules or the neutrality of independent reviews. Do not put secrets here |

#### Check the team

`team show` never changes files. `--assign` here applies only to that one display.

```bash
python3 .devconfig/devctl.py team show my-oss/preset-app
python3 .devconfig/devctl.py team show my-oss/preset-app --assign implementer=codex
python3 .devconfig/devctl.py team show my-oss/preset-app --json
```

Precedence is `--assign`, then `.local/team.local.json`, then `.tri-agent/team.json`. When a higher level changes the `provider`, the lower-level `model` is dropped because it belongs to the other service. The `prompt` stays until it is overridden. An invalid file is always an error, even if a higher level would hide it.

#### Limits of the settings

The settings do not start agents, choose models or track sessions. Start each seat in its own session and name its role, especially when one service fills several seats. Always use a new session for an independent review.

#### Moving an older project

A project created before v2.2 has no `.tri-agent/`. It keeps working, nothing is migrated automatically, and `doctor` only shows a warning. Until you migrate, the role table in its `AGENTS.md` is authoritative, and the `standard` team that `team show` prints is only a reference.

Follow these steps to migrate by hand.

1. Commit the project, so that you can go back.
2. Create a reference project with the team you want, for example `new-project experiments/team-reference --team claude-codex`.
3. Copy its `.tri-agent/` directory into the older project.
4. Move your own role-specific rules from `GEMINI.md`, `CLAUDE.md` and `AGENTS.md` into the matching files in `.tri-agent/roles/`. Set the naming rules and skill level in `implementer.md`, and the project name in each heading.
5. Replace the contents of `CLAUDE.md` and `GEMINI.md` with the neutral versions from the reference project, and correct the project name.
6. In `AGENTS.md`, replace the introduction and the section about roles with the introduction and the "Roles" section from the reference project. Keep your other rules.
7. Check the older `.gitignore`. It must ignore `.local/`, `.agents/skills`, `.claude/skills` and `.codex/skills`. Remove any rule that ignores `.tri-agent/` or the files in the next step. If there is no `.gitignore`, copy the one from the reference project.
8. From the root of the older project, stage the eight required files by name.

   ```bash
   git add -f -- .gitignore AGENTS.md CLAUDE.md GEMINI.md .tri-agent/team.json \
     .tri-agent/roles/tech-lead.md .tri-agent/roles/implementer.md .tri-agent/roles/qa-spec-controller.md
   ```

   `-f` stages them even if your personal Git excludes match, so you can leave your personal settings as they are. Do not use `git add -f .`, which would also stage `.local/` and the shared skills.
9. Run `team show` and `doctor` from `<WORKSPACE_ROOT>`. `doctor` reports an error for each required file that is missing from the Git index.
10. Review `git diff --cached` and commit. The reference project can then be deleted.

### Live runs

`run` starts an agent CLI and records its progress. `watch` shows that record in another terminal and never changes any file. `run` does not print the agent's output, so keep the two separate.

```bash
# Terminal 1: follow the log
python3 .devconfig/devctl.py watch my-oss/demo-app

# Terminal 2: run Claude Code
python3 .devconfig/devctl.py run --project my-oss/demo-app \
  --role implementer --provider claude-code --task-id IMPL-001 \
  --from-role tech-lead --from-provider antigravity \
  --prompt-file my-oss/demo-app/.local/tasks/IMPL-001-design.md \
  --raw-out my-oss/demo-app/.local/handoff/IMPL-001-raw.jsonl \
  -- claude -p --output-format stream-json --verbose --include-partial-messages
```

For Codex, use `--provider codex` and pass `codex exec --json -` after `--`.

There are two ways to give the agent its prompt.

- **Recorded**: `--prompt-file <path>` sends the file to the command's stdin and records the full text in the log, so `watch` can show the request next to the replies. Never put secrets such as credentials in this file.
- **Not recorded**: Without `--prompt-file`, the command inherits stdin, for example from `< task.md`. `run` does not record what it receives there. Text that the agent itself prints is still logged.

The log is `.local/live/stream.jsonl` in the project, or in `<WORKSPACE_ROOT>` without `--project`. Each line follows `schemas/live-stream.schema.json`. The log is only ever appended to. You can delete it when no `run` is active.

| `run` option | Meaning |
|---|---|
| `--role`, `--provider`, `--task-id` | Required. Who is working on what |
| `--prompt-file <path>` | Send this file to the command and record its full text. It must be UTF-8 text of 1 MiB or less, and not blank |
| `--from-role <role>`, `--from-provider <provider>` | Optional. Record who sent the prompt. Use both together, and only with `--prompt-file` |
| `--handoff-out <path>` | Save only the final report, extracted as one JSON object: `structured_output` for Claude Code, the last `agent_message` for Codex. If it cannot be extracted, nothing is saved and `run` exits with `1`. Not available for `antigravity` |
| `--raw-out <path>` | Save the raw output (stdout) exactly as received |

| `watch` option | Meaning |
|---|---|
| (none) | Show new events only, until you press Ctrl+C |
| `--view <mode>` | Choose `compact` (default), `chat` or `raw`. See the table below |
| `--from-start` | Show the existing events first |
| `--once` | Show the existing events and exit |
| `--poll-interval <sec>`, `--no-color` | Change the polling interval (0.5 seconds by default), or turn colors off |

| `--view` | What it shows |
|---|---|
| `compact` (default) | Prompts, replies, posts, published reasoning, one line per tool call, failed tool results, and diagnostics |
| `chat` | Prompts, replies, posts and errors only |
| `raw` | Every event in the log, including tool inputs and results in full |

- The view changes only the display. The log always keeps every event, so you can replay it in another view with `--once --view raw`. All views show errors and failed exits.
- `compact` and `chat` lay out a handoff report as a readable summary. This does not mean that the report was saved or approved. Check the exit code of `run` and the `--handoff-out` file.
- `--raw-out` and `--handoff-out` never overwrite an existing file. Relative paths start from the current directory. The path must be inside the workspace, its parent directory must exist, and it must not pass through a symlink.
- `--prompt-file` must also be inside the workspace. Symlinks and hard links are rejected, as is a file that is also the log or an output.
- With `--prompt-file`, `run` stops before starting the command if other users can access an existing log. Restrict it with `chmod 600`. Windows ACLs are not checked.
- With `--prompt-file`, use a command that reads its stdin. If the prompt cannot be delivered, no handoff is saved, and `run` exits with `1` or with the command's own failure code.
- The log and the `--raw-out` file can contain secrets, such as prompts, source code and credentials printed by a tool. Keep them on your machine and do not share them. Secrets inside a command are not masked, either in the log or in `watch`. `.local/` is ignored by Git in generated projects. If you track `<WORKSPACE_ROOT>` itself with Git, ignore `.local/` there too.
- `run` does not grant permissions or replace approval. Pass the same permission options to the CLI as you would without it.
- If a signal ends the command, the exit code is 128 plus the signal number. Ctrl+C stops the command and returns `130`.
- On Windows, `cmd.exe` interprets the arguments of `.cmd` and `.bat` files. `run` rejects arguments that would be altered, such as those containing `%` or line breaks. Use the `.exe` version of the CLI, or pass the text through standard input.

#### Posting decisions and findings

`post` records what was said outside a CLI run, such as a decision, a review finding or a plan. `watch` then shows it between the prompts and replies.

```bash
python3 .devconfig/devctl.py post --project my-oss/demo-app \
  --role tech-lead --provider antigravity --task-id IMPL-001 \
  --to-role implementer --to-provider claude-code \
  --text "Design reviewed. See the approval file for the conditions."
```

- Pass the message with either `--text` or `--text-file`. Use `--text-file` for long messages and for messages that start with `-`. Text given to `--text` can remain in the shell history and the process list.
- `--role` and `--provider` name the speaker. `--to-role` and `--to-provider` name the recipient and go together. Leave both out for a message to the PM or to everyone.
- `post` records the full text in the log. Never put secrets such as credentials in it.
- `post` writes to `.local/live/stream.jsonl` in the project given with `--project`, or in `<WORKSPACE_ROOT>` without it. The file rules and the `chmod 600` rule for `--prompt-file` also apply here.
- The speaker of a `post` is self-reported and is not verified. A post never replaces approval. The formal approval is `.local/tasks/<TASK_ID>-approved.md`.
- A `watch` started before the update to v2.7 skips posts, so restart it.

### How skills are placed

| `--skill-mode` | Behavior |
|---|---|
| `auto` (default) | Create relative symlinks, or fall back to copies where symlinks are unavailable |
| `symlink` | Use symlinks only, and fail if they cannot be created |
| `copy` | Always copy, and record the result in `.local/synced-skills.json` |

- After changing `shared/skills/`, run `sync-skills` again wherever copies are used.
- Give project-specific skills names that differ from the shared ones, because a shared skill replaces one with the same name.
- If a skill with the same name has different content and no sync record, it is moved to `.local/backups/` before it is replaced.
- Git does not track the placed skills, so run `sync-skills` after cloning a project.
- An old bulk link is migrated automatically only if it points directly to the current `shared/skills/`. If a link points elsewhere, goes through another link or is broken, the command changes nothing and reports an error.

### Work levels

| Level | Applies to | How to proceed |
|---|---|---|
| Light | Changes that affect none of the behavior, the contracts or the pass criteria | One agent makes the change and reports the diff |
| Standard | Does not trigger Step 1 Critical criteria and satisfies all five Standard conditions (clear criteria, compatible, local, reversible, no high risk) | Agree on the approach, then test (pre-start charter omitted) |
| Critical | Step 1 high-risk new features, new or breaking changes to public contracts, or any risk—even in a few lines—of silently wrong results | Separate the three roles, agree on a one-page pre-start charter, and follow every step |

The handoff JSON is required only for critical work. The generated `AGENTS.md` has the exact two-step criteria and five-item PM authority rules.

### Lifecycle

Repeat four steps, so that what you learn in one project helps the next.

1. **Create.** Run `new-project`. It asks for any option you leave out, unless you add `--non-interactive`. The wrappers `new-project.sh` (macOS, Linux, Git Bash) and `new-project.ps1` (Windows PowerShell) take the same arguments.
2. **Develop.** For critical work, the Tech Lead follows the `orchestrate-agents` skill: a read-only proposal, approval written to a file, execution, then inspection of the diff and a rerun of the tests. Each project keeps its approved Failure Matrices in `docs/specifications/` and its progress in `docs/STATUS.md`.
3. **Extract.** At a milestone, ask an agent to run the `extract-knowledge` skill. It saves a draft in `shared/knowledge/drafts/`. Use `record-learning` for single findings and `phase-retrospective` at the end of a phase.
4. **Evolve.** The PM decides on each proposal in the draft. Apply the accepted ones to `templates/AGENTS.md.template`, `templates/roles/` or `shared/skills/`, run the tests and `doctor`, then commit. Template changes reach only the projects you create afterwards.

### What `doctor` checks

One error makes the exit code `1`. Warnings alone leave it at `0`.

| Check | Error | Warning |
|---|---|---|
| Shared skills | No shared source, a missing target, skill or `SKILL.md`, or a custom link | A copy that differs from the source, or an old bulk link |
| Settings (projects only) | - | Missing `.claude/settings.json` or `.codex/config.toml` |
| Git (projects only) | A skill target or `.local/` is tracked or not ignored, or one of the eight required files is missing from the index (new format only) | - |
| Links | A broken symlink, or a directory that cannot be scanned | An absolute symlink |
| Rules | A missing required file or `@AGENTS.md` import | - |
| Team (projects only) | A missing file in `.tri-agent/`, an empty role file, invalid shared or personal settings, or a link in place of a real file | A project in the old format |
| Shared material (workspace only) | A fixed home path, or a problem with the handoff schema | - |

Extra files also count as a difference in a copy. `doctor` only checks and never repairs.

The check for fixed home paths misses user names that contain spaces, `file:` URLs, WSL mount points and paths that directly follow Japanese letters.

### Layout

```text
.devconfig/
├── devctl.py            # Management CLI
├── lib/                 # Internal modules of the CLI (team settings, live runs)
├── new-project.sh       # Wrapper for POSIX shells
├── new-project.ps1      # Wrapper for Windows PowerShell
├── global-rules.md      # Rules shared by the whole workspace
├── docs/specifications/ # Approved Failure Matrices
├── schemas/             # JSON Schemas for handoffs, team settings and the event log
├── templates/           # Templates for new projects (roles/ holds the role rules)
└── tests/               # Contract tests for devctl and the rules
```

### Tests

```bash
python3 -B -m unittest discover -s .devconfig/tests -v
```

The tests run in temporary directories and do not modify the repository.
They are approved contracts. Do not edit them to match an implementation. If you find a contradiction, return it to the Tech Lead.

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
| Tech Lead | Antigravity | 承認審査、タスク分配、成果物の検査 | `.tri-agent/roles/tech-lead.md` |
| Implementer | Claude Code | 設計提案と実装 | `.tri-agent/roles/implementer.md` |
| QA / Spec Controller | Codex | Failure Matrix、テスト、独立レビュー | `.tri-agent/roles/qa-spec-controller.md` と `qa-spec-controller` スキル |

表の担当は自由に入れ替えられる。変え方は[チーム設定](#チーム設定)を参照。呼び出し時に指定したロールを優先し、指定がなければチーム設定に従う。共有スキルは `.agents/skills/` と `.claude/skills/` の両方に同期される。

重要な作業では、設計審査・実装・検証を別々のセッションで行い、独立レビューには必ず新しいセッションを使う。どの段階でも、作った本人が自分の成果物に合格判定を出してはならない。

全員に共通する規約は `AGENTS.md` に置く。`CLAUDE.md` と `GEMINI.md` は、共通規約とロール規約へ案内する中立な入口である。`CLAUDE.md` は `@AGENTS.md` で共通規約を読み込む。
承認済み要件の範囲内の設計とテスト、および客観3条件（Silent Corruption・不可逆・合意要件変更）に該当しない仕様詳細は Tech Lead が審査・裁定する。要件の変更、重大な既知制限または誤り検知不能前提の受容、共通ルールの改定、委任外対立、最終受入れの5項目は PM（人間）が決める。

### チーム設定

どのプロジェクトにも `tech-lead`、`implementer`、`qa-spec-controller` の3席がある。各席は `antigravity`、`claude-code`、`codex` のどれかが担当し、1つのサービスが複数の席を担当してもよい。

#### 新規プロジェクトで選ぶ

`--team` でプリセットを1つ選ぶ。指定できるのは1回だけである。`--assign` は1席の担当を変え、席を変えて繰り返し指定できる。`custom` では3席すべてを指定する。

```bash
# プリセットを使う（省略時は standard）
python3 .devconfig/devctl.py new-project my-oss/preset-app --team claude-codex

# プリセットの1席だけを変える
python3 .devconfig/devctl.py new-project my-oss/review-app --team claude-only --assign qa-spec-controller=codex

# 自由に組み合わせる
python3 .devconfig/devctl.py new-project my-oss/custom-app --team custom \
  --assign tech-lead=codex --assign implementer=antigravity --assign qa-spec-controller=claude-code
```

| プリセット | `tech-lead` | `implementer` | `qa-spec-controller` |
|---|---|---|---|
| `standard` | `antigravity` | `claude-code` | `codex` |
| `claude-codex` | `codex` | `claude-code` | `codex` |
| `antigravity-claude` | `antigravity` | `claude-code` | `antigravity` |
| `antigravity-codex` | `antigravity` | `codex` | `antigravity` |
| `antigravity-only` | `antigravity` | `antigravity` | `antigravity` |
| `claude-only` | `claude-code` | `claude-code` | `claude-code` |
| `codex-only` | `codex` | `codex` | `codex` |

初回コミットには、`.gitignore`、`AGENTS.md`、`CLAUDE.md`、`GEMINI.md`、`.tri-agent/team.json`、3つのロール規約が必ず入る。個人の Git 除外設定に一致しても登録される。ほかの生成ファイルには、個人の除外設定がそのまま適用される。

`new-project` は、カテゴリ内の一時ディレクトリでファイルを用意し、作成先へ移してから `LICENSE` を加えて初回コミットを行う。`LICENSE` の著作権者には `--author` の値を使い、指定がなければ作成先で有効な Git の `user.name`、それもなければ `Project Contributors` を使う。先に作成先へ別のものが置かれると、空のディレクトリでも上書きせずに失敗する。コマンドが終わるまで、カテゴリと作成先を別のプロセスで移動や編集をしない。強制終了すると `.devctl-*` が残ることがある。削除する前に、実行中の `new-project` がないことと、中身と更新日時が中断した実行のものであることを確かめ、そのディレクトリだけを削除する。

#### 後から変える

全員の担当を変えるには、プロジェクトの `.tri-agent/team.json` を編集する。Git で管理し、常に3席すべてを書く。

```json
{
  "version": 1,
  "roles": {
    "tech-lead": { "provider": "antigravity" },
    "implementer": { "provider": "claude-code" },
    "qa-spec-controller": { "provider": "codex" }
  }
}
```

自分だけの変更は、プロジェクトに `.local/team.local.json` を作り、違う項目だけを書く。このファイルは Git 管理外である。

```json
{
  "version": 1,
  "roles": {
    "implementer": { "provider": "codex", "prompt": "変更点を短く説明する" }
  }
}
```

| 項目 | 意味 |
|---|---|
| `provider` | 席を担当するサービス |
| `model`（任意） | 使用するモデルの記録。実在するかは確認しない。切り替えは利用者が行う |
| `prompt`（任意） | その席への追加指示。プロジェクトの規約や、独立レビューの中立性は上書きできない。認証情報を書かない |

#### 実際の担当を確認する

`team show` はファイルを変更しない。ここでの `--assign` は、その回の表示にだけ反映される。

```bash
python3 .devconfig/devctl.py team show my-oss/preset-app
python3 .devconfig/devctl.py team show my-oss/preset-app --assign implementer=codex
python3 .devconfig/devctl.py team show my-oss/preset-app --json
```

- 優先順位は、`--assign`、`.local/team.local.json`、`.tri-agent/team.json` の順である。
- 上位の設定で `provider` が変わると、下位の `model` は別のサービスのものなので外れる。`prompt` は上書きされるまで残る。
- 不正なファイルは、上位の設定で隠れる場合でも必ずエラーにする。

#### 制限

この設定は、エージェントの起動、モデルの選択、セッションの追跡を行わない。席ごとに別のセッションを開き、ロールを明示して依頼する。1つのサービスが複数の席を担当する場合は、特に注意する。

#### 旧プロジェクトを移行する

v2.2 より前に作ったプロジェクトには `.tri-agent/` がない。そのままでも使え、自動では移行されない。`doctor` は警告だけを表示する。移行するまでは `AGENTS.md` にあるロールの表が正本であり、`team show` が表示する `standard` は参考値である。

移行は次の手順で、手動で行う。

1. いつでも戻せるように、プロジェクトの変更をコミットしておく。
2. 使いたい構成で参照用のプロジェクトを作る。たとえば `new-project experiments/team-reference --team claude-codex` を実行する。
3. 参照用の `.tri-agent/` を、旧プロジェクトにコピーする。
4. `GEMINI.md`、`CLAUDE.md`、`AGENTS.md` に独自に書いたロール固有の規約を、`.tri-agent/roles/` の該当するファイルに移す。`implementer.md` の命名規約とスキルレベル、各ファイルの見出しのプロジェクト名も直す。
5. `CLAUDE.md` と `GEMINI.md` を参照用の中立な内容に置き換え、プロジェクト名を直す。
6. `AGENTS.md` の冒頭とロールに関する節を、参照用の冒頭と「Roles」の節に置き換える。ほかの独自の規約は残す。
7. 旧 `.gitignore` を確認する。`.local/`、`.agents/skills`、`.claude/skills`、`.codex/skills` を除外する規則が必要である。`.tri-agent/` や次の手順のファイルを除外する規則があれば削除する。`.gitignore` がなければ、参照用のものをコピーする。
8. 旧プロジェクトのルートで、必須の8ファイルを名指しでステージする。

   ```bash
   git add -f -- .gitignore AGENTS.md CLAUDE.md GEMINI.md .tri-agent/team.json \
     .tri-agent/roles/tech-lead.md .tri-agent/roles/implementer.md .tri-agent/roles/qa-spec-controller.md
   ```

   `-f` を付けると、個人の Git 除外設定に一致するファイルもステージされる。個人設定を変える必要はない。`git add -f .` は `.local/` や共有スキルまでステージするので使わない。
9. `<WORKSPACE_ROOT>` で `team show` と `doctor` を実行する。必須ファイルが Git のインデックスになければ、`doctor` がファイルごとにエラーを出す。
10. `git diff --cached` で差分を見直し、コミットする。参照用のプロジェクトは削除してよい。

### 作業の3段階

| 段階 | 対象 | 進め方 |
|---|---|---|
| 軽微 | 挙動、契約、合否の基準を変えない変更 | 1体で修正し、差分を報告する |
| 通常 | Step 1（重要条件）に非該当で、基準明確・互換・局所・可逆・高リスクなしの5条件を満たす変更 | 方針を確認し、テストする（着手前まとめ合意は省略） |
| 重要 | Step 1 の高リスク新機能や公開契約の新設・破壊的変更、数行でも誤った結果を黙って返す恐れがある変更 | 3ロールを分離し、着手前まとめ合意（1回）から独立レビューまでの全手順を行う |

引き継ぎ JSON が必須なのは、重要の作業だけである。詳しい2ステップ判定条件と PM 専決5項目は、生成される `AGENTS.md` の「Three work levels」と「Approval authority」に書かれている。

### ライフサイクル

「生成 → 開発 → 抽出 → 進化」を繰り返し、プロジェクトで得た知見を次のプロジェクトに生かす。

#### Step 1: 生成

作るものが決まっていれば、`new-project` を実行する。オプションを省略した項目は対話で入力する。

```bash
python3 .devconfig/devctl.py new-project my-oss/task-app \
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
2. 採用した提案を、`AGENTS.md.template`（共通規約）、`templates/roles/`（ロール固有の規約）、または `shared/skills/` に反映する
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
| `team show <project_path> [--assign ROLE=PROVIDER] [--json]` | 個人設定も反映した3席の担当を表示する |
| `doctor [<project_path>] [--json]` | プロジェクト、または省略時はワークスペース全体を検査する |
| `run [オプション] -- <command> [args...]` | エージェントの CLI を実行し、進行状況を記録する（[ライブ監視](#ライブ監視)） |
| `post [オプション]` | 判断、所見、方針を同じログに投稿する（[判断や所見の投稿](#判断や所見の投稿)） |
| `watch [<project_path>] [オプション]` | 記録された進行状況を、別の端末で表示する |

終了コードは、成功が `0`、エラーが `1`、引数の誤りが `1` または `2` である。`run` は、実行したコマンドの終了コードをそのまま返す。
CLI のメッセージは英語で、文言は変わることがある。自動化には、終了コードと、`doctor --json` の `ok` と `status` を使う。

#### 出力言語を変える

CLI に言語を切り替える設定はないが、エージェントが応答する言語は変えられる。たとえば日本語にするには、プロジェクトの `AGENTS.md` にある「Language policy」の節を編集する。共有スキルもこの指定に従う。

新しく作るすべてのプロジェクトの既定を変えるには、`templates/AGENTS.md.template` と、`shared/skills/*/SKILL.md` の言語に関する行を編集する。契約テストは、ここの既定が英語であることを求める（`test_pipeline_contract_v25.py` の `FM-165` と `FM-166`）。そのため、重要の作業として、文面と合わせて Failure Matrix とテストも更新する。

#### ライブ監視

`run` はエージェントの CLI を起動して進行状況を記録し、`watch` はその記録を別の端末に表示する。`run` は子の出力を画面に転送しない。`watch` は読み取り専用で、ファイルを変更しない。

```bash
# 端末1: ログを追尾する
python3 .devconfig/devctl.py watch my-oss/demo-app

# 端末2: Claude Code を実行する
python3 .devconfig/devctl.py run --project my-oss/demo-app \
  --role implementer --provider claude-code --task-id IMPL-001 \
  --from-role tech-lead --from-provider antigravity \
  --prompt-file my-oss/demo-app/.local/tasks/IMPL-001-design.md \
  --raw-out my-oss/demo-app/.local/handoff/IMPL-001-raw.jsonl \
  -- claude -p --output-format stream-json --verbose --include-partial-messages
```

Codex では `--provider codex` を指定し、`--` の後に `codex exec --json -` を渡す。

依頼文の渡し方は2つある。

- **記録する**: `--prompt-file <path>` を指定すると、ファイルの内容を子の標準入力に送り、全文をログに記録する。`watch` で依頼と返答を並べて読める。このファイルに認証情報などの機密情報を書かない。
- **記録しない**: `--prompt-file` を省略すると、子は `< task.md` などの標準入力をそのまま引き継ぐ。そこに渡した依頼文を `run` は記録しない。ただし、エージェント自身が出力した内容はログに残る。

ログは、プロジェクトの `.local/live/stream.jsonl` に追記する。`--project` を省略した場合は、`<WORKSPACE_ROOT>` の同じ場所を使う。各行の形式は `schemas/live-stream.schema.json` で定める。ログは自動では削除されない。不要になったら、`run` が動いていないときに削除してよい。

| `run` のオプション | 意味 |
|---|---|
| `--role`、`--provider`、`--task-id` | 必須。誰が、どのサービスで、何の作業をするか |
| `--prompt-file <path>` | ファイルの内容を子に渡し、全文を記録する。1 MiB 以下の UTF-8 テキストに限り、空のファイルは使えない |
| `--from-role <role>`、`--from-provider <provider>` | 任意。依頼の送信元を記録する。必ず両方を、`--prompt-file` と一緒に指定する |
| `--handoff-out <path>` | 最終報告の JSON object だけを抽出して保存する。Claude Code では `structured_output`、Codex では最後の `agent_message` を使う。抽出できなければ何も保存せず、終了コード `1` を返す。`antigravity` では使えない |
| `--raw-out <path>` | 子の標準出力を、加工せずそのまま保存する |

| `watch` のオプション | 意味 |
|---|---|
| なし | 追記分だけを、Ctrl+C を押すまで表示する |
| `--view <mode>` | 表示モードを `compact`（既定）、`chat`、`raw` から選ぶ。違いは次の表を参照 |
| `--from-start` | 既存の行も先頭から表示する |
| `--once` | 既存の行をすべて表示して終了する |
| `--poll-interval <sec>`、`--no-color` | 確認の間隔を変える（既定は0.5秒）。色を付けない |

| `--view` | 表示する内容 |
|---|---|
| `compact`（既定） | 依頼、発言、投稿、公開された思考、ツール実行の1行要約、失敗したツールの結果、診断 |
| `chat` | 依頼、発言、投稿、エラーだけ |
| `raw` | ログの全イベント。ツールの入力と結果も全文を表示する |

- 表示モードで変わるのは表示だけである。ログには常に全イベントが残るので、`--once --view raw` などで後から別のモードで読み直せる。エラーと異常終了は、どのモードでも表示する。
- `compact` と `chat` は、引き継ぎ報告を読みやすく整形する。整形された表示は、報告の保存や承認が済んだことを意味しない。`run` の終了コードと `--handoff-out` のファイルで確かめる。
- `--raw-out` と `--handoff-out` は新規ファイル限定で、既存のファイルを上書きしない。相対パスは現在のディレクトリを基準とする。ワークスペース内にあり、親ディレクトリが存在し、リンクを経由しないパスだけを使える。
- `--prompt-file` にも、ワークスペース内のファイルだけを使える。symlink とハードリンク、ログや出力先と重なるファイルは拒否する。
- `--prompt-file` を使うとき、既存のログに他の利用者がアクセスできる権限があれば、`run` は子を起動せずに終了する。`chmod 600` で制限する。Windows の ACL は検査しない。
- `--prompt-file` は、標準入力を読むコマンドに使う。依頼文を送信できなければ引き継ぎ報告を保存せず、`1`、または子自身の失敗を表す終了コードを返す。
- ログと `--raw-out` の生出力には、依頼文、ソースコード、ツールが表示した認証情報などの機密情報が含まれることがある。ローカル専用とし、共有しない。コマンドに含まれる機密値は、ログでも `watch` でもマスクされない。生成したプロジェクトでは `.local/` が Git から除外される。`<WORKSPACE_ROOT>` 自体を Git で管理する場合は、そこでも `.local/` を除外する。
- `run` は権限を与えず、承認の代わりにもならない。CLI には、`run` を使わない場合と同じ権限の指定を渡す。
- コマンドがシグナルで終了すると、終了コードは「128＋シグナル番号」になる。Ctrl+C ではコマンドを停止し、`130` を返す。
- Windows では、`.cmd` と `.bat` の引数を `cmd.exe` が解釈する。`%` や改行など、内容が変わってしまう引数は `run` がエラーにする。`.exe` 版の CLI を使うか、標準入力で渡す。

#### 判断や所見の投稿

`post` は、CLI の外で行った判断、レビューの所見、方針を記録する。`watch` では、依頼や返答と並べて表示される。

```bash
python3 .devconfig/devctl.py post --project my-oss/demo-app \
  --role tech-lead --provider antigravity --task-id IMPL-001 \
  --to-role implementer --to-provider claude-code \
  --text "設計を確認した。条件は承認ファイルを参照"
```

- 本文は `--text` か `--text-file` のどちらかで渡す。長文や `-` で始まる本文には `--text-file` を使う。`--text` の内容は、シェルの履歴やプロセス一覧に残ることがある。
- `--role` と `--provider` は発言者を表す。宛先は `--to-role` と `--to-provider` の両方で指定し、PM や全員に宛てる場合は省略する。
- `post` は本文の全文をログに記録する。認証情報などの機密情報を書かない。
- `post` の記録先は、`--project` で指定したプロジェクトの `.local/live/stream.jsonl` である。省略時は `<WORKSPACE_ROOT>` のログを使う。使えるファイルの条件と `chmod 600` の制限は、`--prompt-file` と同じである。
- `post` の発言者は自己申告で、本人かどうかは確認されない。投稿は承認の代わりにならない。正式な承認は `.local/tasks/<TASK_ID>-approved.md` による。
- v2.7 への更新前に起動した `watch` は投稿を読み飛ばすため、起動し直す。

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
| Git（プロジェクト指定時のみ） | スキルの配布先と `.local/` が追跡されている、または ignore から漏れている。新形式で必須の8ファイルがインデックスにない | - |
| リンク | 切れたリンク、走査できないディレクトリ | 絶対パスのリンク |
| ルール | 必須ファイルや `@AGENTS.md` の参照の欠落 | - |
| チーム（プロジェクト指定時のみ） | `.tri-agent/` 内のファイルの欠落、空のロール規約、共有設定や個人設定の不正、リンクの使用 | 旧形式のプロジェクト |
| 共通資材（ワークスペースのみ） | 固定ホームパス、引き継ぎ用スキーマの不備 | - |

コピーとの差には、余分なファイルも含む。`doctor` は検査だけを行い、修復しない。

固定ホームパスの検査では、空白を含むユーザー名、`file:` 形式の URL、WSL のマウント先、日本語の文字に直結したパスを検出できない。

### 構成

```text
.devconfig/
├── devctl.py            # 管理 CLI の本体
├── lib/                 # 管理 CLI の内部モジュール（チーム設定、ライブ監視）
├── new-project.sh       # POSIX 用ラッパー
├── new-project.ps1      # Windows PowerShell 用ラッパー
├── global-rules.md      # ワークスペース共通ルール
├── docs/specifications/ # 承認済みの Failure Matrix
├── schemas/             # 引き継ぎ報告、チーム設定、イベントログの JSON Schema
├── templates/           # 新規プロジェクトのテンプレート（roles/ はロール固有の規約）
└── tests/               # devctl と規約文書の契約テスト
```

### テスト

```bash
python3 -B -m unittest discover -s .devconfig/tests -v
```

契約テストは一時ディレクトリで動き、リポジトリ自体を変更しない。
`tests/` は承認済みの契約である。実装に合わせて書き換えず、矛盾があれば Tech Lead に差し戻す。
