# Contributing

[English](#english) | [日本語](#日本語)

## English

Issues and pull requests are welcome in English or Japanese.

### Before you start

- For a typo or a small documentation fix, open a pull request directly.
- For a change to the CLI, templates, skills, schema or tests, open an issue first and agree on the approach.
- Do not report vulnerabilities in a public issue. See [SECURITY.md](SECURITY.md).

### Making a change

1. Use Python 3.9 or later and the standard library only. Do not add external packages.
2. Work on a branch, and set a commit email you are happy to publish.
3. Run the contract tests:

   ```bash
   python3 -B -m unittest discover -s .devconfig/tests -v
   ```

4. Write commit messages in English, following Conventional Commits (`feat:`, `fix:`, `docs:`, `test:`, `chore:`).

### Rules for tests

- The tests implement the approved matrices in `.devconfig/docs/specifications/`. Do not weaken, skip or delete a case to make a change pass.
- If a test looks wrong, explain why in the issue and refer to its `FM-xxx` ID.
- When you fix a defect, add a matrix entry and a regression test that fails without the fix.
- Report skipped and unexecuted tests separately from passing ones.

### Documentation

Public guides contain an English section followed by a Japanese one. If you can write only one language, say so in the pull request and the other can be added during review.
Never include credentials, personal email addresses or absolute paths from your own machine.

---

## 日本語

Issue と pull request は、英語でも日本語でも歓迎する。

### 始める前に

- 誤字や小さな文書の修正は、そのまま pull request を送ってよい。
- CLI、テンプレート、スキル、スキーマ、テストの変更は、先に Issue を作り、方針を合意する。
- 脆弱性は公開の Issue に書かない。[SECURITY.md](SECURITY.md) を参照。

### 変更の手順

1. Python 3.9 以上の標準ライブラリだけを使う。外部パッケージは追加しない。
2. ブランチで作業し、公開してよいメールアドレスをコミットに設定する。
3. 契約テストを実行する。

   ```bash
   python3 -B -m unittest discover -s .devconfig/tests -v
   ```

4. コミットメッセージは英語で書き、Conventional Commits（`feat:`、`fix:`、`docs:`、`test:`、`chore:`）に従う。

### テストの扱い

- テストは、`.devconfig/docs/specifications/` にある承認済みの Matrix を実装したものである。変更を通すために、ケースを緩めたり、スキップや削除をしたりしない。
- テストが誤っていると思う場合は、`FM-xxx` の ID と根拠を Issue に書く。
- 欠陥を修正するときは、Matrix への追記と、修正前に失敗する回帰テストを加える。
- スキップと未実行は、合格と分けて報告する。

### 文書

公開文書は、英語、日本語の順に並べる。片方の言語でしか書けない場合は、pull request にその旨を書けば、レビュー時に補う。
認証情報、個人のメールアドレス、自分の環境の絶対パスは書かない。
