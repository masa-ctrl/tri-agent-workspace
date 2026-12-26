# 共通ルール

## サンドボックスポリシー

`<WORKSPACE_ROOT>` は、`.devconfig/` を含むディレクトリを指す。場所や名前は環境ごとに異なってよい。
このワークスペースは開発専用のサンドボックス環境であり、以下のルールは配下の全プロジェクトに適用される。

### 絶対ルール

1. **このワークスペースルート（`<WORKSPACE_ROOT>`）外のファイルを変更・作成しない**
   - システム設定やユーザー設定（`/usr/local`、`~/.config`、シェルの設定ファイル、Windows のレジストリ等）を勝手に変更しない
   - ホームディレクトリ直下にファイルを作成しない

2. **プロジェクトの独立性を保つ**
   - 各プロジェクトは自身のディレクトリ内で完結する
   - プロジェクト間の暗黙的な依存関係を作らない
   - 共有が必要なツールは `shared-tools/` に明示的に配置する

3. **ビルド成果物はプロジェクト内に閉じ込める**
   - 各プロジェクトの `.local/build/` に出力する
   - システムの共有ディレクトリにインストールしない

4. **新規導入は事前確認**
   - 導入済みの既存ツールの実行と、宣言済みのローカル依存の復元は、確認なしで自由に行える
   - システムやグローバル環境に新規のツールを導入する場合は、OS を問わず、`brew`、`apt`、`winget`、`scoop` なども含め、必ず実行前に PM に確認する
   - プロジェクトに新しい外部依存を追加する場合も、無断で行わず、事前に PM に確認する
   - 管理者権限（`sudo` や Windows の管理者実行）が必要な操作は、必ず確認を取る
   - システムの Python への `pip install` や `npm install -g` は原則禁止とし、プロジェクト内の仮想環境やローカル依存を使う

5. **固定パスを書かない**
   - スクリプト、テンプレート、スキル、ドキュメントに、ユーザー名やホームディレクトリに依存する絶対パスを書かない
   - `<WORKSPACE_ROOT>` または相対パスで表す

## ディレクトリ構成規約

```text
<WORKSPACE_ROOT>/
├── .devconfig/          # 共通設定、テンプレート、管理 CLI（devctl.py）
├── shared/
│   ├── skills/          # 全エージェント共通のスキル
│   └── knowledge/       # プロジェクト横断の知見（drafts/ は PM レビュー待ち）
├── shared-tools/        # 複数プロジェクトで共有するツール
├── my-oss/              # 自分の OSS プロジェクト
├── external/            # 外部プロジェクト
├── experiments/         # 実験・学習用
├── AGENTS.md            # このファイルへのリンクまたはコピー（CLAUDE.md、GEMINI.md も同様）
├── .agents/skills/      # shared/skills へのリンクまたはコピー
└── .claude/skills/      # shared/skills へのリンクまたはコピー
```

ルートの `AGENTS.md`、`CLAUDE.md`、`GEMINI.md` は直接編集せず、`.devconfig/global-rules.md` を編集する。
コピーで配置した環境では、編集後に `bootstrap` を再実行する。

## 新規プロジェクト作成

`<WORKSPACE_ROOT>` で次のいずれかを実行する。どれも同じ処理を行う。

```bash
# 全 OS 共通（Windows では python3 の代わりに py -3）
python3 .devconfig/devctl.py new-project <カテゴリ>/<プロジェクト名>

# macOS / Linux / Git Bash
sh .devconfig/new-project.sh <カテゴリ>/<プロジェクト名>
```

```powershell
# Windows PowerShell
.\.devconfig\new-project.ps1 <カテゴリ>/<プロジェクト名>
```

例:

```bash
python3 .devconfig/devctl.py new-project my-oss/demo-app
python3 .devconfig/devctl.py new-project experiments/rust-learning --non-interactive --naming rust
```

エージェントが実行する場合は、入力待ちを避けるため `--non-interactive` を付ける。

その他の管理コマンドは `.devconfig/README.md` を参照する。
