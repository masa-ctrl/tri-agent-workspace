# Safety Nets, Three Pre-Approximation Questions, and Practical CLI Verification Recipes / 安全網と「近似を足す前の 3 つの質問」・長時間 CLI 運用・軽量動的実証レシピ

[English](#english) | [日本語](#日本語)

## English

- **Date**: 2027-01-02
- **Category**: tool-workflow
- **Context**: Synthesized from three-seat runs (Tech Lead / Implementer / QA) on `cuda2metal` Phase 6-3 (compiler + runtime, 6,328 tests passing, zero observed Silent Corruption).

### 1. When you add a safety net, decide what to retire

Adding a structural safety net while keeping legacy heuristics creates dual maintenance, false rejections and blind spots. Whenever a Stage 1 design introduces a stronger structural guarantee (such as delegating type checking to a real compiler or keeping matching declarations so downstream linking catches mistakes), explicitly record **what legacy approximations or guards will be removed** in the same change.

### 2. Three questions before adding an approximation

Before adding regex checks, token lookbacks or partial scope tracking to a validator or transpiler, ask:

1. **Will a downstream compiler or safety net already stop this reliably?** If so, do not add a brittle front-end approximation that invites false rejections and endless rework loops.
2. **Can a structural change remove the need to guess?** Prefer designs whose output is correct by construction (delegation, isolated prefixes, matching declarations) over heuristic pattern matching.
3. **Can widening acceptance allow an input where both source and target toolchains succeed while silently producing different values?** These Silent Corruption cases cannot rely on downstream errors and must be blocked upfront—including places where an AST or IR drops syntactic details (checking both false-negative misses and false-positive rejections).

When an independent review raises multiple boundary findings, run a short read-only consultation with the Implementer (and QA if needed) before rewriting the Matrix or returning, separating Silent Corruption defects from structural boundaries that already fail cleanly downstream.

### 3. Long-running CLI runs and rate-limit pacing

- **Claude Code `--resume` budget**: `--max-budget-usd` checks **cumulative session spend**, not only the resumed call. Set it above Stage 1 cumulative spend plus expected Stage 2 cost.
- **Host sleep and `api_retry`**: If the host sleeps during a long run, repeated `api_retry` loops can burn budget without making progress. Split multi-layer tasks into natural checkpoints that finish cleanly before sleep.
- **Explicit test ownership and tool checks**: Name which seat runs Host tests vs Device/full suites in the task file, align `--allowedTools` with the exact verification commands, and run a one-time sanity check on downstream verification tools in Stage 1.

### 4. Lightweight dynamic non-call verification on macOS (`DYLD_INSERT_LIBRARIES`)

To prove that an invalid call never invokes an expensive API (such as Metal device initialization) without hanging on debugger permissions (`lldb`), build a small temporary interpose dylib in `.local/cache/` for non-SIP test binaries:

1. Define a `__DATA,__interpose` hook that appends a line to `PROBE_LOG_PATH` before forwarding to the target symbol.
2. Run **both** the invalid input case (expect **0** log lines) and a valid control case (expect **>= 1** log line to prove the hook itself is active—a negative control).

---

## 日本語

- **日付**: 2027-01-02
- **カテゴリ**: tool-workflow
- **背景**: `cuda2metal` Phase 6-3（変換器＋ランタイム、6,328 テスト全 PASS・Silent Corruption 観測 0 件）における 3 席分離運用から抽出した汎用知見。

### 1. 安全網を張ったら「何をやめるか」を決める

新しい安全網や構造改善を導入したのに古い近似コードを残すと、二重管理・誤拒否・見逃しの温床になる。Stage 1 設計書に必ず **「やめるもの」欄** を設け、後段コンパイラへの委譲や宣言残置などの安全網と引き換えに撤去できる旧近似・旧ガードを明記する。

### 2. 近似を足す前の 3 つの質問

正規表現や原文トークン遡り、簡易スコープ探索などの近似を足す前に、次の 3 点を問う。

1. **変換器・実装が判断しなくても、後段のコンパイラや安全網で確実に止まるか？** 止まるなら、誤拒否退行と無限差し戻しループを招く不完全な再実装を前段に足さない。
2. **構造で解決してやめられる近似はないか？** 推測に頼る検査より、委譲・内部プレフィックス分離・宣言残置のように「答えが要らない出力構造」を優先する。
3. **受理拡大によって「移植元・移植先の両処理系がエラーなく成功するのに値だけが変わる入力」は生まれないか？** 後段で止まらない Silent Corruption だけは前段で塞ぐ。AST や中間表現から情報が消える箇所の「見逃し／誤拒否」両面を必ず確認する。

独立レビューで複数の境界指摘が出たときは、一括改版・差し戻しに入る前に Implementer（必要なら QA）へ短い読み取り専用相談を挟み、Silent Corruption と後段停止する構造的境界を切り分ける。

### 3. 長時間 CLI 運用とレートリミット枠のリズム

- **Claude Code `--resume` の累計予算**: `--max-budget-usd` は再開回の増分ではなく **セッション累計費用** で判定される。Stage 1 累計＋Stage 2 見込み額を上回る値を設定する。
- **スリープ中の `api_retry`**: ホスト PC がスリープに入ると `api_retry` が連続して進行せず予算を消費する。層別分割や自然な区切りで完了させる。
- **テスト実行担当の明記と事前疎通**: Host と Device/全体テストの担当をタスク書に明記し、実測コマンドを `--allowedTools` と一致させ、Stage 1 冒頭で検証道具を 1 回疎通確認する。

### 4. macOS 非 SIP バイナリ向け `DYLD_INSERT_LIBRARIES` 軽量動的実証

不正引数で重い API（Metal デバイス初期化等）を 1 回も呼んでいないことを、`lldb` の権限待ちなしで実証するには、`.local/cache/` に `__DATA,__interpose` を使う一時 dylib をコンパイルし、**不正入力で 0 回** と **正常対照で 1 回以上（フック作動の負の対照）** をセットで確認する。
