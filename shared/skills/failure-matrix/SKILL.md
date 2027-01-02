---
name: failure-matrix
description: >
  Define a Failure Matrix before implementation or testing begins.
  Use when the user asks for test strategy, validation scope, reject-first boundaries,
  approval-ready QA planning, or phrases like "Failure Matrix", "test strategy",
  "how much should we tolerate", "what should we reject", "propose an approach before approval",
  or an equivalent request in any language.
---

# Failure Matrix Skill

Use this skill when you must define verification boundaries before code or tests are written.

## Goal

Turn ambiguous expectations into an approval-ready matrix that fixes:

- what must pass
- what must fail
- what is accepted as a limitation
- what depends on environment

The matrix is not a summary. Once the Tech Lead approves it, it is the contract that tests implement.

Order of authority:

**approved requirements → approved Failure Matrix → test code → implementation**

## When to use it

Use this skill when:

- a new phase or feature starts
- the user asks for a test strategy first
- you need approval before implementation
- the system is vulnerable to silent-pass behavior
- you need to split Host-only and Device-backed coverage

## Required output structure

Present the matrix before implementation. Include, at minimum:

1. Scope
   - what is in scope for this phase
   - what is explicitly out of scope
2. Success path
   - inputs and behaviors that must work now
3. Reject path
   - malformed input
   - unsupported features
   - ambiguous input that must fail defensively
4. Accepted limitations
   - known gaps that are intentionally tolerated this phase
5. Environment-dependent cases
   - what runs in Host-only environments
   - what requires real devices, external tools, or specific OS/runtime support
6. Primary verification layer & minimal representative set (one-line mapping table)
   - Map each contract group to its primary verification layer (e.g. Extract / Transform / Runtime / Device Smoke), minimal representative input set, and stopping boundary in a compact table
   - **Do not** mechanically expand a Cartesian product of all inputs x all layers
7. Negative controls for core contracts
   - For each core contract where a broken implementation could still produce a superficial PASS, record three items:
     1. **Example that still passes a wrong implementation** (e.g. total thread count matches even when grid/block axes are swapped)
     2. **Observable value that exposes the difference** (e.g. per-thread component multiset, IR diff, or `sizeof`/comparison output)
     3. **What this layer cannot see** (e.g. Host-only cannot prove real device execution; a passing device run cannot prove synchronization completeness)
8. Planned artifacts
   - test file paths
   - the tracked path for the approved matrix
   - result/report file paths when needed

## Case format

Give every case a unique, trackable ID.

| ID | Category | Scenario / Input | Expected behavior and channel | Test |
|---|---|---|---|---|
| `FM-001` | Success | valid minimal input | exit code 0, output file created | `test_minimal_input` |
| `FM-002` | Reject | unknown option | exit code 2, message on stderr, nothing written | `test_unknown_option` |
| `FM-003` | Accepted | input larger than 1 GB | not supported this phase, documented | none |

ID rules:

- Use `FM-` plus a three-digit number.
- Never renumber or reuse an ID. Mark a removed case as withdrawn.
- Refer to the same ID in tests, reviews, defect reports, and handoffs.
- Record the matrix version so a handoff can state which version it followed.

## Required design rules

- Prefer Reject-First over permissive behavior
- Separate Host-only and Device-backed tests physically when environment risk is real
- For E2E, prefer layered tests such as Extract / Transform / Smoke
- Make failure channels explicit
  - exception
  - return code
  - stderr
- For reject cases, also state what must remain unchanged, such as existing files
- When defining fault-injection or synthetic/adversarial input mutations, pair each class with (a) the concrete misimplementation it guards against and (b) its stopping boundary so independent re-reviews do not drift into unbounded mutation loops
- **Self-check mandatory rules vs. recommended examples**: Before submitting or approving the matrix, check every recommended example against every mandatory rule one by one. Separate observable safety invariants from specific implementation mechanisms
- **Check inputs where both toolchains succeed with different values**: Whenever widening acceptance, explicitly ask whether any input can succeed on both source and target toolchains while silently producing different values (including places where an AST or IR drops information, checking both false-negative misses and false-positive rejections)

## Reporting results

Keep these states separate. Only `PASS` counts as passing.

| State | Meaning |
|---|---|
| `PASS` | executed and matched the expectation |
| `FAIL` | executed and did not match, or raised an unexpected error |
| `SKIP` | not executed because the environment cannot support it, with a reason |
| `NOT RUN` | not executed yet |
| `ACCEPTED` | known limitation approved for this phase |

- Never use `SKIP` to hide a defect or a missing implementation.
- `ACCEPTED` needs approval. The Tech Lead approves ordinary limitations within delegated authority (not Silent Corruption, irreversible, or changing agreed requirements). The PM approves changes to requirements, major known limitations, and acceptance of premises or scope where errors cannot be detected.
- Do not blur accepted limitations and blocking defects.

## Recommended wording

Use concrete language such as:

- "cases that must succeed in this phase"
- "cases that must explicitly fail in this phase"
- "cases to record as known limitations"

## Closing defects

A major defect must not be closed by a fix alone. Before closing it, you must add the case to the Failure Matrix and add a regression test that fails without the fix.

## Deliverable rule

Before approving, the Tech Lead independently adds counterexamples that the draft missed.
Save the approved matrix itself as a Git-tracked file under `docs/specifications/`. Do not leave the only copy in `.local/`.

After approval, ensure the resulting tests can be read as Spec by the implementer.
If a test contradicts the matrix, fix the contradiction through the Tech Lead. Do not silently change either side.
