---
name: ui-quality-qa
description: >
  UI/UX quality extension for Failure Matrix and 2-tier Visual QA (automated
  structural/numerical checks plus real screenshot visual review) for Web and
  mobile apps. Use alongside failure-matrix and qa-spec-controller when a
  project includes a UI. Triggered when planning UI tests, checking
  accessibility/WCAG, running Visual QA, or reviewing Web or mobile UI
  implementations, or an equivalent request in any language.
---

# UI Quality QA Skill (UI Failure Matrix Extension & 2-Tier Visual QA)

Use this skill as an add-on to `failure-matrix` and `qa-spec-controller` whenever a project includes a Web or mobile user interface.

All core rules remain unchanged: unique `FM-xxx` IDs, Reject-First boundaries, strict 5-state reporting (`PASS`, `FAIL`, `SKIP`, `NOT RUN`, `ACCEPTED`), test immutability, and fresh-session independent reviews.

## A. Five UI Failure Matrix Axes

In addition to core data, persistence, and boundary cases, include these five UI axes in the Failure Matrix. For large multi-platform projects, you may split core and platform UI matrices into separate files while tracking them under the same `FM-xxx` ID scheme.

| Axis | Required Verification Coverage |
|---|---|
| **1. State coverage** | `Initial`, `Loading`, `Empty (first run)`, `Empty (no search matches)`, `Normal`, `Stress (very long text, unbreakable URLs, max tags, large lists)`, `Error (save failure, corrupted storage)`, `Offline` |
| **2. Responsive & environment** | Narrow mobile (`360–375px`), breakpoint boundaries (`639/640`, `1023/1024`), tablet (`768px`), desktop (`1280px`), Light / Dark themes, `200%` text scaling (zero overflow, clipping, or overlap), and reduced motion (`disableAnimations` / `prefers-reduced-motion`) |
| **3. Accessibility (WCAG 2.2 AA)** | Unrounded contrast ratio `>= 4.5:1` across all real foreground/background combinations (including selected, pressed, text-selection highlight, and translucent composites), tap targets `>= 48×48dp` (Web minimum `44×44px`), no color-only meaning, complete keyboard workflow with visible `focus-visible` indicator, and meaningful `Semantics` / ARIA roles and labels |
| **4. Interaction faults & Nielsen heuristics** | Double-submission prevention, blank-input rejection, newline-paste preservation/rejection (no silent mutation), Undo non-interference with concurrent failure notices, visible and one-action resettable filters, and original data protection on storage corruption |
| **5. Microcopy, Anti-AI-Slop & license safety** | Exact alignment with the `design-system.md` microcopy dictionary, zero leakage of technical terms (`JSON`, `Exception`, `schema`, `validation`, etc.) in UI chrome (while preserving user-entered text), zero emoji chrome, Semantic Token usage (no raw color literals), and zero unapproved dependencies or OS-restricted assets |

## B. Two-Tier Visual QA (Automated Structural Checks + Direct Image Inspection)

Never approve UI work from code diffs or unit tests alone. Always verify in two tiers:

### Tier 1: Automated Structural & Numerical Checks (Reject-First)
1. **Host contract suite**: Widget/component tests, layout overflow checks (including `200%` text scale), Semantics/ARIA assertions, static dependency/token audits, and unrounded contrast calculations.
2. **Real runtime & browser parity**:
   - Host runtimes (Dart VM, Node, jsdom) differ from real browsers (Chrome) in numeric representation (e.g. JS `1.0 === 1`), `localStorage` decoding behavior, keyboard events, and font rendering.
   - For Web targets, run critical browser-sensitive checks on a real browser runtime (e.g., `flutter test --platform chrome`, Playwright + `axe-core`, or Chrome DevTools accessibility and LCP audits).

### Tier 2: Real Screenshot Capture & Agent Visual Inspection
Save captured real-environment screenshots under `.local/visual-qa/` (`web/`, `android/`, `ios/`, etc.) and inspect the actual PNG files directly:

- **Six visual inspection criteria**:
  1. Zero overlap, clipping, horizontal overflow, or Safe Area collisions
  2. Balanced whitespace rhythm and clear typographic hierarchy
  3. Natural line wrapping (catch awkward orphan wraps such as a few trailing characters dangling on a second line)
  4. Fidelity to `design-system.md` tokens, radii, hairlines, and translucent surfaces
  5. Absence of AI-template artifacts (emoji chrome, excessive borders, loud badge clutter, visual crowding)
  6. Immediate discoverability of primary flows (create, search, edit, Undo, recovery)

Do not treat host test renders using fallback fonts as proof of real-device visual quality. Watch out for headless browser minimum-window-width cropping when capturing narrow mobile viewports; use mobile emulation or an actual emulator/simulator.

## C. Rejection Criteria and Convergence Boundaries

| Verdict | Criteria |
|---|---|
| **Reject (Blocking)** | Data corruption or Silent Corruption, layout overflow/clipping/overlap, unrounded contrast `< 4.5:1`, tap-target or Semantics violations, missing component states, Anti-AI-Slop / license / microcopy violations, or out-of-scope file edits |
| **Optional suggestion (Non-blocking)** | Minor stylistic preferences within approved tokens and specifications |
| **PM decision / Phase deferral** | Respect representative fault-injection stopping boundaries defined in the Failure Matrix. If late-round reviews surface extreme edge cases with zero data-corruption risk (such as standard `toLowerCase()` Unicode full case-folding limits), report facts and impact clearly so the Tech Lead and PM can decide whether to fix now or defer to the next phase instead of looping indefinitely |

## D. Handoff for PM Final Acceptance

Include representative real-screen screenshot paths from `.local/visual-qa/`, an explicit list of any unverified target environments, and the raw QA verdict path in the completion report so the PM can perform final hands-on experiential acceptance.
