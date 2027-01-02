# tri-agent-workspace

[![CI](https://github.com/masa-ctrl/tri-agent-workspace/actions/workflows/ci.yml/badge.svg)](https://github.com/masa-ctrl/tri-agent-workspace/actions/workflows/ci.yml)

[English](#english) | [日本語](#日本語)

## English

**A reject-first development workspace for Claude Code, Codex and Gemini/Antigravity: three separate seats, one Failure Matrix.**

Clone it or press `Use this template`, run one command, and every project you create starts with the same rules, skills and review process for all three agents.

### Why this exists

AI agents can pass every test and still be wrong. In [`cuda2metal`](https://github.com/masa-ctrl/cuda2metal), the project this workflow comes from, all tests passed while changing the order of kernel arguments silently produced wrong results. All three agents had tried the same standard example, so they shared the same blind spot.

This workspace is built around that lesson:

- **Silent corruption is the worst failure.** Undefined or unsupported input stops with a clear error instead of a guess.
- **Whoever builds it does not approve it.** Design review, implementation and verification run in separate sessions.
- **Boundaries come before code.** A Failure Matrix fixes what must pass, what must fail and what is a known limitation.

### How it works

| Seat | Default agent | Responsibility |
|---|---|---|
| Tech Lead | Antigravity (Gemini) | Reviews designs, approves the Failure Matrix, inspects results |
| Implementer | Claude Code | Proposes a design, then implements it against approved tests |
| QA / Spec Controller | Codex | Defines the Failure Matrix, writes tests, reviews independently |

**These assignments are defaults. Any agent can fill any seat**, and one service can fill several. See [Choose your team](#choose-your-team).

For critical work, run design review, implementation and verification in three separate sessions. Always start a new session for the independent review. Use different services where you can, because one service tends to repeat its own blind spots. No agent may approve its own work.

For each task, the agent uses the role you specify when you invoke it. If you omit the role, it looks up its seat in the team settings. If its service holds several seats or none, it asks you which role to take.

You are the PM. Five items are reserved for you: changing requirements (including external contracts and major user-facing defaults), accepting critical known limitations or undetectable-error premises, changing common rules, settling disputes beyond delegation (including QA objections), and final acceptance. Within those boundaries, the Tech Lead decides non-silent-corruption, reversible details directly.

Work is sorted into three levels using two-step criteria, so small fixes stay cheap:

| Level | When | Process |
|---|---|---|
| Light | No change to behavior, contracts or pass criteria | One agent fixes it and reports the diff |
| Standard | Does not trigger Critical criteria; local, backward-compatible and reversible | Agree on the approach, then test (no pre-start charter) |
| Critical | High-risk new features, new/breaking public contracts, or any risk (even a few lines) of silently wrong results | All three seats, a one-page pre-start charter, a Failure Matrix and an independent review |

Critical work runs in two stages: a read-only proposal, then execution after approval. The `orchestrate-agents` skill contains the actual commands.

### Requirements

- Python 3.9 or later, with no external packages
- Git
- macOS, Linux or Windows
- The agent CLIs you plan to use. The management CLI works without them.

### Quick start

1. Press `Use this template` on GitHub and clone your new repository, or clone this one directly:

   ```bash
   git clone https://github.com/masa-ctrl/tri-agent-workspace.git
   cd tri-agent-workspace
   ```

2. Prepare the workspace, check it, and create a project. On Windows, use `py -3` instead of `python3`.

   ```bash
   python3 .devconfig/devctl.py bootstrap
   python3 .devconfig/devctl.py doctor
   python3 .devconfig/devctl.py new-project my-oss/demo-app
   python3 .devconfig/devctl.py doctor my-oss/demo-app
   ```

   You do not have to run `new-project` by hand: open this workspace with your agent and ask in plain language (for example, *"Create a new project `my-oss/demo-app` for a React task app"*), and the agent runs `devctl.py new-project` with `--non-interactive` for you.

3. Open `my-oss/demo-app` with your agents. Adjust `AGENTS.md` and `docs/STATUS.md` to your project first.

Each project gets its own Git repository and first commit. Set your commit email before creating one, as described in [Before you push](#before-you-push-protect-your-email).

### Choose your team

You can start with one, two or three services. Pick one preset when you create a project.

```bash
python3 .devconfig/devctl.py new-project my-oss/duo-app --team claude-codex
```

| `--team` | Tech Lead | Implementer | QA / Spec Controller |
|---|---|---|---|
| `standard` (default) | Antigravity | Claude Code | Codex |
| `claude-codex` | Codex | Claude Code | Codex |
| `antigravity-claude` | Antigravity | Claude Code | Antigravity |
| `antigravity-codex` | Antigravity | Codex | Antigravity |
| `antigravity-only` | Antigravity | Antigravity | Antigravity |
| `claude-only` | Claude Code | Claude Code | Claude Code |
| `codex-only` | Codex | Codex | Codex |

Then check who fills each seat.

```bash
python3 .devconfig/devctl.py team show my-oss/duo-app
```

To change the team later, edit the project's `.tri-agent/team.json`. For changes that apply only to you, use `.local/team.local.json`, which Git ignores.

The settings are a record of who does what. You start the agents, choose the models and open the sessions yourself. For custom teams, personal overrides and moving older projects, see [.devconfig/README.md](.devconfig/README.md#team-settings).

### Watch agents live

When the Tech Lead invokes other agents non-interactively via CLI, you can stream their activity live in an integrated terminal pane:

```bash
# Open once in a terminal pane (waits automatically until logs appear)
python3 .devconfig/devctl.py watch my-oss/demo-app
```

Choose how much to show with `--view`:

- `compact` (default): the conversation, plus one line per tool call
- `chat`: the conversation and errors only
- `raw`: every event in full

Running `claude -p --output-format stream-json` or `codex exec --json` through `devctl.py run` normalizes events into `.local/live/stream.jsonl` (ignored by Git) while preserving `--handoff-out` extraction. Add `--prompt-file <path>` to send the agent its prompt and record the full text, so the request appears next to the replies. Keep secrets out of that file. Prompts passed through standard input are not recorded.

To follow all three seats in one timeline, add `--from-role` and `--from-provider` to show who sent each prompt, and use `devctl.py post` to add decisions and findings made outside a CLI run. Posts are recorded in full, so keep secrets out of them too. The speaker is self-reported, and a post never replaces approval.

See [.devconfig/README.md](.devconfig/README.md#live-runs) and the `orchestrate-agents` skill for exact commands.

### What is in the repository

```text
.devconfig/          rules, templates, management CLI, schema and contract tests
shared/skills/       eight skills used by all three agents (six core + two optional UI/UX skills)
shared/knowledge/    lessons learned, useful as background reading
.github/             CI and issue templates
```

`bootstrap` also creates `AGENTS.md`, `CLAUDE.md`, `GEMINI.md`, `.agents/`, `.claude/`, `my-oss/`, `external/`, `experiments/` and `shared-tools/` at the root. These are not tracked.

The root `.gitignore` is an allowlist: **anything new at the root is ignored until you allow it.** To track `shared-tools/`, for example, add this line:

```gitignore
!/shared-tools/
```

See [.devconfig/README.md](.devconfig/README.md) for all commands and [shared/knowledge/INDEX.md](shared/knowledge/INDEX.md) for the lessons learned.

### Output language

CLI messages are in English, and so are the rules, templates and skills. The CLI has no language setting. Agents also respond in English by default, but you can change that for each project.

**For one project (simplest).** To have agents respond in another language, such as Japanese, edit the "Language policy" section of that project's `AGENTS.md`. The shared skills follow it too.

```markdown
- Write responses, explanations and reports in Japanese.
```

**For every new project.** Edit the same section in `.devconfig/templates/AGENTS.md.template`, and the lines about language in `shared/skills/*/SKILL.md`. The contract tests require English defaults here (`FM-165` and `FM-166` in `test_pipeline_contract_v25.py`), so update the Failure Matrix and the tests together with the text. Treat that as a critical change.

Template changes reach only new projects. If your skills are placed as copies, run `bootstrap` and `sync-skills` again.

### Before you push: protect your email

Commits publish your name and email address permanently. GitHub offers a private `users.noreply.github.com` address under **Settings → Emails**.

Set it for this repository before your first commit:

```bash
git config user.email "<ID>+<USERNAME>@users.noreply.github.com"
```

Projects created by `new-project` are separate repositories and use your global Git settings. To protect them too, run the same command with `--global`.

If your latest commit already has the wrong address **and you have not pushed it**, this one line replaces it:

```bash
git config user.email "<ID>+<USERNAME>@users.noreply.github.com" && git commit --amend --reset-author --no-edit
```

Check the result, and also turn on **Block command line pushes that expose my email** in the same GitHub settings:

```bash
git log --all --format='%an <%ae> | %cn <%ce>'
```

### Case study: `cuda2metal` Phase 5

[`cuda2metal`](https://github.com/masa-ctrl/cuda2metal) converts CUDA code so that it runs on Apple Silicon through Metal. It is published as a separate repository.

Before Phase 5, its test suite was green. A review that deliberately tried non-standard input then found:

- swapping the argument order bound buffers to the wrong slots
- `float` scalars were silently truncated to integers
- negative `int` values were cast to unsigned, and an existing test had recorded that as correct
- a failed dispatch returned without reporting anything

Phase 5 fixed these through the critical process in two steps, with a Failure Matrix of 102 case IDs across both. Independent reviews kept finding new counterexamples after the tests had passed, including unusual whitespace and output path handling. Each one the Tech Lead accepted as a defect was added to the matrix and the regression tests before it was closed.

The project recorded 2,803 passing host tests, plus runtime tests on a real device. That is evidence for the cases tried, not proof that no defects remain. Clang AST parsing, `__shared__` memory and 2D/3D indexing are still unsupported and are rejected.

### Tests

```bash
python3 -B -m unittest discover -s .devconfig/tests -v
```

The contract tests run in isolated temporary directories without modifying this repository. CI runs them on Ubuntu, macOS and Windows.

### Limitations

- CLI messages are in English only, and their wording can change. For automation, use exit codes and `doctor --json`.
- Agent CLI options change over time. Check `--help` before relying on the commands in the skills.
- The rules guide agents but do not sandbox them. Always inspect the diff.

### Contributing and license

See [CONTRIBUTING.md](CONTRIBUTING.md), [SECURITY.md](SECURITY.md) and [CHANGELOG.md](CHANGELOG.md).
Released under the [MIT License](LICENSE).

---

## 日本語

**Claude Code、Codex、Gemini/Antigravity のための、Reject-First な開発ワークスペース。3つの席を分け、1つの Failure Matrix を共有する。**

clone するか `Use this template` を押し、コマンドを1つ実行すれば準備が整う。作成するどのプロジェクトも、3体のエージェントに共通のルール、スキル、レビュー手順を備えて始まる。

### なぜ作ったか

AI エージェントは、全テストに合格しても間違っていることがある。この手法の出発点である [`cuda2metal`](https://github.com/masa-ctrl/cuda2metal) では、全テストが通っていたのに、カーネル引数の順序を変えるだけで誤った結果を黙って返していた。3体とも同じ標準例しか試さず、同じ死角を共有していたことが原因である。

このワークスペースは、その教訓をもとに設計している。

- **黙って誤ることを最悪の失敗とする。** 未定義や未対応の入力は、推測せず明示的なエラーで止める。
- **作った本人は合格を出さない。** 設計審査、実装、検証を別々のセッションで行う。
- **コードより先に境界を決める。** 通すもの、拒否するもの、既知の制限を Failure Matrix で固定する。

### 仕組み

| 席 | 既定の担当 | 責務 |
|---|---|---|
| Tech Lead | Antigravity（Gemini） | 設計の審査、Failure Matrix の承認、成果物の検査 |
| Implementer | Claude Code | 設計を提案し、承認済みのテストに沿って実装する |
| QA / Spec Controller | Codex | Failure Matrix の定義、テストの作成、独立レビュー |

**表は既定の組み合わせを示しており、各席の担当は自由に入れ替えられる。** 1つのサービスが複数の席を担当してもよい。選び方は[チームを選ぶ](#チームを選ぶ)を参照。

重要な作業では、設計審査・実装・検証を3つの別々のセッションで行い、独立レビューには必ず新しいセッションを使う。同じサービスは同じ見落としをしやすいので、できれば別のサービスに分ける。どの段階でも、作った本人が自分の成果物に合格判定を出してはならない。

タスクごとに担当を変えるには、エージェントの呼び出し時にロールを指定する。指定がなければ、エージェントはチーム設定から自分の席を調べる。同じサービスが複数の席を担当する場合や、担当する席がない場合は、どのロールを担うかをあなたに確認する。

PM はあなた自身である。5項目（要件の変更［外部契約・利用者へ重大な影響を与える既定値を含む］、重大な既知制限または誤り検知不能前提の受容、共通ルールの改定、委任外対立の裁定［QA 異議権を含む］、最終受入れ）を専決し、Silent Corruption・不可逆・合意要件変更に該当しない仕様詳細は Tech Lead へ委任する。

小さな修正が重くならないよう、2ステップの基準で作業を3段階に分ける。

| 段階 | 条件 | 進め方 |
|---|---|---|
| 軽微 | 挙動、契約、合否の基準を変えない | 1体で修正し、差分を報告する |
| 通常 | 重要条件に非該当で、互換・局所・可逆等の5条件をすべて満たす | 方針を確認し、テストする（着手前まとめ合意は省略） |
| 重要 | 高リスクな新機能、公開契約の新設・破壊的変更、数行でも誤った結果を黙って返す恐れ | 3席を分離し、着手前まとめ合意（1回）・Failure Matrix・独立レビューを行う |

重要の作業は、読み取り専用の提案と、承認後の実行の2段階で進める。具体的なコマンドは `orchestrate-agents` スキルにある。

### 必要環境

- Python 3.9 以上（外部パッケージは不要）
- Git
- macOS、Linux、Windows のいずれか
- 使用するエージェントの CLI（管理 CLI だけなら不要）

### クイックスタート

1. GitHub で `Use this template` を押して自分のリポジトリを作り、clone する。このリポジトリを直接 clone してもよい。

   ```bash
   git clone https://github.com/masa-ctrl/tri-agent-workspace.git
   cd tri-agent-workspace
   ```

2. ワークスペースを整備して検査し、プロジェクトを作る。Windows では `python3` を `py -3` に読み替える。

   ```bash
   python3 .devconfig/devctl.py bootstrap
   python3 .devconfig/devctl.py doctor
   python3 .devconfig/devctl.py new-project my-oss/demo-app
   python3 .devconfig/devctl.py doctor my-oss/demo-app
   ```

   コマンドを手打ちしなくても、このワークスペースをエージェントで開いて自然言語で頼むだけでプロジェクトを立ち上げられる（例: *「React でタスク管理アプリを作りたい。技術選定から相談し、方針が決まったら `my-oss/task-app` を作成して」*）。エージェントが自動で `devctl.py new-project --non-interactive` を実行する。

3. `my-oss/demo-app` をエージェントで開く。最初に `AGENTS.md` と `docs/STATUS.md` をプロジェクトに合わせて調整する。

各プロジェクトは独立した Git リポジトリになり、初回コミットまで自動で作られる。作成前に、[push する前に](#push-する前にメールアドレスを保護する)の手順でコミット用のメールアドレスを設定しておく。

### チームを選ぶ

サービスは1つからでも始められる。プロジェクトの作成時に、プリセットを1つ選ぶ。

```bash
python3 .devconfig/devctl.py new-project my-oss/duo-app --team claude-codex
```

| `--team` | Tech Lead | Implementer | QA / Spec Controller |
|---|---|---|---|
| `standard`（既定） | Antigravity | Claude Code | Codex |
| `claude-codex` | Codex | Claude Code | Codex |
| `antigravity-claude` | Antigravity | Claude Code | Antigravity |
| `antigravity-codex` | Antigravity | Codex | Antigravity |
| `antigravity-only` | Antigravity | Antigravity | Antigravity |
| `claude-only` | Claude Code | Claude Code | Claude Code |
| `codex-only` | Codex | Codex | Codex |

各席の実際の担当を確認する。

```bash
python3 .devconfig/devctl.py team show my-oss/duo-app
```

後から変えるには、プロジェクトの `.tri-agent/team.json` を編集する。自分だけの変更は、Git 管理外の `.local/team.local.json` に書く。

この設定は、誰が何を担当するかの記録である。エージェントの起動、モデルの切り替え、セッションの管理は利用者が行う。自由な組み合わせ、個人設定、旧プロジェクトの移行は [.devconfig/README.md](.devconfig/README.md#チーム設定) を参照。

### エージェントの動きをリアルタイムで監視する

Tech Lead が他のエージェントを CLI で非対話実行する際、エディタ内の統合ターミナルで思考・ツール実行・完了状況をリアルタイムに確認できる。

```bash
# 統合ターミナルのペインで開きっぱなしにする（ログ作成前から待機可能）
python3 .devconfig/devctl.py watch my-oss/demo-app
```

表示する量は `--view` で選ぶ。

- `compact`（既定）: 会話と、ツール実行の1行要約
- `chat`: 会話とエラーだけ
- `raw`: 全イベントの全文

`devctl.py run` 経由で `claude -p --output-format stream-json` や `codex exec --json` を起動すると、Git 管理外の `.local/live/stream.jsonl` へイベントがリアルタイム追記され、`--handoff-out` による引き継ぎ JSON 抽出もそのまま機能する。`--prompt-file <path>` を付けると、依頼文をエージェントに送って全文を記録し、依頼と返答を並べて読める。このファイルに機密情報を書かない。標準入力で渡した依頼文は記録されない。

3席のやり取りを1つの時系列で追うには、`--from-role` と `--from-provider` で依頼の送信元を示し、CLI の外で行った判断や所見を `devctl.py post` で投稿する。投稿も全文が記録されるため、機密情報を書かない。発言者は自己申告であり、投稿は承認の代わりにならない。

詳しい手順は [.devconfig/README.md](.devconfig/README.md#ライブ監視) と `orchestrate-agents` スキルを参照。

### リポジトリの構成

```text
.devconfig/          ルール、テンプレート、管理 CLI、スキーマ、契約テスト
shared/skills/       3体が共通で使う8つのスキル（コア6種＋UI/UX向け2種）
shared/knowledge/    開発で得た知見（参考資料）
.github/             CI と Issue テンプレート
```

`bootstrap` は、ルートに `AGENTS.md`、`CLAUDE.md`、`GEMINI.md`、`.agents/`、`.claude/`、`my-oss/`、`external/`、`experiments/`、`shared-tools/` も作る。これらは Git で追跡しない。

ルートの `.gitignore` は許可リスト方式である。**ルートに新しく置いたものは、許可するまで無視される。** たとえば `shared-tools/` を追跡するには、次の行を追加する。

```gitignore
!/shared-tools/
```

全コマンドの説明は [.devconfig/README.md](.devconfig/README.md)、知見の一覧は [shared/knowledge/INDEX.md](shared/knowledge/INDEX.md) にある。

### 出力言語を変える

CLI のメッセージ、ルール、テンプレート、スキルは英語で書かれている。CLI に言語を切り替える設定はない。エージェントの応答も既定では英語だが、プロジェクトごとに変えられる。

**1つのプロジェクトだけを変える（最も簡単）。** 日本語など別の言語で応答させるには、そのプロジェクトの `AGENTS.md` にある「Language policy」の節を編集する。共有スキルもこの指定に従う。

```markdown
- Write responses, explanations and reports in Japanese.
```

**新しく作るすべてのプロジェクトを変える。** `.devconfig/templates/AGENTS.md.template` の同じ節と、`shared/skills/*/SKILL.md` の言語に関する行を編集する。契約テストは、ここの既定が英語であることを求める（`test_pipeline_contract_v25.py` の `FM-165` と `FM-166`）。そのため、文面と合わせて Failure Matrix とテストも更新する。重要の作業として扱うこと。

テンプレートの変更は、新しく作るプロジェクトだけに反映される。スキルをコピーで配置している場合は、`bootstrap` と `sync-skills` を再実行する。

### push する前に：メールアドレスを保護する

コミットに含まれる名前とメールアドレスは、公開すると取り消せない。GitHub の **Settings → Emails** で、非公開用の `users.noreply.github.com` アドレスを確認できる。

最初のコミットの前に、このリポジトリに設定する。

```bash
git config user.email "<ID>+<USERNAME>@users.noreply.github.com"
```

`new-project` で作ったプロジェクトは別のリポジトリなので、グローバルの Git 設定が使われる。そちらも保護するには、同じコマンドに `--global` を付けて実行する。

直前のコミットに誤ったアドレスが入っていて、**まだ push していない**場合は、次の1行で差し替えられる。

```bash
git config user.email "<ID>+<USERNAME>@users.noreply.github.com" && git commit --amend --reset-author --no-edit
```

結果を確認し、同じ設定画面の **Block command line pushes that expose my email** も有効にしておく。

```bash
git log --all --format='%an <%ae> | %cn <%ce>'
```

### 実戦ケーススタディ: `cuda2metal` Phase 5

[`cuda2metal`](https://github.com/masa-ctrl/cuda2metal) は、CUDA のコードを変換し、Apple Silicon の Metal で動かすプロジェクトである。別のリポジトリとして公開している。

Phase 5 の前、テストは全件通っていた。そこで標準例と異なる入力を意図的に試したところ、次の欠陥が見つかった。

- 引数の順序を変えると、バッファが誤った番号に割り当てられる
- `float` のスカラーが、黙って整数に切り捨てられる
- 負の `int` が符号なしに変換される。しかも既存のテストが、それを正しい結果として固定していた
- 起動に失敗しても、何も報告せずに戻る

Phase 5 では、これらを重要の手順に沿って2回に分けて修正した。Failure Matrix のケース ID は、両方を合わせて102件になった。テストが通った後も、独立レビューは特殊な空白文字や出力パスの扱いなど、新しい反例を見つけた。Tech Lead が欠陥と認めたものは、すべて Matrix と回帰テストに追加してから閉じた。

プロジェクトの記録では、Host テスト 2,803件と、実機での Runtime テストがすべて通っている。これは試したケースについての証拠であり、欠陥がないことの証明ではない。Clang AST による解析、`__shared__` メモリ、2次元・3次元のインデックスは未対応で、明示的に拒否する。

### テスト

```bash
python3 -B -m unittest discover -s .devconfig/tests -v
```

契約テストは隔離された一時ディレクトリで実行され、このリポジトリ自体を変更しない。CI では Ubuntu、macOS、Windows で実行する。

### 制限事項

- CLI のメッセージは英語だけで、文言は変わることがある。自動化には終了コードと `doctor --json` を使う。
- エージェントの CLI オプションは変わることがある。スキルにあるコマンドは、`--help` で確認してから使う。
- ルールはエージェントへの指示であり、動作を強制的に制限するものではない。必ず差分を確認する。

### 開発への参加とライセンス

[CONTRIBUTING.md](CONTRIBUTING.md)、[SECURITY.md](SECURITY.md)、[CHANGELOG.md](CHANGELOG.md) を参照。
[MIT License](LICENSE) で公開している。
