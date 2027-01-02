---
name: extract-knowledge
description: >
  Extract reusable knowledge from a whole project when it is completed or reaches a milestone,
  and save it as a draft for PM review.
  Triggered by phrases like "extract knowledge", "summarize what we learned from this project",
  or an equivalent request in any language.
  For a single insight during work, use record-learning instead.
---

# Extract Knowledge Skill

Look back over a whole project, generalize the findings that other projects can also use, and write them up as a draft for review.

Write the draft in English unless the project's `AGENTS.md` specifies another language.

## 1. Decide where to save

Take the nearest parent directory that contains `.devconfig/` as `<WORKSPACE_ROOT>`, and save to this file.

```text
<WORKSPACE_ROOT>/shared/knowledge/drafts/YYYY-MM-DD-<project>-draft.md
```

- `<project>` is the directory name of the project, and the date is the day you run this.
- If a file with the same name exists, do not overwrite it. Add a number, as in `-draft-2.md`.
- If you cannot find `<WORKSPACE_ROOT>`, do not save on a guess. Ask the PM where to save.

## 2. Gather evidence

Do not rely on memory alone. Read these records, and skip any that do not exist.

- `docs/STATUS.md`
- `docs/retrospectives/` and `docs/learning-notes/`
- The handoff reports in `.local/handoff/`
- The Failure Matrix and the tests
- The Git history (especially fixes after rework, and repeated fixes in the same place)

## 3. Generalize and select

Keep only the findings that meet all of these conditions.

- Useful in another language, framework or field
- Based on an actual success or failure
- Makes the next action concrete
- Checked against existing rules, skills and contract tests (prefer editing, merging or pruning existing text over appending, and state how to resolve any conflict)

Do not put project-specific variable names or product names in a rule. Use them only where the explanation of the evidence needs them.
Do not write credentials, personal information, customer information or absolute paths of a personal environment.

If no finding qualifies, do not force one. Report "none".

## 4. Write the draft

```markdown
# Knowledge extracted from <project name> (draft)

- **Date**: YYYY-MM-DD
- **Project**: <project name>
- **Status**: Awaiting PM review

## What worked well
Ways of giving instructions and orders of development that worked, with the evidence.

## Anti-patterns and countermeasures
What to avoid when agents work together, and which constraints were effective.

## Proposed changes to the common rules

### Proposal 1: <title>
- **Evidence**: <what happened, with the paths of the records you used>
- **Where it goes**: <template, skill or check>
- **Proposed change (replace, merge or delete)**:
  <before -> after checked against existing text; if purely additive, add one line explaining why it cannot be merged>
- **Side effects**: <situations where this rule does not fit>
```

## 5. Ask for PM review

Report the path of the draft and the main points of the proposals to the PM (a human), and ask for a decision on each proposal: approve, revise or reject.

**Do not change `.devconfig/templates/` or `shared/skills/` until the PM approves.**
After approval, apply only the accepted proposals. Integrate the rule body into the canonical templates or skills rather than duplicating it, and move the entry to `shared/knowledge/` with a line in `INDEX.md` only when retaining evidence, examples or reusable recipes.
