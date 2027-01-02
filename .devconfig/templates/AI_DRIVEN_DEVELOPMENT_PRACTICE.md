# A practical guide to multi-agent AI-driven development (v2.8)

## Introduction

This is a practical guide for people and AI agents, split across three seats, who develop software together.
The basic rules come from building `cuda2metal`, a transpiler that runs CUDA code on Metal on Apple Silicon. v2 revised where the rules live, who approves what and how handoffs are written, based on problems found in that work.

The authoritative rules are `AGENTS.md` and `.tri-agent/roles/`. This guide explains the background and the reasons.

---

## 1. The team

| Role | Filled by (in the `standard` setup) | Job |
|---|---|---|
| PM | A human | Decides the requirements and the important changes |
| Tech Lead | Antigravity | Reviews designs and deliverables, and runs the process |
| Implementer | Claude Code | Implements according to the approved design and tests |
| QA / Spec Controller | Codex | Sets the boundaries of the specification before implementation and fixes them as tests |

You can freely change who fills the three seats other than the PM in `.tri-agent/team.json`. Use `team show` in the management CLI to see the actual assignment.
One service may fill several seats. Even then, use a separate session for each seat.

The QA / Spec Controller does more than check finished code. It decides what to accept and what to reject before implementation.

---

## 2. What changed since v1

| Problem in v1 | Answer in v2 |
|---|---|
| `AGENTS.md` was written for one role and clashed with the roles of the other agents | It became a constitution for everyone, and role-specific rules moved to `CLAUDE.md`, `GEMINI.md` and skills |
| The approver was sometimes "the user" and sometimes "the Tech Lead" | Two tiers: the Tech Lead approves ordinary designs, and the PM approves changes to requirements and common rules |
| Treating tests as absolute meant obeying wrong tests too | An order of precedence: requirements, Failure Matrix, tests, implementation |
| Handoff reports were sometimes not kept | A JSON Schema defines the required fields, and the CLIs can enforce it as their output format |
| Non-interactive calls printed a request for approval and exited | Design and execution became two separate calls |
| The phase written in `CLAUDE.md` went out of date | Progress moved to `docs/STATUS.md` |
| It depended on absolute links and OS-specific commands | `devctl.py` creates relative links and falls back to copies where links are unavailable |

### What changed in v2.1

In `cuda2metal`, every test passed, yet a defect remained: changing only the order of the arguments returned a wrong result. All three roles had tried only the same standard example, so they shared the same gap in the tests.

| Problem in v2 | Answer in v2.1 |
|---|---|
| Everyone tried only the standard example and missed a wrong result | Silently returning a wrong result became the worst failure, and counterexamples are tried twice: before approval and in the final verification |
| The implementer let boundaries that no test covered pass at their own discretion | Reject by default, and the work is not complete until `open_questions` are closed |
| Small fixes also required every step | Work was split into three levels: light, standard and critical |
| The Tech Lead could fix the code and then pass it | For critical work the three seats are separated, and the Tech Lead may neither implement nor fix directly |
| Completion reports tended to be optimistic | Reports must state the unverified items, the major findings that were dismissed, and the path of the original verdict |

### What changed in v2.2 and v2.3

| Problem in v2.1 | Answer |
|---|---|
| Role rules lived in service-specific files, so changing who fills a seat meant reading another role's rules | v2.2 moved the rules to `.tri-agent/roles/` and made `CLAUDE.md` and `GEMINI.md` neutral entry points |
| It assumed that you use all three services | v2.3 added `.tri-agent/team.json`, so you can choose a setup with one or two services |
| Changing a seat for personal reasons also changed the shared rules | Personal settings moved to `.local/team.local.json`, where you write only what differs |

If one service fills several seats, it tends to miss the same things. Separate sessions do not remove this weakness. For critical work, use different services where you can, and do not skip the counterexample checks.

### What changed in v2.4 and v2.5

| Problem | Answer |
|---|---|
| You could not see what an agent was doing until it finished | v2.4 added `devctl.py run` and `devctl.py watch`, which record a run and show it in another terminal |
| The CLI, rules and skills were written in Japanese, so other users had to translate them first | v2.5 made English the only built-in language. To change the output language of a project, edit its `AGENTS.md` |

### What changed in v2.8

| Problem through v2.7 | Answer in v2.8 |
|---|---|
| Routine specification details paused on PM approval, slowing down ordinary development | Consolidated PM authority into five reserved items and delegated non-silent-corruption, reversible details within agreed requirements to the Tech Lead |
| Critical phases paused repeatedly for mid-flight policy approvals | Added a one-page pre-start charter for Critical work only, paired with a fourth completion report item listing delegated decisions and how mistakes would surface |
| The boundary between Standard and Critical could feel subjective | Defined explicit two-step criteria: Step 1 Critical triggers (including few-line changes that could silently alter values) and Step 2 five required Standard conditions |
| Promoting lessons tended to be append-only, risking duplicated or conflicting rules | Updated retrospective and knowledge skills to check existing rules first, prefer in-place revision/consolidation, and keep one canonical home per rule |

---

## 3. Three work levels

| Level | Guide | Handoff |
|---|---|---|
| Light | Changes none of the behavior, the contracts or the pass criteria | A report of the diff |
| Standard | Does not trigger Step 1 and satisfies all five Standard conditions (clear criteria, compatible with existing contracts, local, reversible, no high risk) | A report of the changes and the test results |
| Critical | Step 1 new features, new or breaking public contract changes, or a risk—even in a few lines—of silently returning wrong results | The handoff JSON is required (critical only) plus a one-page pre-start charter |

**Why**: Asking for the same steps everywhere is a burden on small fixes, and the checks tend to become a formality. Spend the effort on dangerous changes.

Even a change of a few lines outside public contracts is critical if it can silently alter values or computed results. If you are unsure, choose the higher level, and judge again from the actual diff during the work and on completion. Standard and Light work omit the pre-start charter to keep momentum high.

---

## 4. Five golden rules

These rules prevent the pattern of writing code that happens to work and later collapsing under bugs nobody can explain.

### Rule 1: Approval is debugging the design in advance

For standard and critical work, the Implementer presents the chosen approach, the rejected alternatives, the open questions and the files to change before writing code, and gets the Tech Lead's approval.

**Why**: Putting the approach into words reveals contradictions before any code exists. In `cuda2metal`, this step predicted a link error caused by duplicate `metal-cpp` macros, so the design could change to a plain C++ bridge.

### Rule 2: Fix the Failure Matrix before implementation

The QA / Spec Controller lists the inputs that must succeed, the inputs to reject and the inputs accepted as known limitations, and gets the Tech Lead's approval. Each case has an ID such as `FM-001`.
Before approving, the Tech Lead also thinks up counterexamples and adds what is missing. The approved Matrix goes in `docs/specifications/` and is tracked by Git.

**Why**: AI agents sometimes fill in ambiguous points in whatever way is convenient. Setting the boundaries first prevents both overbuilding and bugs that silently accept unsupported input. With IDs, you can trace a requirement through the tests to the report.

### Rule 3: Test code is the common language between agents

Write not only the expected type of exception but also the error message and exit code in the tests. Have the Implementer read those files directly.

**Why**: Instructions in natural language are open to interpretation, but an executable specification clearly passes or fails.

Tests can be wrong too. The order of precedence is:

**Approved requirements → approved Failure Matrix → test code → implementation**

If you find a contradiction, do not loosen the test without permission. Return it to the Tech Lead.
When a major defect is found, fixing it is not enough. Close it only after adding it to the Failure Matrix and the regression tests.

### Rule 4: Split end-to-end tests into three layers

1. **Extract**: are the needed elements taken from the input correctly?
2. **Transform**: does the converted result match the specification?
3. **Smoke**: does it run to the end with the real device or external tools?

Also keep the tests that do not depend on a device (Host) and those that do (Device) in separate files.

**Why**: They run reliably in CI, and the layer that failed narrows down the cause.

### Rule 5: Be strict about Reject-First, and keep intermediate output

- End with a clear error for undefined input, even in a prototype. If you notice a gap in the specification, reject the input and record the gap as an open question.
- Save what the conversion generates along the way in `.local/`.

**Why**: Problems are detected close to where they occur, and the agents can read the generated files to investigate the cause themselves.

---

## 5. Count results correctly

| Category | Meaning | Counts as a pass? |
|---|---|---|
| `PASS` | Ran, and did what was expected | Yes |
| `FAIL` | Ran, and did something else or raised an unexpected exception | No |
| `SKIP` | Was not run, for example because of the environment | No |
| Not run | Has not been run yet | No |
| `ACCEPTED` | An approved known limitation | No |

Never report "26 of 28 PASS, 2 SKIP" as "everything passed".

Do not use the number of rework rounds as a pass criterion. If you do, finding defects becomes a disadvantage, and reviewers have a reason to hold back.

---

## 6. Two-stage orchestration

Critical work proceeds in this order.

1. **Propose**: make a read-only call that asks for a design or a Failure Matrix
2. **Approve**: the Tech Lead reviews it, and records the approval and the answers to questions in a file
3. **Execute**: allow writing, and have the work done as approved
4. **Inspect**: the Tech Lead examines the diff and runs the tests again
5. **Review independently**: a QA / Spec Controller in a new session tries at least one input per contract that the implementer has not seen

A review request contains only the requirements, the Matrix and where to find the diff. If you pass on the implementer's claims or your own expectations, the reviewer inherits the same assumptions.

Do not rely only on written instructions to limit permissions. Use the CLI options and inspect the diff after the run as well. The `orchestrate-agents` skill has the actual commands.

---

## 7. Handoffs

The handoff JSON that follows `handoff.schema.json` is required only for critical work, and is saved to `.local/handoff/<TASK_ID>-result.json`. Because the fields are fixed, a missing item can be detected by a tool. If a detailed explanation is needed, write a separate Markdown file and refer to its path from the JSON.

A report is a self-assessment. Whoever receives it checks the changed files and the test results against the real thing.

---

## 8. Use what you learn

- Record discoveries during the work with the `record-learning` skill.
- Look back on completed phases with the `phase-retrospective` skill.
- At a milestone of the project, use the `extract-knowledge` skill to extract findings that other projects can use.

Only proposals approved by the PM go into the common rules.

---

## Summary

Sharing an explanation is not enough to keep agents aligned. Set the boundaries before implementation, fix them in executable tests, and check the results against the real thing. Repeating this is what supports the quality of working together.
