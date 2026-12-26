# Changelog

[English](#english) | [日本語](#日本語)

## English

### v2.1: initial public release

The first public version. Earlier versions were used privately.

- Management CLI `devctl.py` with `bootstrap`, `new-project`, `sync-skills` and `doctor`, using only the Python standard library
- Rules for three separate seats: Tech Lead, Implementer and QA / Spec Controller
- Three work levels, so that only critical changes need the full process
- Six shared skills and eleven project templates
- JSON Schema for handoff reports
- Contract tests for the CLI, the rules and the public package, with CI for Ubuntu, macOS and Windows
- Lessons learned from developing `cuda2metal`

---

## 日本語

### v2.1: 最初の公開版

最初の公開版である。これより前の版は非公開で使用していた。

- 管理 CLI `devctl.py`（`bootstrap`、`new-project`、`sync-skills`、`doctor`）。Python の標準ライブラリだけで動く
- Tech Lead、Implementer、QA / Spec Controller の3席を分離するルール
- 重要な変更だけに全手順を求める、作業の3段階
- 6つの共有スキルと、11種類のプロジェクトテンプレート
- 引き継ぎ報告の JSON Schema
- CLI、規約文書、公開パッケージの契約テストと、Ubuntu、macOS、Windows の CI
- `cuda2metal` の開発で得た知見
