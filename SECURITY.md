# Security Policy

[English](#english) | [日本語](#日本語)

## English

### Supported versions

Only the latest version on the `main` branch receives security fixes.

### Reporting a vulnerability

Please do not open a public issue. Use GitHub Private Vulnerability Reporting:

1. Open the **Security** tab of this repository.
2. Choose **Report a vulnerability**.
3. Describe the affected file or command, the steps to reproduce it, and the possible impact.

If the button is not available, open an issue that asks for a private contact channel and leave out all details of the vulnerability.

### Scope

Examples of what to report:

- `devctl.py` writing or deleting files outside the workspace
- private files or credentials ending up in a generated repository
- a skill or template that leads an agent to skip its permission checks

Vulnerabilities in Claude Code, Codex, Antigravity, Git or Python should go to their own projects.

### Using agents safely

The rules in this repository are instructions, not a sandbox. Keep the permission checks of each agent CLI enabled, do not put credentials in task files, and inspect every diff.

---

## 日本語

### サポート対象

セキュリティ修正の対象は、`main` ブランチの最新版だけである。

### 脆弱性の報告

公開の Issue には書かず、GitHub の Private Vulnerability Reporting を使う。

1. このリポジトリの **Security** タブを開く。
2. **Report a vulnerability** を選ぶ。
3. 対象のファイルやコマンド、再現手順、想定される影響を書く。

ボタンが表示されない場合は、非公開の連絡方法を求める Issue を作る。脆弱性の内容は書かないこと。

### 対象範囲

報告してほしい例:

- `devctl.py` が、ワークスペースの外のファイルを書き換える、または削除する
- 生成したリポジトリに、非公開のファイルや認証情報が混入する
- スキルやテンプレートが、エージェントに権限の確認を省かせる

Claude Code、Codex、Antigravity、Git、Python 自体の脆弱性は、それぞれのプロジェクトに報告する。

### エージェントを安全に使うために

このリポジトリのルールは指示であり、サンドボックスではない。各エージェント CLI の権限確認を有効にしたまま使い、認証情報をタスクファイルに書かず、必ず差分を確認する。
