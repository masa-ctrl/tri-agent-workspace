---
name: extract-knowledge
description: >
  Extract reusable knowledge from a whole project when it is completed or reaches a milestone,
  and save it as a draft for PM review.
  Triggered by phrases like "ノウハウを抽出して", "プロジェクトの知見をまとめて",
  "extract knowledge". For a single insight during work, use record-learning instead.
---

# Extract Knowledge Skill（ノウハウ抽出スキル）

プロジェクト全体を振り返り、別のプロジェクトでも使える知見を抽象化して、レビュー用のドラフトにする。

## 1. 保存先を決める

`.devconfig/` を含む最も近い上位ディレクトリを `<WORKSPACE_ROOT>` とし、次のファイルに保存する。

```text
<WORKSPACE_ROOT>/shared/knowledge/drafts/YYYY-MM-DD-<project>-draft.md
```

- `<project>` はプロジェクトのディレクトリ名、日付は実行日とする。
- 同名のファイルがあれば上書きせず、`-draft-2.md` のように番号を付ける。
- `<WORKSPACE_ROOT>` が見つからなければ、推測で保存せず、保存先を PM に確認する。

## 2. 根拠を集める

記憶だけに頼らず、次の記録を読む。存在しないものは飛ばす。

- `docs/STATUS.md`
- `docs/retrospectives/` と `docs/learning-notes/`
- `.local/handoff/` の引き継ぎ報告
- Failure Matrix とテスト
- Git の履歴（特に、差し戻し後の修正や同じ箇所の繰り返しの修正）

## 3. 抽象化して選ぶ

次の条件をすべて満たす知見だけを残す。

- 別の言語、フレームワーク、分野でも役立つ
- 実際の成功または失敗に基づいている
- 次に取るべき行動が具体的に分かる
- 既存のルールやスキルと重複していない

プロジェクト固有の変数名や製品名をルールに含めない。根拠の説明で必要な場合だけ使う。
認証情報、個人情報、顧客の情報、個人の環境の絶対パスは書かない。

該当する知見がなければ、無理に作らず「なし」と報告する。

## 4. ドラフトを書く

```markdown
# <プロジェクト名> から抽出したノウハウ（ドラフト）

- **Date**: YYYY-MM-DD
- **Project**: <プロジェクト名>
- **Status**: PM レビュー待ち

## うまくいった進め方
機能した指示の出し方や開発の順序と、その根拠。

## アンチパターンと対策
エージェント間の連携で避けるべきことと、有効だった制約の与え方。

## 共通ルールへの反映案

### 提案1: <タイトル>
- **根拠**: <何が起きたか。参照した記録のパス>
- **反映先**: <テンプレート、スキル、または検査項目>
- **追記する文面**:
  <そのまま貼り付けられる文面>
- **副作用**: <このルールが合わない状況>
```

## 5. PM レビューを求める

ドラフトのパスと提案の要点を PM（人間）に報告し、提案ごとに承認、修正、却下の判断を求める。

**PM が承認するまで、`.devconfig/templates/` と `shared/skills/` を変更しない。**
承認後は、採用された提案だけを反映し、ドラフトを `shared/knowledge/` に移して `INDEX.md` に1行追記する。
