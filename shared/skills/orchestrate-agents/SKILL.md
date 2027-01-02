---
name: orchestrate-agents
description: >
  Tech Lead runbook for calling the agents assigned to the other seats in two stages,
  a read-only proposal followed by an approved execution, and then inspecting the results.
  Includes example commands for Claude Code (claude -p) and Codex (codex exec).
  Triggered when the Tech Lead is asked "have Claude Code implement this",
  "have Codex write the tests", "delegate this to the agents", "orchestrate agents",
  or an equivalent request in any language.
---

# Orchestrate Agents Skill (two-stage CLI orchestration)

These are the steps for the Tech Lead to make requests to the agents that fill the Implementer and QA / Spec Controller seats, and to inspect the deliverables.
An agent that was called this way does not use this skill to start yet another agent.

## Check who fills each seat

First, check who fills each seat at the root of the project (on Windows, use `py -3` instead of `python3`).

```bash
python3 "<WORKSPACE_ROOT>/.devconfig/devctl.py" team show .
```

- The order of precedence is the current instruction, the personal settings (`.local/team.local.json`), then the shared settings (`.tri-agent/team.json`).
- If it reports an error, do not guess the seats. Fix the settings before you continue.
- Even if one service fills several seats, use a separate session for each seat. Never give several roles to one session.
- `model` is a note and is not applied automatically. The user chooses the model to use.
- `prompt` gives extra instructions to add to the request for that seat. It cannot override the rules or what was approved. Never add it to a request for an independent review.

**Projects in the old format**: a project is in the old format if it has no `.tri-agent/` and its `AGENTS.md` does not refer to `.tri-agent/team.json`. Take the seats from the role table in `AGENTS.md`, and the role-specific rules from `GEMINI.md` (Tech Lead), `CLAUDE.md` (Implementer) and the `qa-spec-controller` skill. The seats that `team show` prints are only a reference, so if they differ from the role table, the role table takes precedence.

### Adapting the example commands

The CLI commands below are examples for when Claude Code is the Implementer and Codex is the QA / Spec Controller.
With another assignment, choose the permissions by role, not by service name.

| Work | Permissions and session |
|---|---|
| Proposing a design or a Failure Matrix | Read-only |
| Implementation | May write within the approved scope. Must not change `tests/` or `docs/specifications/` |
| Writing tests | May change only `tests/` and `docs/specifications/` |
| Independent review | Read-only. Always in a new session, never a resumed one |

- If Claude Code fills the QA seat, do not reuse the `--disallowedTools` for implementation as is. Allow writing to the tests, and forbid editing the implementation instead.
- For a service that has no example in this skill, the user opens a new session and passes it the same task file. Do not run unverified commands on a guess.

## Which levels this applies to

Decide the level before you start, using "Three work levels" in `AGENTS.md`.

- **Critical**: Follow every step in this skill. The handoff JSON is required only for critical work, and is saved to `.local/handoff/<TASK_ID>-result.json`.
- **Standard**: Confirm the approach, implement and test. A short written report is enough.
- **Light**: One agent makes the change and reports the diff.

At every level, have unresolved questions reported as `open_questions`, and do not treat the work as complete until they are closed.
For critical work, the Tech Lead never also implements, and never makes the fixes after returning work.

## Overall flow

1. (**Critical only**) Agree on a short one-page pre-start charter with the PM (see "Approval authority" in `AGENTS.md`). Omit it for Standard and Light work
2. Write a task file
3. **Stage 1**: ask for a proposal, read-only
4. Review the proposal and write an approval file
5. Record the baseline for the inspection
6. **Stage 2**: allow writing and have the approved work done
7. Inspect the deliverables, and decide to pass or return them

If you combine design and execution in one call, the agent either prints a request for approval and exits, or implements without approval. Always separate them.

The standard order is: (for Critical work, a pre-start charter,) QA proposes the Matrix, the Tech Lead adds counterexamples and approves it, QA writes the tests, the Implementer proposes a design, approval, the Implementer implements, the Tech Lead inspects, and QA reviews independently.

## Preparation

The examples are for a POSIX shell and run at the root of the project. Replace `<WORKSPACE_ROOT>` with the actual path of the parent directory that contains `.devconfig/`.

```bash
SCHEMA="<WORKSPACE_ROOT>/.devconfig/schemas/handoff.schema.json"
mkdir -p .local/tasks .local/handoff
```

CLI options can change between versions. Check them with `claude --help` and `codex exec --help` the first time and after each update.

### Task files

Write the following in `.local/tasks/<TASK_ID>-<slug>.md`. Give each file only one purpose.

- The Task ID and the assigned role (such as `implementer` or `qa-spec-controller`)
- The path of the role rules (such as `.tri-agent/roles/implementer.md`. For a project in the old format, see "Check who fills each seat")
- The paths of the specifications, Failure Matrix and tests that must be read
- What may be changed, and what must not be changed
- The completion criteria and the test command to run (**state test execution ownership explicitly**, e.g. Host-only tests by Implementer and Device/real-environment or full suites by Tech Lead, to prevent permission denials and duplicate runs)
  - Never pre-fix `open_questions: []` or `status: "completed"` in the completion criteria. State that any unresolved questions or acceptance-scope shifts must be recorded in `open_questions` for the Tech Lead to rule on.
- The stage of this call and the expected output
  - When using `devctl.py run --handoff-out`, tell the child agent not to create or edit the handoff JSON file itself and only return the schema-shaped final response (pair with `--disallowedTools "Edit(.local/handoff/**)" "Write(.local/handoff/**)"` for Claude Code).
  - Put lengthy tables, comparison notes or handoff details in a separate Markdown file (such as `.local/handoff/<TASK_ID>-notes.md`) and point to it via `handoff_markdown_path` instead of packing `next_action`.
- Split large multi-layer Critical tasks (such as compiler + runtime) by layer or contract group (one session = one responsibility) to avoid quadratic input-token growth, linking cross-layer representative cases via shared `FM-xxx` IDs.
- Give each verification command as a single simple command rather than chained pipelines so permission filters do not block it.

### Pre-request check (commands and verification tools)

Before issuing a Stage 1 or Stage 2 task file, confirm two things:

1. **Exact command alignment**: Match the exact form of any measurement or verification command written in the task file with the CLI `--allowedTools` entries (for example, single-unit verification or compiler syntax-check commands writing only to `.local/cache/`).
2. **Early tool sanity check**: At the start of Stage 1, run a quick sanity check on downstream verification tools (compilers, debuggers, dynamic probes) so permission prompts or environment limits do not stall Stage 2.

For the QA seat, also say explicitly to use the `qa-spec-controller` skill. Placing the settings files does not switch the role by itself.

## Stage 1: Read-only proposal

Require three mandatory sections and two recommended sections in an Implementer Stage 1 design proposal (in addition to approach, files and open questions):

- **Mandatory 1 — Literal deviations from the Matrix**: Proactively flag any point where the design differs literally from a mandatory rule in the Failure Matrix, even if you believe it is equivalent or safe.
- **Mandatory 2 — What to retire**: List approximate checks, legacy guards or duplicate paths that become unnecessary once a new safety net or structural improvement lands (reduce approximations while adding features).
- **Mandatory 3 — Inputs where both toolchains succeed with different values**: Whenever widening acceptance, check whether any input compiles/runs without error on both source and target toolchains while silently changing values, including places where an AST or IR drops information (check both false-negative misses and false-positive rejections).
- **Recommended — Approximations that lean permissive**: List any remaining heuristics and under what conditions they could err toward accepting input.
- **Recommended — Follow-ups from prior retrospectives**: Note how open concerns carried over from previous phases are addressed.

Allow read-only inspection commands (such as compiler syntax checks or `.local/cache/`-only probes) in `--allowedTools`, or attach measured outputs gathered by the Tech Lead, so design assumptions are verified rather than guessed.

Use the standard `devctl.py run` commands in "Watching the progress live" below. Reuse of Claude Code's Stage 1 `session_id` is strictly limited to Implementer Stage 1 -> Stage 2; QA calls (proposal, test writing, independent review) always run in independent sessions (such as `--ephemeral`).

## Approval

Review the proposal, and write the following in `.local/tasks/<TASK_ID>-approved.md`.

- Approval, or approval with conditions
- Answers to the open questions (leave none unanswered)
- For a Failure Matrix, the counterexamples that the Tech Lead independently added, and where to save the approved version (`docs/specifications/`)
- The files that may be changed
- The instructions and completion criteria for Stage 2

If it includes any of the five items reserved for the PM under "Approval authority" in `AGENTS.md` (or widening acceptance, weakening tests, turning `FAIL` into `ACCEPTED`, or skipping required checks), do not proceed until the PM approves. Decide specification details that do not trigger the three objective criteria directly without pausing for the PM.
If the proposal has a problem, write down your findings and repeat Stage 1.

## Record the baseline for the inspection

`git diff` does not show changes to untracked files. Commit the approved tests and Failure Matrix before Stage 2.
If you cannot commit, record their hashes.

```bash
git status --short
git hash-object tests/test_example.py
```

If there are already uncommitted changes, make a note of them, so that you can tell them apart from the agent's changes.

## Stage 2: Execution after approval

Use the standard `devctl.py run` commands in the next section, adjusting allowed test commands and budget limits to your project.

- **Claude Code `--resume` budget**: `--max-budget-usd` applies to the **cumulative session cost**, not just the resumed call. Set it above Stage 1 cumulative spend plus expected Stage 2 spend.
- **Long runs and host sleep**: Repeated `api_retry` loops during host sleep can consume tokens and budget without progress. Pace long runs around rate-limit windows and finish at natural boundaries before sleep.
- **Codex write scope**: `--sandbox workspace-write` also allows writing to `src/`. Always verify the changed scope during inspection.
- **Never overwrite an existing report**: For rework, use an ID with a suffix such as `IMPL-001-R2`.

### Running the CLIs directly without `devctl.py run`

If you run a CLI directly without live monitoring, pass the task file on stdin (`< .local/tasks/...`) and adjust the output flags as follows:

- **Claude Code**: Use `--output-format json` to save the outer JSON envelope to `.local/handoff/IMPL-001-raw.json`, then extract `structured_output` and save it to `.local/handoff/<TASK_ID>-result.json` (never deliver `IMPL-001-raw.json` as the final report; if extraction fails, treat the handoff as missing).
- **Codex**: Omit `--json` and pass `-o .local/handoff/<TASK_ID>-result.json` (or `.md` for prose proposals) to save only the final response.

```bash
# Extracting structured_output from a direct Claude Code run
python3 -c '
import json, sys
with open(sys.argv[1], encoding="utf-8") as f:
    raw = json.load(f)
report = raw.get("structured_output")
if raw.get("is_error") or not isinstance(report, dict):
    sys.exit("structured_output is missing: " + sys.argv[1])
with open(sys.argv[2], "x", encoding="utf-8") as f:
    json.dump(report, f, ensure_ascii=False, indent=2)
' .local/handoff/IMPL-001-raw.json .local/handoff/IMPL-001-result.json
```

## Watching the progress live

By default, start agent CLIs through `devctl.py run` and follow the progress with `devctl.py watch` in another terminal.
The two stages, the approval and the permission options stay the same. `run` grants no permissions and does not replace approval.

First, start watching in a separate terminal. `run` does not forward the child's output to the screen, so everything is shown in `watch`.

```bash
python3 "<WORKSPACE_ROOT>"/.devconfig/devctl.py watch .
```

Choose the view with `--view`. `compact` (default) shows the conversation and a one-line summary of each tool call, `chat` shows only the conversation, and `raw` shows every event.
The log is appended to `.local/live/stream.jsonl` in the project. The view never changes what is in the log.

Choose how to pass the prompt by whether it should be recorded.

- **Recorded**: Pass it with `--prompt-file`. The full text is recorded in the log, so `watch` can show the request next to the replies. Do not use it for a file that contains secrets such as credentials. `run` does not start if other users can access an existing log, so restrict the log with `chmod 600`.
- **Not recorded**: Omit `--prompt-file` and add `< <task file>` to the end of the command, to pass the prompt through standard input. `run` does not record this prompt.

The examples below record the prompt. `--from-role` and `--from-provider` name the sender of the request. Replace `antigravity` in the examples with the service that actually fills the Tech Lead seat.

### Example: Run Claude Code with live monitoring

For Claude Code, pass `--output-format stream-json --verbose --include-partial-messages` instead of `--output-format json`.

In **Stage 1** (read-only), use `--raw-out` so that you can read the proposal.

```bash
python3 "<WORKSPACE_ROOT>"/.devconfig/devctl.py run --project . \
  --role implementer --provider claude-code --task-id IMPL-001 \
  --from-role tech-lead --from-provider antigravity \
  --prompt-file .local/tasks/IMPL-001-design.md \
  --raw-out .local/handoff/IMPL-001-design.jsonl \
  -- claude -p \
  --output-format stream-json --verbose --include-partial-messages \
  --permission-mode dontAsk \
  --tools "Read,Glob,Grep,Bash" \
  --allowedTools "Read" "Glob" "Grep" "Bash(git status *)" "Bash(git diff *)" "Bash(git log *)" \
  --strict-mcp-config
```

The raw output is JSONL with one event per line. Show the proposal and the session ID for Stage 2 from the last `result` event.

```bash
python3 -c '
import json, sys
with open(sys.argv[1], encoding="utf-8") as f:
    events = [json.loads(line) for line in f if line.startswith("{")]
last = [e for e in events if e.get("type") == "result"][-1]
if last.get("is_error") is not False:
    sys.exit("Stage 1 failed: " + sys.argv[1])
print(last["result"])
print("session_id:", last["session_id"])
' .local/handoff/IMPL-001-design.jsonl
```

In **Stage 2** (execution after approval), resume from the same directory as Stage 1 with `session_id` and add `--handoff-out`. `run` extracts and saves `structured_output`, so you do not extract it by hand.

```bash
SESSION_ID="<session_id from Stage 1>"

python3 "<WORKSPACE_ROOT>"/.devconfig/devctl.py run --project . \
  --role implementer --provider claude-code --task-id IMPL-001 \
  --from-role tech-lead --from-provider antigravity \
  --prompt-file .local/tasks/IMPL-001-approved.md \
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
  --json-schema "$(cat "$SCHEMA")"
```

### Example: Run Codex with live monitoring

Add `--json` to `codex exec`, and use `--handoff-out` instead of `-o`.

```bash
python3 "<WORKSPACE_ROOT>"/.devconfig/devctl.py run --project . \
  --role qa-spec-controller --provider codex --task-id QA-002 \
  --from-role tech-lead --from-provider antigravity \
  --prompt-file .local/tasks/QA-002-approved.md \
  --handoff-out .local/handoff/QA-002-result.json \
  -- codex -a never exec --json \
  -C "$PWD" \
  --sandbox workspace-write \
  --ephemeral \
  --output-schema "$SCHEMA" \
  -
```

For a Failure Matrix proposal or an independent review, change it to `--sandbox read-only`. A proposal is prose, so omit `--output-schema "$SCHEMA"` and use `--raw-out` instead of `--handoff-out`.

### Post decisions and findings

The Tech Lead posts with `devctl.py post` at the following points, so that the whole course of the work can be followed in `watch`.

- When you decide on a direction
- When you approve a proposal or return it
- When you have summarized the findings of an inspection or a review

```bash
python3 "<WORKSPACE_ROOT>"/.devconfig/devctl.py post --project . \
  --role tech-lead --provider antigravity --task-id IMPL-001 \
  --to-role implementer --to-provider claude-code \
  --text-file .local/tasks/IMPL-001-review.md
```

- A post never replaces approval. The formal approval is `.local/tasks/<TASK_ID>-approved.md`.
- The speaker of a post is self-reported and is not verified.
- The full text of a post stays in the log. Do not include secrets such as credentials.
- You can pass a short message with `--text`. Omit `--to-role` and `--to-provider` for a message to the PM or to everyone.
- What a child started by `run` says is recorded automatically, so you do not need to post it.

### Which output to use

| Output | Content | Use |
|---|---|---|
| `.local/live/stream.jsonl` | Events converted to one format shared by all services | Monitoring with `watch` |
| `--raw-out` | The raw stdout of the child, saved unmodified | Stage 1 proposals, investigating failures |
| `--handoff-out` | Only the JSON object extracted from the final report | Handoff reports |

- `--raw-out` and `--handoff-out` create new files only and never overwrite an existing report. For rework, use an ID with a suffix.
- `run` returns the child's exit code as is. Even if the child exits with `0`, `run` returns `1` and saves no report if it cannot extract the final report. Treat the handoff as missing.
- `run` only verifies that the report is a JSON object. Do not skip the inspection of the deliverables.
- A formatted reply in `watch` does not mean that the report was saved or approved. Check the exit code of `run` and the `--handoff-out` file.
- The log and the raw output from `--raw-out` can contain sensitive information. Secrets inside a command are not masked either. Do not share them or add them to Git.
- `--handoff-out` is not available for `antigravity`.

## Safety principles

| Setting | Reason |
|---|---|
| `--strict-mcp-config` | Keeps unrelated MCP servers in the user's environment (such as email) from being loaded |
| `--disallowedTools` | Prevents editing the approved tests and Matrix, committing and pushing |
| `--permission-prompts none` | Automatically denies operations that are not allowed, so that the run does not hang waiting for an answer |
| `--max-budget-usd` | Limits the cost of an unexpectedly long run |

- Never use settings that skip all permission checks, such as `--dangerously-skip-permissions`.
- Forbidding `Edit(...)` does not prevent writes made through shell commands. Do not skip the diff inspection.
- Do not write credentials in task files.

## Inspecting the deliverables

Treat the exit code and the handoff report as a self-assessment. Always check the following yourself.

```bash
git status --short
git diff --stat
git diff -- tests/
git diff --cached -- tests/
git hash-object tests/test_example.py
```

`git diff -- tests/` alone does not show staged changes. Always run `git diff --cached -- tests/` as well.

1. The changes are within the approved scope (check untracked files too)
2. After the Implementer's work, `tests/` and the approved Matrix have no diff, and the recorded hashes match
3. After the QA work, nothing has a diff except `tests/` and `docs/specifications/`, where the approved Matrix is kept
4. You ran the tests again yourself, and the counts match the report
5. `SKIP`, not run and `ACCEPTED` are not included in `PASS`
6. `changed_files` matches the actual diff
7. You reassessed the level from the actual diff, and no required step is missing
8. Every item in `open_questions` is closed

## Requesting an independent review

Once the inspection passes, ask a QA agent in a new session for an independent review.

Use the fixed template below, with only the requirements, the Failure Matrix and where to find the diff. Do not pass on the implementer's claims or your own preconceptions (such as "it should be fine" or "this part looks suspicious").

```text
Task ID: <TASK_ID>
Role: qa-spec-controller (follow "C. Independent review" in the skill)
Requirements: <path>
Failure Matrix: <path>
Diff: <base commit and target paths>
```

If Codex fills the seat, use the "Run Codex with live monitoring" example above with `--sandbox read-only` and `--handoff-out .local/handoff/<TASK_ID>-result.json` (or `-o .local/handoff/<TASK_ID>-result.json` when running directly).
Keep this file as the original verdict, without summarizing or rewriting it. Treat any check that could not run in read-only mode as unverified.

For large or multi-layer diffs, split the independent review into small contract groups to guard against rate limits or interruptions, and post scope/progress checkpoints with `devctl.py post` before and after each pass. If PM final acceptance proceeds with an incomplete final independent review, explicitly record both known limitations and the missing final review verdict in `docs/STATUS.md` and the Failure Matrix.

## Passing and the completion report

If the independent review finds no major defect, update `docs/STATUS.md`. Commit only after the inspection and the review are finished.
If a major defect is found, add it to the Failure Matrix and the regression tests, and do not close it until you have confirmed the fix.

The completion report to the PM must include the four items defined in `.tri-agent/roles/tech-lead.md` section 4 (unverified items, dismissed major findings with reasons, path of the original QA verdict, and delegated major decisions with how mistakes would surface).
Also list 1 to 3 reusable learning candidates and ask the PM whether to run `record-learning` or `phase-retrospective` (or `extract-knowledge` at milestones). Never modify shared rules or knowledge without PM approval.

## Returning and interrupting work

- Write a return file with the `FM-xxx`, the steps to reproduce, the expected result and the actual result. For local fixes you may pass it to the Implementer in the same session (`--resume`), but switch to a new session for design revisions or long sessions (around 100+ turns). Always pass rework to the QA / Spec Controller in a new session.
- For rework, use an ID with a suffix, such as `IMPL-001-R2`, and keep the earlier report.
- If an approved test was changed, return the work whatever the change was.
- **Read-only consultation before returning (recommended even before the first return)**: When an independent review raises multiple boundary findings, hold a short read-only consultation with the Implementer (and QA if needed) before rewriting the Matrix or returning, to separate false rejections vs missed rejections, downstream compiler/runtime stops, and whether approximate re-implementation is justified.
- If the same problem (or same root structure) remains after returning twice, stop local patches and switch to a design and Failure Matrix review. Start with a short read-only design consultation with the Implementer asking whether the underlying premise should change into a structure that avoids guessing.
- If `status` is `blocked` or `needs_approval`, answer the `open_questions` before resuming.
- Before you revert an unintended change, check that it does not include uncommitted changes that were already there.
