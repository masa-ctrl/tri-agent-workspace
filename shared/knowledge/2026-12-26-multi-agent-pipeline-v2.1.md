# Multi-agent development pipeline v2.1

[English](#english) | [日本語](#日本語)

## English

- **Date**: 2026-12-26
- **Category**: tool-workflow
- **Context**: Problems found while running v2 and reviewing [`cuda2metal`](https://github.com/masa-ctrl/cuda2metal). The three agents critiqued each other's proposals, and the PM decided what to adopt. This article records the outcome.

### What happened

Every test in `cuda2metal` passed. Trying input that differed from the standard example then exposed these defects:

| Input or situation | What happened |
|---|---|
| Arguments ordered as `(A, B, n, C)` | Metal buffer indices collided |
| Zero kernel launches | Crashed with an unexplained `IndexError` |
| A `float` scalar | Silently truncated to an integer instead of raising an error |
| A negative `int` | Cast to unsigned and slipped past the bounds check. An existing test had recorded that output as correct |
| `metalDispatch` fails | Returned without reporting anything |

The specification had required buffer indices to follow argument order from the start. The defect was still missed because all three agents approved the work after trying the single example `A, B, C, n`.

**What was missing was not a rule, but a step that tries input different from the standard example.**

### Seven principles

#### 1. Sort work into three levels

Work is light, standard or critical. Take the higher of two judgments: a mechanical lower bound from what changes, and the impact of a failure. Anything that could silently return a wrong result is critical, however few lines it touches. Re-evaluate the level from the actual diff during the work and at completion.

#### 2. Keep the three seats apart

For critical work, the Tech Lead, the Implementer and the QA / Spec Controller are different agents. Whoever built something does not approve it. The Tech Lead does not fix rejected code personally, because then nobody would be left to review it.

A review request contains only the requirements, the Failure Matrix and the location of the diff. The implementer's claims and the Tech Lead's expectations are withheld, because they bias the reviewer.

#### 3. Try counterexamples twice

Before approving the Failure Matrix, the Tech Lead adds counterexamples that the matrix is missing. During final verification, QA tries at least one input per contract that the implementer has never seen.

#### 4. Reject gaps by default

A boundary that neither the specification nor the tests cover is not left to the implementer's discretion. It stops with an explicit error and is recorded in `open_questions`. The work is not complete until the question is answered.

#### 5. Sort disagreements and report transparently

Technical disagreements that an experiment can settle are resolved between the agents. Questions of policy or trade-offs go to the PM with a recommendation.

Every completion report states:

- what was not verified
- which major objections the Tech Lead overruled, and why
- where to find the reviewer's original verdict

#### 6. Turn defects into assets

A major defect is not closed by a fix alone. It is added to the Failure Matrix and the regression tests, and closed only after the test is shown to fail before the fix and pass after it.

#### 7. Keep the machinery small

Fix only what actually caused trouble. A dedicated ADR template and an anonymous three-agent design competition were considered and dropped.

### Rejected idea: at most one rejection as a pass criterion

The more defects a reviewer found, the closer the work would come to failing. That gives agents a reason to hold back findings and questions, so the idea was withdrawn. The number of rejections, the time and the cost are tracked as measures of efficiency, never as pass criteria.

### Observed tendencies and safeguards

These were observed in this project and are not general judgments about the products.

| Seat | Observed tendency | Safeguard |
|---|---|---|
| Implementer (Claude Code) | Treats gaps in the tests as discretion and moves on | Approved tests may not be changed. Gaps are rejected and left in `open_questions` |
| QA / Spec Controller (Codex) | Sharp perspective, but the first test set can miss cases | The Tech Lead independently adds counterexamples before approval |
| Tech Lead (Antigravity) | Tends to sum up optimistically when every test passes | Direct fixes are forbidden. Unverified items and overruled objections must be reported |

### Results

The process was applied in Phase 5 of `cuda2metal`. The defects in the table above were fixed, and multiple scalar arguments and `float` became officially supported.

Even after every test passed, independent reviews found new counterexamples involving unusual whitespace characters, variants of synchronization instructions and output path handling. Principles 3 and 6 were necessary to fill the gaps in the first matrix.

### Next time

- When every test passes, first ask: "Did we try input that differs from the standard example in order, type, sign and count?"
- Question the expected values in existing tests too. They may have locked in wrong behavior.
- For the concrete procedures, see the [`orchestrate-agents`](../skills/orchestrate-agents/SKILL.md), [`failure-matrix`](../skills/failure-matrix/SKILL.md) and [`qa-spec-controller`](../skills/qa-spec-controller/SKILL.md) skills.

---

## 日本語

- **日付**: 2026-12-26
- **カテゴリ**: tool-workflow
- **背景**: v2 の運用と [`cuda2metal`](https://github.com/masa-ctrl/cuda2metal) のレビューで見つかった問題について、3体のエージェントが互いの案を批判し合い、PM が採否を決めた。その結論をまとめる。

### 何が起きたか

`cuda2metal` では全テストが通っていた。しかし、標準例と違う入力を試すと、次の欠陥が見つかった。

| 入力や状況 | 起きたこと |
|---|---|
| 引数を `(A, B, n, C)` の順に並べる | Metal のバッファ番号が衝突する |
| カーネルの起動が0件 | 説明のない `IndexError` で落ちる |
| `float` のスカラーを渡す | エラーにならず、整数に切り捨てられる |
| 負の `int` を渡す | 符号なしに変換され、境界チェックをすり抜ける。既存のテストは、それを正しい出力として固定していた |
| `metalDispatch` が失敗する | 何も報告せずに戻る |

バッファ番号と引数順を一致させることは、最初から仕様書に書いてあった。それでも見逃したのは、3体とも `A, B, C, n` の1例だけで合格と判断したからである。

**足りなかったのはルールではなく、標準例と異なる入力を試す工程だった。**

### 7つの原則

#### 1. 作業を3段階に分ける

軽微、通常、重要に分ける。変更内容による機械的な下限と、失敗したときの影響の両方で判定し、高い方を採用する。誤った結果を黙って返す恐れがあれば、行数が少なくても重要とする。途中と完了時に、実際の差分で判定し直す。

#### 2. 3席を分離する

重要の作業では、代理（Tech Lead）、作る人（Implementer）、確かめる人（QA / Spec Controller）を別の担当にする。作った本人は合格を出さない。代理は、差し戻したコードを自分で直さない。直すと、審査する人がいなくなるからである。

レビューの依頼文には、要件、Matrix、差分の場所だけを書く。実装者の主張や代理の予想は、検証者に先入観を与えるので渡さない。

#### 3. 反例を2回試す

代理は、Failure Matrix を承認する前に、自分でも抜けている反例を考えて補う。最終検証では、契約ごとに、実装者へ見せていない入力を最低1件試す。

#### 4. 空白は既定で Reject とする

仕様やテストに書かれていない境界は、実装者の裁量で通さない。明示的なエラーで止め、`open_questions` に記録する。回答が出るまで完了にしない。

#### 5. 対立を仕分け、報告を透明にする

再現実験で決着する技術的な対立は、エージェント間で解決する。方針やトレードオフの判断は、推奨案を付けて PM に上げる。

完了報告には、次の3点を必ず書く。

- 未検証の項目
- 代理が退けた重大な指摘と、その理由
- 検証者の判定原文の場所

#### 6. 欠陥を資産にする

重大な欠陥は、修正だけで閉じない。Failure Matrix と回帰テストに追加し、修正前に失敗して修正後に通ることを確かめてから閉じる。

#### 7. 仕組みを増やしすぎない

実際に問題を起こした箇所だけを直す。専用の ADR テンプレートや、3体による匿名の設計コンペは、検討したが見送った。

### 採用しなかった案: 差し戻し1回以下を合格基準にする

検証者が欠陥を見つけるほど、不合格に近づいてしまう。指摘や相談を控える動機が生まれるため、撤回した。差し戻しの回数、時間、費用は効率の観測値として扱い、合否には使わない。

### 各エージェントの傾向と歯止め

このプロジェクトで観察した傾向であり、製品一般の評価ではない。

| 担当 | 観察した傾向 | 歯止め |
|---|---|---|
| Implementer（Claude Code） | テストの空白を裁量と解釈して先に進む | 承認済みのテストを変更させない。空白は Reject とし、`open_questions` に残す |
| QA / Spec Controller（Codex） | 観点は鋭いが、最初のテストでケースが漏れることがある | 代理が、承認の前に独立して反例を足す |
| Tech Lead（Antigravity） | 全件 PASS を見て、楽観的に総括しやすい | 直接の修正を禁止し、未検証の項目と退けた指摘を必ず報告する |

### その後の結果

`cuda2metal` の Phase 5 で、この手順を適用した。上の表の欠陥を修正し、複数のスカラー引数と `float` に正式に対応した。

テストが全件通った後の独立レビューでも、特殊な空白文字、同期命令の派生形、出力パスの扱いについて、新しい反例が見つかった。原則3と原則6は、最初の Matrix の抜けを補うために必要だった。

### 次に使うとき

- 全テストが通ったら、まず「標準例と順序、型、符号、個数が違う入力を試したか」を確認する。
- 既存のテストの期待値も疑う。誤った挙動を固定していることがある。
- 具体的な手順は、[`orchestrate-agents`](../skills/orchestrate-agents/SKILL.md)、[`failure-matrix`](../skills/failure-matrix/SKILL.md)、[`qa-spec-controller`](../skills/qa-spec-controller/SKILL.md) の各スキルを参照する。
