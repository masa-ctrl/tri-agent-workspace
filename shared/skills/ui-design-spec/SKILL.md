---
name: ui-design-spec
description: >
  Stage 0 UI/UX design specification skill for Web and mobile apps.
  Defines UX 5-planes, tradeoff design principles, Anti-AI-Slop rules,
  license-safe icons and fonts, WCAG 2.2 AA numerically verified 3-tier
  Design Tokens, Component State Matrix, UX writing microcopy dictionary,
  and an interactive visual prototype for early PM sign-off before Failure
  Matrix and implementation. Triggered when designing UI/UX, design systems,
  visual prototypes, or web and mobile screens, or an equivalent request in
  any language.
---

# UI Design Spec Skill (Stage 0: Pre-Implementation Visual, Language, and Quality Design)

Use this skill before starting implementation (Stage 0) on projects that include a Web or mobile user interface. Its purpose is to turn clarity, aesthetics, natural UX writing, and licensing safety into explicit, reviewable specifications rather than leaving them to subjective taste.

CLI-only or backend-only projects do not need this skill. For projects with a UI, reference this skill and `docs/specifications/design-system.md` from that project's `AGENTS.md`.

## Order of Precedence

**Approved requirements & Design System (Stage 0) → approved Failure Matrix → test code → implementation**

Fixing `docs/specifications/design-system.md` as the source of truth ensures that deviations from tokens, typography, or copy guidelines are treated as objective specification defects rather than personal preferences.

## Required Stage 0 Workflow (6 Steps)

### 1. Align on the UX 5-Planes Model
Document the scope in `docs/specifications/requirements-<phase>.md` from top to bottom before debating surface styling:
1. **Strategy**: What user friction this phase removes
2. **Scope**: Included capabilities and explicit out-of-scope boundaries
3. **Structure (OOUI)**: Primary user objects, collections, detail views, and core flows rather than an unstructured list of actions
4. **Skeleton**: Responsive layout per breakpoint (Compact `< 640px`, Medium `640–1023px`, Expanded `>= 1024px`)
5. **Surface**: Brand tone and craftsmanship direction

### 2. Define 3–5 Tradeoff Design Principles
Avoid vague platitudes such as "clean and intuitive". State concrete tradeoffs in the form **"Prefer A over B"**:
- Example: "Prefer calm whitespace and visual restraint over boxing every element in borders and badges."
- Example: "Prefer clear human language over exposing internal system terminology."

### 3. Enforce Anti-AI-Slop and License-Safety Rules
Eliminate generic AI-template artifacts and cross-platform licensing risks during design:
- **No emojis in UI chrome**: Never use emojis as navigation, button, badge, or empty-state icons. Use crisp vector icons with a consistent stroke width (preserve emojis that users type into their own content).
- **Subtract borders and heavy fills**: Avoid box-in-box card soup and loud color-fill badge clutter. Express hierarchy with whitespace, subtle surface elevation, hairline dividers, and translucent bars where appropriate.
- **Clear typographic hierarchy**: Establish unmistakable contrast across display titles, body text (generous line-height `1.65–1.8` for comfortable reading, minimum text size `12sp/12px`), and metadata.
- **License and IP safety**:
  - Do not redistribute OS-restricted icon assets (such as Apple SF Symbols artwork) onto other platforms (Web / Android). Use MIT / Apache 2.0 icon sets (e.g., Material Icons) or original vector drawings.
  - Use platform system fonts or open-licensed fonts (such as SIL OFL); never bundle restricted OS fonts.
  - Keep naming, color palette, symbols, and copy distinct so the product is never mistaken for another vendor's official app or site.

### 4. Specify 3-Tier Design Tokens and Numerically Verify WCAG 2.2 AA
- Organize tokens as `Primitive → Semantic → Component` and forbid raw color literals inside screens.
- For both Light and Dark themes, run a script to verify **unrounded WCAG 2.2 AA contrast ratios (`>= 4.5:1` for normal text)** across **every actual foreground-on-background pair**, including default surfaces, sidebars, subtle fills, selected rows, pressed overlays, and text-selection highlights. Record the verified ratios in `design-system.md`.
- Fix the spacing scale (`4 / 8pt` grid), corner radii, motion durations/curves (respecting `prefers-reduced-motion` / `disableAnimations`), and minimum tap target size (`48×48dp` recommended across platforms; minimum `44×44px` on Web).

### 5. Define Component State Matrix and UX Writing Dictionary
- **Component State Matrix (9 states)**: Specify `default`, `hover`, `focus-visible`, `active`, `disabled`, `loading`, `empty`, `error`, and `selected` for all interactive components.
- **UX Writing (Clear, Concise, Human)**:
  - Never expose internal implementation terms (`JSON`, `schema`, `validation`, `Exception`, `Silent Corruption`, `null`, etc.) in UI chrome or user-facing alerts.
  - Write error messages in three short parts: **what happened → reassurance (data safety) → clear next step**.
  - Use concrete action verbs on buttons and check line wrapping at narrow mobile widths (`375px`) to prevent awkward orphan breaks.
  - Record approved strings for empty states, zero-search results, validation prompts, save failures, corruption recovery, Undo toasts, and placeholders in `design-system.md`.

### 6. Early Visual Sign-Off (PM Gate)
Before writing the Failure Matrix or production code, present an **interactive lightweight prototype** (supporting desktop/mobile width toggle, Light/Dark toggle, and Normal/Empty/Stress/Error state previews) so the PM can verify visual tone, microcopy, and flows early. Resolve any visual or tonal mismatch before proceeding.

## Deliverable Checklist

- [ ] `docs/specifications/requirements-<phase>.md` (UX 5-planes, scope, proposed external dependencies)
- [ ] `docs/specifications/design-system.md` (tradeoff principles, Anti-AI-Slop & license rules, WCAG-verified tokens, Component State Matrix, UX writing dictionary)
- [ ] Interactive visual prototype reviewed by the PM
- [ ] Explicit PM approval of design direction, external dependencies, and phase start
