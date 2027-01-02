---
name: record-learning
description: >
  Record a learning or insight from the current work session.
  Triggered by phrases like "record this learning", "save this insight",
  or an equivalent request in any language.
---

# Record Learning Skill

When the user asks to record a learning, follow these steps.

`<WORKSPACE_ROOT>` is the nearest parent directory that contains `.devconfig/`.
Resolve it before writing. Do not assume a fixed location such as a home directory.

## 1. Determine the category

Ask yourself: is this learning **project-specific** or **tool/workflow knowledge**?

- **Project-specific** (domain knowledge, architecture decisions, language-specific tips)
  → Save to `docs/learning-notes/` in the project
- **Tool/workflow** (AI agent usage tips, prompt patterns, workflow discoveries)
  → Save a draft to `<WORKSPACE_ROOT>/shared/knowledge/drafts/`

If no `<WORKSPACE_ROOT>` exists, for example in a standalone clone, save to `docs/learning-notes/` and tell the user.

## 2. Create the entry

Use this format for the filename: `YYYY-MM-DD-<short-slug>.md`

Use this template for the content:

```markdown
# <Title>

- **Date**: YYYY-MM-DD
- **Category**: <tool-workflow | domain | architecture | build | other>
- **Context**: <What were you doing when you discovered this?>

## Learning

<The key insight>

## Details

<Supporting details, code examples, links to docs>

## Action Items

<How should this affect future work?>
```

## 3. Update the index

- **Project-specific**: append one line to `docs/learning-notes/INDEX.md`
  `- [YYYY-MM-DD: <Title>](./<filename>.md)`
- **Tool/workflow**: do not update the shared index yet. A draft is only a proposal.

## 4. Ask for review of shared drafts

For a tool/workflow draft, report the file path and ask the PM (human) to review it.
Only after the PM approves:

1. Integrate any rule or procedure changes into the canonical templates or skills (do not duplicate rules in knowledge entries)
2. If the entry retains rationale, evidence or concrete recipes, move the file from `drafts/` to `<WORKSPACE_ROOT>/shared/knowledge/` and add one line under the appropriate section of `<WORKSPACE_ROOT>/shared/knowledge/INDEX.md`

## 5. Suggest follow-up actions

After recording, suggest if the learning should trigger:

- An update to `AGENTS.md`, `CLAUDE.md`, or `GEMINI.md`
- An update to project documentation
- A new test case or Failure Matrix entry

Suggest only. Do not change rules or templates without approval.

## Important

- Write entries in English unless the project's `AGENTS.md` specifies another language
- Keep entries concise
- Include concrete code examples when applicable
- Never overwrite existing dated learning-log entries (this applies only to dated logs, not to updating rules or skills; if a learning overlaps or refines an existing entry, propose an addendum or rule revision)
- Never include credentials, personal data, or user-specific absolute paths
