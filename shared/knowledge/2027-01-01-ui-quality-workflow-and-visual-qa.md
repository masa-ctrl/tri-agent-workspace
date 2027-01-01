# UI/UX Quality in a Three-Seat Workflow and Two-Tier Visual QA / UI/UX 品質を組み込んだ 3 席分離開発と 2 階建て Visual QA の実証知見

[English](#english) | [日本語](#日本語)

## English

- **Date**: 2027-01-01
- **Category**: tool-workflow
- **Context**: Validated across Phase 1 of `dev-spark`, a cross-platform Flutter quick-capture notes app (Web / Android / iOS), built using three separated seats (Tech Lead: Antigravity, Implementer: Claude Code, QA / Spec Controller: Codex).

### Learning

Keeping the core three-seat workflow and Failure Matrix untouched while attaching two optional UI skills (`ui-design-spec` and `ui-quality-qa`) keeps CLI/backend projects lightweight and raises UI/UX quality dramatically. Three practices proved especially effective:

1. **Stage 0 interactive prototypes with Anti-AI-Slop and UX writing rules** catch tonal issues before code exists.
2. **Two-tier Visual QA (numerical/structural tests + direct screenshot inspection)** catches complementary classes of defects that neither method catches alone.
3. **Pairing Host tests with real browser/emulator execution** exposes runtime-only Silent Corruption bugs invisible on a Host VM.

### Details

1. **Preventing rework through a Stage 0 interactive prototype**
   - Reviewing an interactive HTML prototype with the PM before writing application code surfaced subtle "AI-generated UI" artifacts (emoji chrome, heavy card borders, technical wording such as `JSON` and `Silent Corruption` leaking into user alerts).
   - Codifying those lessons into `docs/specifications/design-system.md` (tradeoff principles, Anti-AI-Slop rules, license-safe icons/fonts, numerically verified WCAG 2.2 AA tokens, and a microcopy dictionary) led to clean first-pass visuals on both Chrome Web and Android.

2. **Complementarity of numerical checks and visual inspection**
   - Automated numerical checks by independent QA caught subtle WCAG 2.2 AA contrast failures invisible to casual viewing (such as `4.44:1` / `4.06:1` on pressed selected rows and `3.49–4.45:1` under text-selection highlights).
   - Direct agent inspection of real Chrome and Android screenshots caught typographic defects that pass every unit test (such as an awkward orphan line wrap in an empty-state subtitle).

3. **Host VM vs. real browser/device gaps**
   - Reading the real `shared_preferences_web` implementation during Stage 1 design review revealed that JSON decode failures silently returned `null` on Web, risking silent overwrite of corrupted user data.
   - Running regression tests on Chrome (`flutter test --platform chrome`) exposed that `schemaVersion: 1.0` and `1e0` passed on Dart VM rejection tests yet were accepted on JavaScript runtimes until a raw JSON source scanner was introduced.

4. **Isolated toolchains under `shared-tools/`**
   - Placing Flutter SDK, Temurin JDK 17, Android SDK/AVD, and caches (`PUB_CACHE`, `ANDROID_USER_HOME`, `ANDROID_AVD_HOME`, `GRADLE_USER_HOME`, `XDG_CONFIG_HOME`) under `shared-tools/` via a portable `env.sh` kept the host OS clean while supporting full Web and Android builds and emulator verification.

### Action Items

- Add `ui-design-spec` and `ui-quality-qa` to `shared/skills/` as optional UI skills synced alongside the six core skills.
- For UI projects, reference `ui-design-spec`, `ui-quality-qa`, and `docs/specifications/design-system.md` in the project's `AGENTS.md`.
- Maintain explicit stopping boundaries in independent reviews so late-round non-corrupting edge cases are triaged by the Tech Lead and PM rather than triggering unbounded rework loops.

---

## 日本語

- **Date**: 2027-01-01
- **Category**: tool-workflow
- **Context**: Flutter（Web / Android / iOS）向けクイックメモアプリ `dev-spark` の Phase 1 開発において、3 席分離（Tech Lead: Antigravity / Implementer: Claude Code / QA: Codex）へ UI/UX・アクセシビリティ・デザイン・マイクロコピー品質を組み込み、Stage 0〜R3 まで実地検証した。

### 知見

コアの 3 席分離・Failure Matrix は変えず、UI 固有の設計と検証だけを 2 つのオプションスキル（`ui-design-spec` / `ui-quality-qa`）として外付けする構成が極めて有効だった。特に次の 3 点が品質を大きく引き上げた。

1. **Stage 0 触れるプロトタイプ＋Anti-AI-Slop／UX ライティング規約**により、実装前に AI テンプレ臭や硬い表現を潰せる。
2. **数値・構造チェック＋実画面目視の 2 階建て Visual QA**により、どちらか片方では見落とす欠陥を相互補完できる。
3. **Host テストと実ブラウザ／エミュレータ検証の併用**により、Host VM 上では再現しない実環境固有の Silent Corruption を検出できる。

### 詳細

1. **Stage 0 の触れるプロトタイプによる早期手戻り防止**
   - コードを書く前にインタラクティブ HTML プロトタイプを PM に確認してもらったことで、絵文字アイコン・過密な枠線・システム用語（`JSON` / `Silent Corruption` 等）の露出といった AI テンプレ臭を事前に言語化・排除できた。
   - これを `docs/specifications/design-system.md`（トレードオフ原則・Anti-AI-Slop・ライセンス安全・WCAG 2.2 AA 数値検証済みトークン・マイクロコピー辞書）へ固定したことで、本実装は初回から Web・Android 実機ともに高い視覚品質を達成した。

2. **「数値コントラスト計算」と「実画面目視」の相補効果**
   - 独立 QA の数値検査は、目視では気づきにくい「選択行の押下中合成背景（`4.44:1` / `4.06:1`）」や「テキスト選択ハイライト合成背景（`3.49〜4.45:1`）」の WCAG 2.2 AA 違反を的確に検出した。
   - 一方、実画面スクリーンショットの直接目視は、自動テストでは一切検知できない「空状態案内文の 2 行目に数文字だけ孤立する日本語改行バランス」を検出し改善できた。

3. **Host（Dart VM）と実環境（Chrome / Android AVD）の挙動差**
   - Stage 1 設計提案時に Implementer が `shared_preferences_web` の実装を確認したことで、Web で JSON 復号失敗が黙って `null` になり破損データを上書きするリスクを実装前に発見できた。
   - さらに QA が `flutter test --platform chrome` を併用したことで、Dart VM では拒否される `schemaVersion: 1.0` / `1e0` が JS 数値型により Web で受理される欠陥を実測検出し、生 JSON スキャナによるプラットフォーム非依存の修正へ繋げられた。

4. **`shared-tools/` による環境非汚染ツールチェーン**
   - Flutter SDK・Temurin JDK 17・Android SDK / AVD および各種キャッシュを `shared-tools/` 配下へ `env.sh` 経由で隔離でき、ホスト環境を汚さずに Web / Android 実機ビルドと AVD 検証を実施できた。

### アクション

- `ui-design-spec` と `ui-quality-qa` をオプションの共有スキルとして `shared/skills/` に追加し、既存の 6 コアスキルと合わせて同期する。
- UI を含むプロジェクトでは、そのプロジェクトの `AGENTS.md` から `ui-design-spec`・`ui-quality-qa`・`docs/specifications/design-system.md` を参照する運用とする。
- 独立レビュー終盤で原本破壊を伴わない極端なエッジケースが出た場合は、代表終了境界と実害トリアージに基づき Tech Lead・PM が次期課題へ切り出す運用を徹底する。
