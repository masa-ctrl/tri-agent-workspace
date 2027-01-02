---
name: phase-retrospective
description: >
  Tech Lead only. Conduct a phase retrospective with all agents after completing a development phase.
  Triggered when the Tech Lead is asked "run a retrospective", "phase retrospective",
  "look back on this phase", or an equivalent request in any language.
  Implementer and QA must not start this process;
  when asked for their own reflection, they only write their own report.
---

# Phase Retrospective Skill

This skill defines how the Tech Lead starts a retrospective with all agents when a phase is complete,
and submits improvement proposals to the PM (a human).

## Who can run it

**Only the Tech Lead** starts and leads this process.

If you are asked for a retrospective as the Implementer or the QA / Spec Controller, do not follow the steps below.
Save your own reflections in `docs/retrospectives/<phase_name>/`, report the path to the Tech Lead and finish.

---

## Step 1: The Tech Lead's own reflections

First, the Tech Lead (you) writes down reflections on this phase.
The format is free, but include these points:

- What you tried in this phase, and what worked well
- What was difficult or inefficient
- What you noticed about how the agents worked together
- Suggestions for the next phase

**Always attach** these reflections when you ask each agent for a retrospective in Step 2.
They let each agent understand the whole context and reflect more deeply.

---

## Step 2: Asking each agent for a retrospective

Follow the template below to write a
**retrospective request prompt** for each agent (Implementer / QA). To call them from the CLI, follow the `orchestrate-agents` skill.

```text
[Retrospective request]

The phase "<phase name>" is complete.
Your role is <implementer | qa-spec-controller>.
These are my reflections as the Tech Lead:

---
<the Tech Lead's reflections from Step 1>
---

With these in mind, please look back on this phase from your own point of view.

Points to consider (the format and depth are up to you):
- What you tried, and what worked well
- What was difficult or inefficient
- What you felt about working with the other agents
- Suggestions and ideas for improving the next phase

Please save the result in `docs/retrospectives/<phase_name>/<file_name>`, in any format.
```

> **Important**: Do not fix the format. Leaving it to each agent
> brings out valuable insights that do not fit a template.

---

## Step 3: Combining the results and writing improvement proposals

When every agent's retrospective is in, the Tech Lead does the following:

1. **Read the retrospectives of all agents**
2. **Read the retrospectives and improvement proposals of earlier phases**
3. **Extract the common problems and suggestions, and count how often the same problem occurred**
4. **Write an improvement proposal**

### Promotion and revision rule

If problems with the same cause occur **three or more times in total**, across phases or projects, do not stop at handling each one. Propose promoting the lesson to a permanent rule or revising an existing rule.

| Nature of the problem | Promote or revise in |
|---|---|
| Concerns only this project | The project's `AGENTS.md` |
| Can also happen in other projects | `<WORKSPACE_ROOT>/.devconfig/templates/` |
| Concerns a specific work procedure | `<WORKSPACE_ROOT>/shared/skills/` |
| Can be detected mechanically | A test, or a check in `devctl.py doctor` |

- **Check existing rules and prefer in-place revision**: Before promoting, check existing rules, skills and contract tests, and prefer editing, merging or pruning existing text over appending. Add new text only for an independent contract, and include how to resolve any conflict.
- **One rule, one canonical home**: Do not duplicate the same rule across multiple files. Point other files to the canonical home, duplicating only when a role does not read the canonical file.
- **Triage pending drafts**: During Step 3, review unresolved drafts in `<WORKSPACE_ROOT>/shared/knowledge/drafts/` and propose adopt, merge, defer (with a revisit condition) or retire to the PM.
- In the proposal, give the phases where it occurred and the record files as evidence.
- Consider mechanical detection before a written rule.
- You may propose promoting a problem that occurred fewer than three times if its impact is severe. In that case, write the reason.

`<WORKSPACE_ROOT>` is the parent directory that contains `.devconfig/`.

### Improvement proposal

Save it to `docs/retrospectives/<phase_name>/improvement-proposal.md` with this structure:

```markdown
# Improvement proposal for the phase "<phase name>"

## Summary of the retrospectives
The main insights taken from each agent's retrospective.

## Improvement proposals
### Proposal 1: <title>
- **Background**: why this improvement is needed
- **Occurrences**: the total count, and the record files that support it
- **Promotion**: not applicable, or where to promote or revise it
- **Change**: before -> after checked against existing text (including edits, merges or pruning); if purely additive, add one line explaining why it cannot be merged into an existing rule
- **Expected effect**: what the improvement makes better

### Proposal 2: ...
(any number of proposals)

## Notes for the next phase
Points to keep in mind in the next phase.
```

---

## Step 4: Submitting to the PM and waiting for approval

**⚠️ CRITICAL: Never carry out an improvement proposal without the approval of the PM (a human).**

After writing the improvement proposal:
1. Report the file path to the PM
2. The PM reads it and decides to approve, revise or reject
3. Carry out only the proposals that the PM approved

This prevents the rulebook and the documents from being changed without permission.

---

## Where the results are saved

```text
docs/retrospectives/
└── <phase_name>/
    ├── tech-lead.md            # The Tech Lead's retrospective
    ├── implementer.md          # The Implementer's retrospective
    ├── qa-spec-controller.md   # The QA / Spec Controller's retrospective
    └── improvement-proposal.md # The combined improvement proposal (needs PM approval)
```

## Key principles

- **The format is free**: let each agent reflect in the way that suits it best
- **Share the Tech Lead's reflections first**: give the whole context before asking
- **Improvements stop at proposals**: make no change without PM approval
- **Language**: write every retrospective in English unless the project's `AGENTS.md` specifies another language
