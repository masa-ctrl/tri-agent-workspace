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

1. Write a task file
2. **Stage 1**: ask for a proposal, read-only
3. Review the proposal and write an approval file
4. Record the baseline for the inspection
5. **Stage 2**: allow writing and have the approved work done
6. Inspect the deliverables, and decide to pass or return them

If you combine design and execution in one call, the agent either prints a request for approval and exits, or implements without approval. Always separate them.

The standard order is: QA proposes the Matrix, the Tech Lead adds counterexamples and approves it, QA writes the tests, the Implementer proposes a design, approval, the Implementer implements, the Tech Lead inspects, and QA reviews independently.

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
- The completion criteria and the test command to run
- The stage of this call and the expected output

For the QA seat, also say explicitly to use the `qa-spec-controller` skill. Placing the settings files does not switch the role by itself.

## Stage 1: Read-only proposal

### Example: Claude Code (design proposal)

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

In the output JSON, `result` is the proposal and `session_id` is the session ID to use in Stage 2.

### Example: Codex (Failure Matrix proposal)

```bash
codex -a never exec \
  -C "$PWD" \
  --sandbox read-only \
  --ephemeral \
  -o .local/handoff/QA-001-matrix.md \
  - < .local/tasks/QA-001-matrix.md
```

`--ephemeral` keeps no session. It keeps the proposal, the test writing and the review independent, so that earlier assumptions are not carried over.

## Approval

Review the proposal, and write the following in `.local/tasks/<TASK_ID>-approved.md`.

- Approval, or approval with conditions
- Answers to the open questions (leave none unanswered)
- For a Failure Matrix, the counterexamples that the Tech Lead independently added, and where to save the approved version (`docs/specifications/`)
- The files that may be changed
- The instructions and completion criteria for Stage 2

If it includes anything reserved for the PM (such as changing requirements, adopting or rejecting a product specification, accepting a critical known limitation, or revising the common rules), do not proceed until the PM approves.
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

### Example: Claude Code (implementation)

Resume the same session from the same directory as Stage 1.

```bash
SESSION_ID="<session_id from Stage 1>"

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

Adjust the allowed test command and the budget limit to your project.

The output of `claude` is an outer JSON object that includes information about the run. Only `structured_output` is the handoff report, so extract it and save it to `.local/handoff/<TASK_ID>-result.json`.

```bash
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

If the extraction fails, treat the handoff as missing. Do not use `IMPL-001-raw.json` as the final deliverable.
Do not overwrite an existing report. For rework, use an ID with a suffix.

### Example: Codex (writing tests)

This is a new session, so write the path of the approved Matrix in the task file.

```bash
codex -a never exec \
  -C "$PWD" \
  --sandbox workspace-write \
  --ephemeral \
  --output-schema "$SCHEMA" \
  -o .local/handoff/QA-002-result.json \
  - < .local/tasks/QA-002-approved.md
```

`workspace-write` also allows writing to `src/`. Check the scope of the changes in the inspection below.
`-o` saves only the last response, so Codex needs no extraction step.

## Watching the progress live

For long work, you can wrap the commands above in `devctl.py run` and follow the progress with `devctl.py watch` in another terminal.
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

In **Stage 2** (execution after approval), add `--handoff-out`. `run` extracts and saves `structured_output`, so you do not extract it by hand.

```bash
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

For a Failure Matrix proposal or an independent review, change it to `--sandbox read-only`. A proposal is prose, so use `--raw-out` instead of `--handoff-out`.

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

If Codex fills the seat, run the Codex command from Stage 1 with `--output-schema "$SCHEMA"` added and `-o` changed to `.local/handoff/<TASK_ID>-result.json`.
Keep this file as the original verdict, without summarizing or rewriting it. Treat any check that could not run in read-only mode as unverified.

## Passing and the completion report

If the independent review finds no major defect, update `docs/STATUS.md`. Commit only after the inspection and the review are finished.
If a major defect is found, add it to the Failure Matrix and the regression tests, and do not close it until you have confirmed the fix.

The completion report to the PM must include the unverified items, the major findings that the Tech Lead dismissed with the reasons, and the path of the original QA verdict.

## Returning and interrupting work

- Write a return file with the `FM-xxx`, the steps to reproduce, the expected result and the actual result. You may pass it to the Implementer in the same session. Pass it to the QA / Spec Controller in a new session.
- For rework, use an ID with a suffix, such as `IMPL-001-R2`, and keep the earlier report.
- If an approved test was changed, return the work whatever the change was.
- If the same problem remains after you return it twice, stop repeating and review the design and the Failure Matrix.
- If `status` is `blocked` or `needs_approval`, answer the `open_questions` before resuming.
- Before you revert an unintended change, check that it does not include uncommitted changes that were already there.
