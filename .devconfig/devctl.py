#!/usr/bin/env python3
"""devctl - マルチエージェント開発ワークスペースの統合管理 CLI。

サブコマンド:
    new-project   テンプレートから新規プロジェクトを生成する
    sync-skills   shared/skills をプロジェクトへスキル単位で配布する
    bootstrap     ワークスペース直下の共通ルール・スキル・標準ディレクトリを整える
    team show     プロジェクトの3席の担当を、個人設定も反映して表示する
    doctor        プロジェクトまたはワークスペースの健全性を検査する
    run           エージェントの CLI を実行し、進行状況をイベントログに記録する
    watch         イベントログを別の端末で表示する（読み取り専用）

設計方針:
    - Python 3.9+ の標準ライブラリだけで macOS / Linux / Windows に対応する。
    - ワークスペースの場所は固定せず、このファイルの位置か --root から求める。
    - Reject-First: 入力の検査をすべて終えるまで、何も作成しない。
"""

import argparse
import contextlib
import datetime
import json
import math
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys
import unicodedata
import uuid

# 検査や表示だけのコマンドで __pycache__ を作らない。
sys.dont_write_bytecode = True
# PYTHONSAFEPATH などでスクリプトの場所が検索対象から外れていても読み込めるようにする。
sys.path.insert(0, str(Path(__file__).resolve().parent))
from lib import live, team  # noqa: E402

RULE_FILES = ("AGENTS.md", "CLAUDE.md", "GEMINI.md")
SKILL_TARGETS = (Path(".agents", "skills"), Path(".claude", "skills"))
# 旧構成でのみ使っていた配布先。リンクの解除だけを行い、新しくは作らない。
LEGACY_CODEX_SKILLS = Path(".codex", "skills")
MANIFEST = Path(".local", "synced-skills.json")
BACKUPS = Path(".local", "backups")
LIVE_LOG = Path(".local", "live", "stream.jsonl")
UNTRACKED_PATHS = (".agents/skills", ".claude/skills", ".codex/skills", ".local")
ROLE_DOCUMENTS = {role: (team.ROLES_DIR / f"{role}.md").as_posix() for role in team.ROLES}
# 欠けると clone した人に担当や規約が伝わらないため、必ず Git で追跡するファイル。
REQUIRED_TRACKED = (
    ".gitignore", *RULE_FILES, team.SHARED.as_posix(), *ROLE_DOCUMENTS.values(),
)

# new-project が生成する設定。なくても動作するため、doctor は警告に留める。
PROJECT_SETTINGS = (Path(".claude", "settings.json"), Path(".codex", "config.toml"))

PROJECT_CONTAINERS = ("my-oss", "external", "experiments")
# 外部プロジェクトを意図せず書き換えないよう、--all は external を含めない。
SYNC_ALL_CONTAINERS = ("my-oss", "experiments")
STANDARD_DIRECTORIES = (
    "shared/skills", "shared/knowledge/drafts", "shared-tools",
) + PROJECT_CONTAINERS
PROJECT_DIRECTORIES = (
    "src", "tests", "docs", "scripts", "third_party",
    ".claude/agents", ".codex/agents", ".agents", ".tri-agent/roles",
    ".local/build", ".local/cache", ".local/handoff", ".local/tasks",
)
# 生成中のプロジェクトを置く一時ディレクトリの接頭辞。`.` で始まるので、案件名とは重ならない。
STAGING_PREFIX = ".devctl-"
# Git は空ディレクトリを記録しないため、目印のファイルを置く場所。
KEEP_DIRECTORIES = (
    "src", "tests", "scripts", "third_party", ".claude/agents", ".codex/agents",
)
TEMPLATE_OUTPUTS = {
    "AGENTS.md.template": "AGENTS.md",
    "CLAUDE.md.template": "CLAUDE.md",
    "GEMINI.md.template": "GEMINI.md",
    "README.md.template": "README.md",
    "STATUS.md.template": "docs/STATUS.md",
    "AI_DRIVEN_DEVELOPMENT_PRACTICE.md": "docs/AI_DRIVEN_DEVELOPMENT_PRACTICE.md",
    "gitignore.template": ".gitignore",
    "gitattributes.template": ".gitattributes",
    "editorconfig.template": ".editorconfig",
    "claude-settings.json.template": ".claude/settings.json",
    "codex-config.toml.template": ".codex/config.toml",
    **{f"roles/{role}.md.template": output for role, output in ROLE_DOCUMENTS.items()},
}

WINDOWS_FORBIDDEN = ':*?"<>|'
# Win32 は上付き数字の ¹ ² ³ も、COM と LPT のポート番号として扱う。
WINDOWS_RESERVED = {"CON", "PRN", "AUX", "NUL"} | {
    port + digit for port in ("COM", "LPT") for digit in "123456789\u00b9\u00b2\u00b3"
}
PLACEHOLDER = re.compile(r"\{\{([^{}]*)\}\}")
# `@AGENTS.md` の import。行頭か空白の直後だけを有効とし、`@@` や `docs/@`、
# `@AGENTS.md-old` 等の別名は除く。コード内の表記は has_agents_import で先に取り除く。
AGENTS_IMPORT = re.compile(r"(?<!\S)@(?:\./)?AGENTS\.md(?=$|[\s,;:)\]>\"'])", re.MULTILINE)
# Markdown のコードフェンスの開始行。引用やリストの中にも書ける。
CODE_FENCE = re.compile(r"((?:[ \t]*(?:>|[-*+][ \t]|\d{1,9}[.)][ \t]))*[ \t]*)(`{3,}|~{3,})(.*)")
# 同じ個数のバッククォートで囲んだコードスパン。改行は含められるが、空行はまたがない。
CODE_SPAN = re.compile(r"(?<![\\`])(`+)(?!`)(?:(?!\n[ \t]*\n).)+?(?<!`)\1(?!`)", re.DOTALL)
# 検査対象の文字列をこのファイル自身に残さないよう、分割して組み立てる。
_LEGACY_ROOT = "development" + "_projects"
# Linux / macOS / Windows の固定ユーザーホームパスを検出する（URL や相対パスの途中は除く）。
# `>` は `<WORKSPACE_ROOT>/home/` を誤検出するため、開始の区切りに含めない。
# ユーザー名を \w で表すと、macOS の NFD 形式の濁点に一致しないため、区切り文字以外とする。
HARDCODED_PATH = re.compile(
    r"(?:~|\$HOME|\$\{HOME\})/" + _LEGACY_ROOT
    + r"|(?:^|[\s\"'`(\[{=:,;|<（「『【、。：]"  # 行頭、引用符、Markdown の表や括弧（C: も含む）
    + r"|(?<![/*])\*{1,3}_{0,3}"  # Markdown の強調。`src/**/home/` のような glob は除く
    + r"|(?<![\w/*])_{1,3}\*{0,3})"  # `_` の強調。`foo_/home/` のような名前の一部は除く
    + r"(?:-[A-Za-z0-9_-]+)?"  # パスに直結したコンパイラオプション
    + r"/(?:users|home)/[^\s/|<>*\"'`()\[\]{}:;,$%（）「」『』【】、。：]+",
    re.IGNORECASE,
)
# `=` や `;` は URL の中にも現れるため、固定ホームパスの照合前に URL を取り除く。
# ホスト名のない `file:///` などはローカルのパスを指すので、取り除かない。
URL = re.compile(r"[A-Za-z][A-Za-z0-9+.-]+://[^\s/|<>\"'`)\]（）「」『』【】、。：]"
                 r"[^\s|<>\"'`)\]（）「」『』【】、。：]*")
# Git 内部と外部パッケージ領域。doctor の symlink 検査では中を見ない（.local は検査する）。
GENERATED_DIRECTORIES = {".git", "node_modules", ".venv", "venv"}

UNSET = "（未設定）"
SKILL_LEVELS = {
    "beginner": "Beginner - learning fundamentals while building\n"
                "（初学者 - 基礎から学びながら構築中）",
    "intermediate": "Intermediate - basics understood, improving through practice\n"
                    "（中級 - 基礎は理解済み、実践で向上中）",
    "advanced": "Advanced - professional experience, focusing on efficiency\n"
                "（上級 - 業務経験あり、効率化重視）",
}
SKILL_LEVEL_ALIASES = {"1": "beginner", "2": "intermediate", "3": "advanced"}
NAMING_STYLES = {
    "cpp": "- Classes: PascalCase\n- Functions/methods: camelCase\n- Variables: camelCase\n"
           "- Constants: UPPER_SNAKE_CASE\n- Files: snake_case",
    "python": "- Classes: PascalCase\n- Functions/variables: snake_case\n"
              "- Constants: UPPER_SNAKE_CASE\n- Files: snake_case",
    "ts": "- Classes/Types: PascalCase\n- Functions/variables: camelCase\n"
          "- Constants: UPPER_SNAKE_CASE\n- Files: camelCase or kebab-case",
    "rust": "- Types/Traits: PascalCase\n- Functions/variables: snake_case\n"
            "- Constants: UPPER_SNAKE_CASE\n- Files: snake_case",
    "later": "（後で決定する）",
}
NAMING_ALIASES = {"1": "cpp", "2": "python", "3": "ts", "4": "rust", "5": "later"}

MIT_LICENSE = """MIT License

Copyright (c) {year} {author}

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
"""


class DevctlError(Exception):
    """利用者に説明できる失敗。トレースバックを出さず終了コード 1 にする。"""


# 不正なパスでは、OSError のほかに RuntimeError（リンクの循環など）や ValueError も起こる。
HANDLED_ERRORS = (DevctlError, OSError, RuntimeError, ValueError)


def info(message):
    print(f"[情報] {message}")


def warn(message):
    print(f"[警告] {message}", file=sys.stderr)


# --- パスとファイル操作 ------------------------------------------------------


def expand_user(value):
    """先頭の ~ を展開する。存在しないユーザー名は説明できるエラーにする。"""
    try:
        return Path(value).expanduser()
    except (RuntimeError, ValueError) as exc:
        raise DevctlError(f"パスを解決できません: {value}（{exc}）") from exc


def resolve_directory(path):
    """実在するディレクトリなら解決済みのパスを返し、そうでなければ None を返す。

    resolve は `missing/..` や `file/..` を、リンク先の中も含めて字句だけで打ち消し、別の場所を
    返すことがある。そのため、解決する前のパスを OS に問い合わせて確かめる。OS も `..` を
    先に打ち消すことがあるので（Windows）、`..` の直前までのパスも先頭から順に調べる。
    """
    parts = path.parts
    parents = [Path(*parts[:index]) for index, part in enumerate(parts) if part == ".."]
    return path.resolve() if all(os.path.isdir(p) for p in (*parents, path)) else None


def resolve_root(value):
    """--root、または省略時はこのファイルの位置からワークスペースルートを求める。"""
    if value is None:
        return Path(__file__).resolve().parent.parent
    if not value.strip():
        raise DevctlError("--root のパスが空です")
    root = resolve_directory(expand_user(value))
    if root is None:
        raise DevctlError(f"ワークスペースルートが見つかりません: {value}")
    return root


def is_inside(path, root):
    """path が root の配下（root 自身は含まない）なら True。どちらも解決済みで渡す。"""
    return root in path.parents


def require_inside(root, path):
    """書き込み先の実体がルート配下にあることを確かめる。途中のリンクも解決して調べる。"""
    actual = path.resolve()
    if not is_inside(actual, root):
        raise DevctlError(f"ワークスペースルート外を指すため書き込めません: {path} -> {actual}")


def require_real(base, relative, directory=True):
    """管理用のパスが、リンクを介さず base 直下の実体であることを確かめる。

    base は解決済みで、ルート配下にあること。未作成なら問題なしとする。
    Windows のジャンクションは is_symlink で分からないため、解決後のパスも比べる。
    """
    path = base / relative
    if not os.path.lexists(path):
        return
    actual = path.resolve()
    if path.is_symlink() or os.path.normcase(actual) != os.path.normcase(path):
        raise DevctlError(f"リンクを経由するため安全に書き込めません: {path} -> {actual}")
    if not (path.is_dir() if directory else path.is_file()):
        kind = "ディレクトリ" if directory else "ファイル"
        raise DevctlError(f"{kind}ではないため使用できません: {path}")
    if not directory and path.stat().st_nlink > 1:
        raise DevctlError(f"ハードリンクされたファイルには安全に書き込めません: {path}")


def resolve_project(root, value):
    """既存プロジェクトのパスを、ルート基準、CWD 基準の順で解決する。

    `.` をプロジェクト内で指定した場合にルートと取り違えないよう、ルート自身は候補から外す。
    """
    if not value.strip():
        raise DevctlError("プロジェクトパスが空です")
    given = expand_user(value)
    # given が絶対パスなら、どちらの結合結果も given 自身になる。
    candidates = (resolve_directory(root / given), resolve_directory(Path.cwd() / given))
    found = [p for p in candidates if p is not None]
    for candidate in found:
        if is_inside(candidate, root):
            return candidate
    if not found:
        raise DevctlError(f"プロジェクトが見つかりません: {value}")
    if root in found:
        raise DevctlError(
            f"ワークスペースルート自身はプロジェクトとして指定できません: {value}"
            "（ルートの整備は bootstrap、検査はパスなしの doctor を使ってください）")
    raise DevctlError(f"ワークスペースルート外は対象にできません: {found[0]}")


def resolve_managed_project(root, value):
    """AGENTS.md を持つ既存プロジェクトだけを受け付ける。"""
    project = resolve_project(root, value)
    if not (project / "AGENTS.md").is_file():
        raise DevctlError(f"AGENTS.md がないため、プロジェクトとして扱えません: {project}")
    return project


def resolve_new_file(root, value, option):
    """新しく作るファイルのパスを CWD 基準で解決する。

    ルート内のリンクを1つでも経由するパス、ルート外、既存の実体を拒否する。`..` で打ち消される
    リンクも見逃さないよう、先頭から1要素ずつ調べる。ルートより上のリンクは、ルート自体の
    別名（macOS の /tmp など）であり得るため、辿ってよい。
    """
    if not value.strip():
        raise DevctlError(f"{option} のパスが空です")
    given = Path.cwd() / expand_user(value)
    current = Path(given.anchor)
    names = given.parts[1:]
    for index, name in enumerate(names):
        if name == "..":
            current = current.parent
            continue
        path = current / name
        last = index == len(names) - 1
        if not os.path.lexists(path):
            if last and is_inside(path, root):
                return path
            reason = ("親ディレクトリがありません" if is_inside(path, root)
                      else "ワークスペースルート外には出力できません")
            raise DevctlError(f"{option}: {reason}: {value}")
        actual = path.resolve()
        # Windows のジャンクションは is_symlink で分からないため、解決後のパスも比べる。
        linked = path.is_symlink() or os.path.normcase(actual) != os.path.normcase(path)
        if linked and is_inside(path, root):
            raise DevctlError(f"{option}: リンクを経由するパスには出力できません: {path}")
        if last:
            break
        if not actual.is_dir():
            raise DevctlError(f"{option}: 親がディレクトリではありません: {path}")
        current = actual
    raise DevctlError(f"{option}: 既に存在するため上書きしません: {value}")


def require_live_log(base):
    """ログのパスが、base 直下の実体か未作成であることを確かめる。"""
    for directory in (LIVE_LOG.parent.parent, LIVE_LOG.parent):
        require_real(base, directory)
    require_real(base, LIVE_LOG, directory=False)


def require_distinct_outputs(outputs):
    """出力先が互いに、またはログやその親と重ならないことを確かめる。

    大文字と小文字や Unicode の正規化形の違いを区別しない環境では、別の表記が同じファイルを指す。
    """
    def key(path):
        return tuple(unicodedata.normalize("NFC", part).casefold() for part in path.parts)

    seen = []
    for label, path in outputs:
        for other, other_key in seen:
            shorter, longer = sorted((key(path), other_key), key=len)
            if longer[:len(shorter)] == shorter:
                raise DevctlError(f"{label} と {other} の出力先が衝突しています: {path}")
        seen.append((label, key(path)))


def remove_path(path):
    """ファイル、リンク、ディレクトリを削除する。リンクの参照先には触れない。"""
    if os.path.islink(path) or not os.path.isdir(path):
        os.unlink(path)
        return

    def retry_writable(function, target, _error):
        # chmod はリンク先の権限を変えてしまうため、リンクの削除失敗はそのまま報告する。
        if os.path.islink(target):
            raise
        # Windows では Git オブジェクトなどの読み取り専用ファイルが削除を妨げる。
        os.chmod(target, stat.S_IWRITE)
        function(target)

    # onerror は Python 3.12 で非推奨になり、onexc に置き換わった。
    handler = "onexc" if sys.version_info >= (3, 12) else "onerror"
    shutil.rmtree(path, **{handler: retry_writable})


def replace_path(dest, build, backup=None):
    """build(一時パス) で新しい実体を作り、完成後に dest と入れ替える。

    作成に失敗しても既存の dest は残る。backup を渡すと、古い実体を削除せず退避する。
    """
    token = uuid.uuid4().hex[:8]
    fresh = dest.with_name(f".{dest.name}.{token}.new")
    old = dest.with_name(f".{dest.name}.{token}.old")
    try:
        build(fresh)
        had_old = os.path.lexists(dest)
        if had_old:
            os.rename(dest, old)
        try:
            os.rename(fresh, dest)
        except OSError:
            if had_old:
                os.rename(old, dest)
            raise
    finally:
        if os.path.lexists(fresh):
            remove_path(fresh)
    if had_old:
        if backup is None:
            remove_path(old)
        else:
            backup.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(old), str(backup))
            warn(f"内容の異なる既存の {dest.name} を退避しました: {backup}")


def write_atomic_bytes(dest, payload):
    """同一ディレクトリの一時ファイルから os.replace でアトミックに置換する。"""
    dest.parent.mkdir(parents=True, exist_ok=True)
    fresh = dest.with_name(f".{dest.name}.{uuid.uuid4().hex[:8]}.tmp")
    try:
        fresh.write_bytes(payload)
        os.replace(fresh, dest)
    finally:
        if os.path.lexists(fresh):
            os.unlink(fresh)


def backup_path(base, relative):
    """上書き前の実体を退避する、重複しないパスを返す。"""
    stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    return base / BACKUPS / f"{stamp}-{uuid.uuid4().hex[:6]}" / relative


def same_content(left, right):
    """2つのファイル、またはディレクトリの中身が一致すれば True。"""
    def contents(path):
        if path.is_file():
            return path.read_bytes()
        return {p.relative_to(path): p.read_bytes() if p.is_file() else None
                for p in path.rglob("*")}
    return contents(left) == contents(right)


def place(source, dest, mode, backup=None):
    """source を dest に相対リンクまたはコピーで置き、使った方式を返す。

    auto だけが、リンクを作れない環境でコピーに切り替わる。
    """
    def link(path):
        try:
            relative = os.path.relpath(source, dest.parent)
        except ValueError as exc:  # Windows でドライブが異なる場合
            raise OSError(str(exc)) from exc
        os.symlink(relative, path, target_is_directory=source.is_dir())

    def copy(path):
        if source.is_dir():
            shutil.copytree(source, path)
        else:
            shutil.copyfile(source, path)

    if mode != "copy":
        try:
            replace_path(dest, link, backup)
            return "symlink"
        except (OSError, NotImplementedError) as exc:
            if mode == "symlink":
                raise DevctlError(
                    f"symlink を作成できません: {dest}（{exc or type(exc).__name__}）。"
                    "--skill-mode auto または copy を指定してください") from exc
    replace_path(dest, copy, backup)
    return "copy"


# --- Git ---------------------------------------------------------------------


def run_git(cwd, *args, check=True):
    """Git を非対話で実行する。

    フックなどから呼ばれた場合に別のリポジトリを操作しないよう、対象を差し替える
    環境変数は引き継がない。
    """
    env = {k: v for k, v in os.environ.items() if k not in (
        "GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_COMMON_DIR",
        "GIT_OBJECT_DIRECTORY", "GIT_NAMESPACE", "GIT_PREFIX")}
    try:
        result = subprocess.run(
            ["git", *args], cwd=str(cwd), env=env, stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            encoding="utf-8", errors="replace")
    except FileNotFoundError as exc:
        raise DevctlError("git コマンドが見つかりません。インストールしてください") from exc
    if check and result.returncode != 0:
        detail = (result.stderr or result.stdout).strip()
        raise DevctlError(f"git {' '.join(args[:3])} に失敗しました: {detail}")
    return result


def git_config(cwd, key):
    """Git 設定値を返す。未設定なら空文字列。"""
    return run_git(cwd, "config", "--get", key, check=False).stdout.strip()


def list_files(project, paths, *options):
    """paths を対象に、git ls-files の結果をパスの一覧で返す。"""
    output = run_git(project, "ls-files", "-z", *options, "--", *paths).stdout
    return [path for path in output.split("\0") if path]


def tracked_forbidden_paths(project):
    """Git に登録してはいけないパスのうち、追跡中（ステージ済みを含む）のものを返す。"""
    return list_files(project, UNTRACKED_PATHS)


def exposed_forbidden_paths(project):
    """Git に登録してはいけないパスのうち、ignore から漏れた未追跡のものを返す。"""
    return list_files(project, UNTRACKED_PATHS, "--others", "--exclude-standard")


def untracked_required_paths(project):
    """必ず追跡するファイルのうち、Git のインデックスにないものを返す。"""
    tracked = set(list_files(project, REQUIRED_TRACKED))
    return [path for path in REQUIRED_TRACKED if path not in tracked]


def create_initial_commit(project, verify, author):
    """LICENSE を加えて初回コミットを作成する。author が空なら Git の user.name を使う。

    他者のリポジトリに書かないよう、書き込む前に毎回 verify を呼ぶ。
    """
    def git(*args):
        verify()
        run_git(project, *args)

    git("init", "--quiet")
    # 名義は作成先によって変わることがある（includeIf など）ため、init の後に調べる。
    holder = " ".join((author or git_config(project, "user.name")).split())
    text = MIT_LICENSE.format(year=datetime.date.today().year,
                              author=holder or "Project Contributors")
    verify()
    with open(project / "LICENSE", "xb") as file:  # 既にあれば上書きせず失敗する
        file.write(text.encode("utf-8"))
    git("add", "--", ".")
    # 利用者個人の除外設定（core.excludesFile など）に一致しても、必須ファイルは登録する。
    # 強制するのは列挙したファイルだけなので、.local/ などは除外されたままになる。
    git("add", "--force", "--", *REQUIRED_TRACKED)
    tracked = tracked_forbidden_paths(project)
    if tracked:
        raise DevctlError(f"Git 管理外のはずのファイルが登録されました: {', '.join(tracked)}")
    # 未設定の項目だけを補い、利用者の設定は上書きしない。
    identity = []
    for key, fallback in (("user.name", "AI Dev Pipeline"), ("user.email", "devctl@local")):
        if not git_config(project, key):
            identity += ["-c", f"{key}={fallback}"]
    git(*identity, "commit", "--quiet", "-m",
        "chore: initial project setup with AI-driven development config")
    verify()


# --- スキル同期 --------------------------------------------------------------


def shared_skills(root):
    """SKILL.md を持つ共有スキルのディレクトリを名前順に返す。1件もなければ失敗とする。"""
    source = root / "shared" / "skills"
    if not source.is_dir():
        raise DevctlError(f"共有スキルのディレクトリがありません: {source}")
    skills = sorted((p for p in source.iterdir() if (p / "SKILL.md").is_file()),
                    key=lambda p: p.name)
    if not skills:
        raise DevctlError(f"有効な共有スキル（SKILL.md を持つディレクトリ）がありません: {source}")
    return skills


def read_manifest(base):
    """前回コピーしたスキル名の集合を返す。記録がない、または壊れていれば空。"""
    try:
        data = json.loads((base / MANIFEST).read_text(encoding="utf-8"))
        return set(data["skills"]) if data["mode"] == "copy" else set()
    except (OSError, ValueError, KeyError, TypeError):
        return set()


def is_direct_legacy_link(root, path):
    """symlink の path が、他のリンクを経由せず現在の shared/skills を指せば True。

    解決結果だけを比べると、独自の中継リンクも旧構成と誤認する。そのため、リンク先を
    1要素ずつ辿って途中のリンクを調べる。判定できない場合は独自リンクとして保護する。
    """
    try:
        parent = path.parent
        if os.path.normcase(parent.resolve()) != os.path.normcase(parent):
            return False
        destination = os.readlink(path)
        # Windows の readlink は、絶対パスに拡張長の接頭辞を付けて返す。
        if destination.startswith("\\\\?\\UNC\\"):
            destination = "\\\\" + destination[8:]
        elif destination.startswith("\\\\?\\"):
            destination = destination[4:]
        target = Path(destination)
        current = parent / target.anchor
        for part in target.parts[1:] if target.anchor else target.parts:
            # ここまでにリンクがないので、`..` は字句どおりの親と一致する。
            current = current.parent if part == ".." else current / part
            if current.is_symlink():
                return False
        # ジャンクションは is_symlink で分からないため、解決後のパスも比べる。
        if os.path.normcase(current.resolve()) != os.path.normcase(current):
            return False
        # shared/skills 自体がリンクだと、その実体を指す独自リンクも samefile では一致する。
        source = root / "shared" / "skills"
        return (os.path.normcase(current) == os.path.normcase(source)
                and os.path.samefile(path, source))
    except (OSError, RuntimeError, ValueError):
        return False


def require_legacy_link(root, path):
    """解除してよい旧一括リンクであることを確かめる。"""
    if not is_direct_legacy_link(root, path):
        raise DevctlError(
            f"独自のリンクのため変更しません: {path} -> {os.readlink(path)}"
            "（自動で移行できるのは、共有スキルを直接指す旧構成のリンクだけです。"
            "不要なら手動で削除してから再実行してください）")


def check_sync_paths(base, root):
    """同期で書き込む全パスを、最初の書き込みより前に検査する。

    リンクを辿って base の外を書き換えないための境界。配布先そのものが旧構成の一括リンクか
    通常ファイルの場合は、中を辿らず prepare_skill_directories で移行する。
    """
    targets = (*SKILL_TARGETS, LEGACY_CODEX_SKILLS)
    for directory in (*(target.parent for target in targets), MANIFEST.parent, BACKUPS):
        require_real(base, directory)
    require_real(base, MANIFEST, directory=False)
    for target in targets:
        path = base / target
        if path.is_symlink():
            require_legacy_link(root, path)
        elif not path.is_file():
            require_real(base, target)


def prepare_skill_directories(base, root):
    """旧構成の一括リンクを解除し、スキル単位で置ける通常ディレクトリを用意する。

    一括リンクの中へ書き込むと共有元を壊すため、必ず配布より先に行う。
    """
    for target in (*SKILL_TARGETS, LEGACY_CODEX_SKILLS):
        path = base / target
        if path.is_symlink():
            require_legacy_link(root, path)  # 検査後に差し替えられたリンクを消さない
            os.unlink(path)
            info(f"旧構成の一括リンクを解除しました: {path}")
        elif path.is_file():
            # core.symlinks=false の Git は、リンクをパス文字列だけのファイルとして展開する。
            backup = backup_path(base, target)
            backup.parent.mkdir(parents=True)
            shutil.move(str(path), str(backup))
            warn(f"ファイルになっていた旧リンクを退避しました: {path} -> {backup}")
    for target in SKILL_TARGETS:
        (base / target).mkdir(parents=True, exist_ok=True)


def remove_stale_links(base, root):
    """共有元から消えたスキルを指す、切れたリンクだけを取り除く。"""
    source = root / "shared" / "skills"
    for target in SKILL_TARGETS:
        for path in (base / target).iterdir():
            if not path.is_symlink() or path.exists():
                continue
            pointed = Path(os.path.normpath(path.parent / os.readlink(path)))
            if pointed.parent == source:
                os.unlink(path)
                info(f"廃止された共有スキルのリンクを削除しました: {path}")


def sync_skills(root, base, mode, quiet=False):
    """共有スキルを base の両配布先に置く。共有元にない独自スキルには触れない。

    より大きな処理の途中で呼ぶ場合は、quiet で完了の表示を省く。
    """
    skills = shared_skills(root)
    check_sync_paths(base, root)
    prepare_skill_directories(base, root)
    remove_stale_links(base, root)
    recorded = read_manifest(base)
    used = set()
    for target in SKILL_TARGETS:
        for source in skills:
            dest = base / target / source.name
            backup = None
            # 前回のコピーは更新対象。記録がなく内容も違う実体は、念のため退避して置き換える。
            if (os.path.lexists(dest) and not dest.is_symlink()
                    and source.name not in recorded and not same_content(source, dest)):
                backup = backup_path(base, target / source.name)
            used.add(place(source, dest, mode, backup))
    manifest = base / MANIFEST
    result = "copy" if "copy" in used else "symlink"
    if result == "copy" or manifest.is_file():
        data = {"version": 1, "mode": result, "skills": [p.name for p in skills]}
        payload = (json.dumps(data, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
        write_atomic_bytes(manifest, payload)
    if result == "copy" and mode == "auto":
        warn("symlink を作成できないためコピーで配置しました。共有スキルの更新後は"
             " sync-skills を再実行してください")
    if not quiet:
        info(f"共有スキル {len(skills)} 件を同期しました（{result}）: {base}")


def command_sync_skills(args):
    root = resolve_root(args.root)
    if args.all and args.project_path is not None:
        raise DevctlError("<project_path> と --all は同時に指定できません")
    if not args.all and args.project_path is None:
        raise DevctlError("同期対象の <project_path> または --all を指定してください")
    shared_skills(root)  # 資材不足なら、--all の対象ごとではなくここで1回だけ報告する
    if not args.all:
        sync_skills(root, resolve_project(root, args.project_path), args.skill_mode)
        return 0

    failed = count = 0
    for container in SYNC_ALL_CONTAINERS:
        parent = root / container
        for path in sorted(parent.iterdir()) if parent.is_dir() else ():
            if path.name.startswith(STAGING_PREFIX):  # new-project が生成中のもの
                continue
            if not path.is_dir() or not any((path / m).exists() for m in ("AGENTS.md", ".git")):
                continue
            count += 1
            # 1件の失敗で残りを止めず、最後に終了コードで知らせる。
            try:
                project = resolve_project(root, str(path))
                # external などへのリンクを置いて、対象外の実体を書き換えないようにする。
                if not any(is_inside(project, root / c) for c in SYNC_ALL_CONTAINERS):
                    raise DevctlError(
                        f"実体が --all の対象外にあります: {project}（個別に指定してください）")
                sync_skills(root, project, args.skill_mode)
            except HANDLED_ERRORS as exc:
                failed += 1
                print(f"エラー: {path}: {exc}", file=sys.stderr)
    info(f"対象 {count} 件、失敗 {failed} 件")
    return 1 if failed else 0


# --- new-project -------------------------------------------------------------


def validate_project_name(value):
    """`<category>/<project_name>` を検査して2要素を返す。

    Path は `a//b` や `./a` を正規化して問題を隠すため、生の文字列を調べる。
    """
    usage = "<category>/<project_name> の2階層で指定してください（例: my-oss/demo-app）"
    if "\\" in value:
        raise DevctlError(f"プロジェクト名に \\ は使えません: {value!r}。{usage}")
    segments = value.split("/")
    if len(segments) != 2 or not all(segments):
        raise DevctlError(f"プロジェクト名の形式が不正です: {value!r}。{usage}")
    for segment in segments:
        if segment.startswith("."):
            raise DevctlError(f"`.` で始まる名前は使えません: {segment!r}")
        if segment[-1] in ". ":
            raise DevctlError(f"末尾がドットまたは空白の名前は使えません: {segment!r}")
        bad = [c for c in segment if c in WINDOWS_FORBIDDEN or ord(c) < 32 or ord(c) == 127]
        if bad:
            raise DevctlError(f"使用できない文字 {bad[0]!r} が含まれています: {segment!r}")
        if segment.split(".")[0].rstrip(" ").upper() in WINDOWS_RESERVED:
            raise DevctlError(f"Windows の予約名は使えません: {segment!r}")
    return segments


def check_destination(root, category, name):
    """作成先がルート内にあり、まだ存在しないことを確かめてパスを返す。"""
    parent = root / category
    if os.path.lexists(parent):
        if not parent.is_dir():
            raise DevctlError(f"カテゴリがディレクトリではありません: {parent}")
        require_inside(root, parent)
    project = parent / name
    if os.path.lexists(project):
        raise DevctlError(f"既に存在するため作成できません: {project}")
    return project


def ask(question, default):
    """1行の入力を求める。空なら既定値。"""
    try:
        return input(f"[入力] {question}: ").strip() or default
    except EOFError as exc:
        raise DevctlError(
            "標準入力を読めません。対話せずに作成する場合は --non-interactive を"
            "指定してください") from exc


def ask_choice(question, choices, aliases, default):
    """番号または名前で選ばせる。空なら既定値、無効な値なら聞き直す。"""
    for number, key in aliases.items():
        print(f"  {number}) {key}")
    while True:
        answer = ask(f"{question}（番号または名前、空欄で未設定）", "")
        if not answer:
            return default
        key = aliases.get(answer, answer)
        if key in choices:
            return choices[key]
        print("一覧の番号または名前を入力してください")


def collect_values(args, name):
    """テンプレートに埋め込む値を、オプション、対話、既定値の順に決める。"""
    def text(option, question, default):
        if option is not None:
            return option.replace("\r\n", "\n") if option.strip() else default
        return default if args.non_interactive else ask(question, default)

    def choice(option, question, choices, aliases):
        if option is not None:
            return choices[aliases.get(option, option)]
        if args.non_interactive:
            return UNSET
        return ask_choice(question, choices, aliases, UNSET)

    return {
        "PROJECT_NAME": name,
        "PROJECT_DESCRIPTION": text(args.description, "プロジェクトの説明", "（説明未設定）"),
        "TECH_STACK": text(args.tech_stack, "技術スタック（例: Python, TypeScript）", UNSET),
        "SKILL_LEVEL": choice(args.skill_level, "この技術領域のスキルレベル",
                              SKILL_LEVELS, SKILL_LEVEL_ALIASES),
        "NAMING_CONVENTIONS": choice(args.naming, "主要言語の命名規約",
                                     NAMING_STYLES, NAMING_ALIASES),
        "CURRENT_PHASE": text(args.phase, "現在のフェーズ", "初期セットアップ完了"),
        "REQUIREMENTS": text(args.requirements, "必要環境（例: Python 3.11+）",
                             "（後で記載する）"),
    }


def render_files(root, values):
    """生成するファイルを {相対パス: バイト列} としてメモリ上に組み立てる。

    テンプレートの不備や文字コードの問題を、ディレクトリ作成前に見つけるため。
    LICENSE は作成先の Git 名義が必要なので、create_initial_commit で作る。
    """
    templates = root / ".devconfig" / "templates"
    files = {}
    for template, output in TEMPLATE_OUTPUTS.items():
        path = templates / template
        if not path.is_file():
            raise DevctlError(f"テンプレートが見つかりません: {path}")

        def substitute(match, template=template):
            if match.group(1) not in values:
                raise DevctlError(f"{template} に未定義の項目があります: {match.group(0)}")
            return values[match.group(1)]

        # 関数で1回だけ置換するので、値の中の \ や波括弧は解釈されない。
        text = path.read_bytes().decode("utf-8-sig").replace("\r\n", "\n")
        if template.startswith("roles/") and not text.strip():
            raise DevctlError(f"ロール規約のテンプレートが空です: {path}")
        files[output] = PLACEHOLDER.sub(substitute, text).encode("utf-8")
    for directory in KEEP_DIRECTORIES:
        files[f"{directory}/.gitkeep"] = b""
    return files


@contextlib.contextmanager
def guard_directory(path, remove=None, moved_to=None):
    """ディレクトリ path の実体を記録し、今もその実体かを調べる関数 is_same を渡す。

    remove を渡すと、処理が失敗したときに path を取り除く。兄弟の moved_to へ移動した後なら、
    path に戻してから取り除く。別の実体に入れ替わっていれば、他者の成果物を消さないよう
    何も削除しない。
    """
    # 開いている間は inode 番号が再利用されないので、削除後に作り直された別物とも区別できる。
    # Windows ではディレクトリを開けないが、NTFS のファイル ID はすぐには再利用されない。
    try:
        descriptor = os.open(path, os.O_RDONLY)
    except OSError:
        descriptor = None
    try:
        identity = os.stat(path) if descriptor is None else os.fstat(descriptor)
        location = os.path.realpath(path)

        def is_same(candidate=path):
            expected = (location if candidate == path
                        else os.path.join(os.path.dirname(location), candidate.name))
            try:
                # stat はリンクを辿るため、リンクへの差し替えは解決後のパスで見分ける。
                return (os.path.samestat(identity, os.stat(candidate))
                        and os.path.realpath(candidate) == expected)
            except OSError:
                return False

        try:
            yield is_same
        except BaseException:
            if remove is not None:
                try:
                    if moved_to is not None and is_same(moved_to):
                        os.rename(moved_to, path)
                    if is_same():
                        remove(path)
                    else:
                        warn(f"作成後に移動または差し替えられたため、後始末をしていません: {path}")
                except OSError as exc:
                    warn(f"作成したディレクトリを削除できませんでした: {path}（{exc}）")
            raise
    finally:
        if descriptor is not None:
            os.close(descriptor)


def publish(staging, project):
    """完成した staging を project へ移す。既に何かあれば、空でも上書きせず失敗する。"""
    try:
        if os.name == "nt":
            os.rename(staging, project)
            return
        # POSIX の rename は空ディレクトリを置き換えてしまうため、先に mkdir で場所を確保する。
        project.mkdir()
        with guard_directory(project, os.rmdir):
            os.rename(staging, project)
    except FileExistsError as exc:
        raise DevctlError(f"既に存在するため作成できません: {project}") from exc


def build_project(root, project, files, skill_mode, author, category_is_same):
    """兄弟の一時ディレクトリで files とスキルを用意し、project へ移してから初回コミットを行う。

    作成先を他者が同時に使っても混ざらないよう、用意が済むまで project には何も書かない。
    Git は、最終的なパスに対する利用者の設定（includeIf など）を反映するため、移動後に実行する。
    """
    # 相対リンクが移動後も有効なように、project と同じ階層に置く。
    staging = project.with_name(STAGING_PREFIX + uuid.uuid4().hex[:12])
    staging.mkdir()
    with guard_directory(staging, remove_path, moved_to=project) as is_ours:
        def require_ours(path):
            if not (category_is_same() and is_ours(path)):
                raise DevctlError(f"生成中に移動または差し替えられたため中止しました: {project}")

        for directory in PROJECT_DIRECTORIES:
            require_ours(staging)  # 失われた staging を、parents=True が作り直すのを防ぐ
            (staging / directory).mkdir(parents=True, exist_ok=True)
        for relative, content in files.items():
            (staging / relative).write_bytes(content)
        sync_skills(root, staging.resolve(), skill_mode, quiet=True)
        require_ours(staging)
        publish(staging, project)
        create_initial_commit(project, lambda: require_ours(project), author)


def command_new_project(args):
    # argparse の既定では後の値が黙って採用されるため、すべて受け取ってから拒否する。
    if args.team and len(args.team) > 1:
        raise DevctlError("--team は1回だけ指定してください（1席ずつの変更には --assign を使います）")
    root = resolve_root(args.root)
    category, name = validate_project_name(args.name)
    project = check_destination(root, category, name)
    seats = team.compose(args.team[0] if args.team else team.STANDARD,
                         team.parse_assignments(args.assign))
    if shutil.which("git") is None:
        raise DevctlError("git コマンドが見つかりません。インストールしてください")
    shared_skills(root)  # 資材不足なら、入力を求める前に失敗させる
    values = collect_values(args, name)
    files = render_files(root, values)
    files[team.SHARED.as_posix()] = (team.to_json(seats) + "\n").encode("utf-8")

    # 事前の存在確認では、直後に他者が作った場合と区別できない。mkdir の成否で判断する。
    try:
        project.parent.mkdir()
        remove = os.rmdir  # 空のときだけ成功するので、中に他者の成果物があれば残る
    except FileExistsError:
        check_destination(root, category, name)  # 入力待ちの間に差し替えられた場合に備える
        remove = None
    with guard_directory(project.parent, remove) as category_is_same:
        build_project(root, project, files, args.skill_mode, args.author, category_is_same)
    info(f"プロジェクトを作成しました: {project}")
    info("次のステップ: AGENTS.md と docs/STATUS.md をプロジェクトに合わせて調整してください")
    info("3席の担当は devctl.py team show で確認できます")
    return 0


# --- team --------------------------------------------------------------------


def command_team_show(args):
    root = resolve_root(args.root)
    assignments = team.parse_assignments(args.assign)
    project = resolve_managed_project(root, args.project_path)
    seats, legacy = team.load(project, assignments)
    if legacy:
        warn(team.LEGACY_NOTICE)  # 標準エラーに出し、--json の出力には混ぜない
    print(team.to_json(seats) if args.json else team.describe(seats))
    return 0


# --- run / watch -------------------------------------------------------------


def split_child_command(argv):
    """run の引数を、最初の `--` で devctl 自身の引数と子コマンドに分ける。

    `--` の扱いは argparse の版によって異なるため、子の引数を argparse に渡さない。
    """
    if argv[:1] != ["run"] or "--" not in argv:
        return argv, None
    index = argv.index("--")
    return argv[:index], argv[index + 1:]


def poll_interval(value):
    """--poll-interval の値を、有限の正の数として読む。"""
    try:
        seconds = float(value)
    except ValueError:
        seconds = math.nan
    if not (math.isfinite(seconds) and seconds > 0):
        raise argparse.ArgumentTypeError(f"有限の正の数（秒）を指定してください: {value!r}")
    return seconds


def live_base(root, project_path):
    """ログを置く場所を返す。省略時はワークスペースルートとする。"""
    base = root if project_path is None else resolve_managed_project(root, project_path)
    require_live_log(base)
    return base


def command_run(args):
    root = resolve_root(args.root)
    if not args.child or not args.child[0]:
        raise DevctlError("実行するコマンドを -- の後に指定してください")
    if not args.task_id.strip():
        raise DevctlError("--task-id が空です")
    if args.handoff_out is not None and args.provider not in live.HANDOFFS:
        raise DevctlError(f"--handoff-out は {args.provider} に対応していません"
                          f"（対応: {', '.join(live.HANDOFFS)}）")
    base = live_base(root, args.project)
    outputs = {option: None if value is None else resolve_new_file(root, value, option)
               for option, value in (("--raw-out", args.raw_out),
                                     ("--handoff-out", args.handoff_out))}
    require_distinct_outputs([("イベントログ", base / LIVE_LOG),
                              *((k, v) for k, v in outputs.items() if v is not None)])
    handoff = outputs["--handoff-out"]
    return live.run(
        args.child, task_id=args.task_id, role=args.role, provider=args.provider,
        log_path=base / LIVE_LOG, raw_path=outputs["--raw-out"], handoff_path=handoff,
        verify_log=lambda: require_live_log(base),
        # 実行中に差し替えられたパスへ書かないよう、保存の直前にも調べる。
        verify_handoff=lambda: resolve_new_file(root, str(handoff), "--handoff-out"))


def command_watch(args):
    base = live_base(resolve_root(args.root), args.project_path)
    live.watch(base / LIVE_LOG, verify_log=lambda: require_live_log(base),
               from_start=args.from_start, once=args.once, interval=args.poll_interval,
               color=not args.no_color and sys.stdout.isatty())
    return 0


# --- bootstrap ---------------------------------------------------------------


def command_bootstrap(args):
    root = resolve_root(args.root)
    source = root / ".devconfig" / "global-rules.md"
    if not source.is_file():
        raise DevctlError(f"共通ルールが見つかりません: {source}")
    for name in RULE_FILES:
        path = root / name
        if path.is_dir() and not path.is_symlink():
            raise DevctlError(f"共通ルールの配置先がディレクトリです: {path}")
    for directory in STANDARD_DIRECTORIES:
        require_inside(root, root / directory)
    shared_skills(root)
    check_sync_paths(root, root)

    # ここまでの検査をすべて通過してから書き込みを始める。
    for directory in STANDARD_DIRECTORIES:
        (root / directory).mkdir(parents=True, exist_ok=True)
    for name in RULE_FILES:
        dest = root / name
        backup = None
        # 前回のコピーと手書きのファイルは区別できないため、内容が違えば退避して更新する。
        if dest.is_file() and not dest.is_symlink() and not same_content(source, dest):
            backup = backup_path(root, name)
        info(f"共通ルールを配置しました（{place(source, dest, args.skill_mode, backup)}）: {dest}")
    sync_skills(root, root, args.skill_mode)
    return 0


# --- doctor ------------------------------------------------------------------


class Report:
    """検査結果。error だけが終了コードに影響し、warning は表示に留める。"""

    def __init__(self):
        self.checks = []
        self.errors = []

    def add(self, name, errors=(), warnings=()):
        errors, warnings = list(errors), list(warnings)
        status = "error" if errors else "warning" if warnings else "ok"
        self.checks.append({"name": name, "status": status, "details": errors + warnings})
        self.errors.extend(errors)


def check_rule_files(report, base):
    report.add("rule-files", [f"必須ファイルがありません: {base / name}"
                              for name in RULE_FILES if not (base / name).is_file()])


def find_links(base, walk_errors):
    """base 配下の symlink を列挙する。リンク先と、再生成される領域の中は辿らない。"""
    def on_error(exc):
        target = getattr(exc, "filename", None) or base
        reason = getattr(exc, "strerror", None) or str(exc)
        walk_errors.append(f"ディレクトリを走査できません: {target}（{reason}）")

    for current, directories, names in os.walk(base, onerror=on_error):
        for name in directories + names:
            path = Path(current, name)
            if path.is_symlink():
                yield path
        directories[:] = [d for d in directories if d not in GENERATED_DIRECTORIES]


def check_links(report, links, extra_errors=()):
    links = list(links)
    report.add(
        "symlinks",
        list(extra_errors) + [f"壊れた symlink です: {p} -> {os.readlink(p)}"
                              for p in links if not p.exists()],
        [f"絶対パスの symlink です: {p} -> {os.readlink(p)}"
         for p in links if os.path.isabs(os.readlink(p))])


def skill_inventory(directory):
    """スキル配下の {相対パス: 種別} を返す。コピー時と同じく、リンクは参照先として扱う。"""
    entries = {}

    def visit(current, relative, ancestors):
        real = os.path.realpath(current)
        if real in ancestors:
            raise DevctlError(f"ディレクトリのリンクが循環しています: {current}")
        with os.scandir(current) as found:
            children = list(found)
        for child in children:
            path = relative / child.name
            if child.is_dir():
                entries[path] = "directory"
                visit(child.path, path, ancestors | {real})
            else:
                entries[path] = "file" if child.is_file() else "other"

    visit(directory, Path(), frozenset())
    return entries


def compare_skill(source, dest):
    """コピーと共有元の差を「種類: 相対パス」の一覧で返す。

    サイズや更新時刻が同じでも内容が違うことがあるため、常に全内容を比べる。
    """
    expected, actual = skill_inventory(source), skill_inventory(dest)
    differences = []
    for path in sorted(expected.keys() | actual.keys()):
        if path not in actual:
            kind = "不足"
        elif path not in expected:
            kind = "余分"
        elif expected[path] != actual[path] or expected[path] == "other":
            kind = "種別の違い"
        elif (expected[path] == "file"
              and (source / path).read_bytes() != (dest / path).read_bytes()):
            kind = "内容の違い"
        else:
            continue
        differences.append(f"{kind}: {path.as_posix()}")
    return differences


def check_skills(report, root, base):
    """共有スキルが両配布先に揃い、共有元と一致するかを調べる。独自スキルは対象外とする。"""
    errors, warnings = [], []
    try:
        skills = shared_skills(root)
    except HANDLED_ERRORS as exc:
        errors.append(str(exc))
        skills = []
    for target in (*SKILL_TARGETS, LEGACY_CODEX_SKILLS):
        parent = base / target
        if parent.is_symlink():
            if is_direct_legacy_link(root, parent):
                warnings.append(f"旧構成の一括リンクです。スキルを再同期してください: {parent}")
            else:
                errors.append("スキルの配布先が独自のリンクです: "
                              f"{parent} -> {os.readlink(parent)}")
            continue
        if target == LEGACY_CODEX_SKILLS:
            continue
        if not parent.is_dir():
            errors.append(f"スキルの配布先がありません。スキルを同期してください: {parent}")
            continue
        for source in skills:
            dest = parent / source.name
            try:
                if dest.is_symlink():
                    if not dest.exists() or not os.path.samefile(dest, source):
                        errors.append("共有スキルのリンクが共有元を指していません: "
                                      f"{dest} -> {os.readlink(dest)}")
                elif not dest.is_dir():
                    errors.append(f"共有スキルがありません: {dest}")
                elif not (dest / "SKILL.md").is_file():
                    errors.append(f"共有スキルに SKILL.md がありません: {dest}")
                else:
                    differences = compare_skill(source, dest)
                    if differences:
                        more = f" ほか {len(differences) - 3} 件" if len(differences) > 3 else ""
                        warnings.append(f"共有元と異なるコピーです: {dest}"
                                        f"（{'、'.join(differences[:3])}{more}）")
            except HANDLED_ERRORS as exc:
                errors.append(f"共有スキルを検査できません: {dest}（{exc}）")
    report.add("skills", errors, warnings)


def summarize_forbidden(message, paths):
    """禁止パスごとに1件へまとめる。大量のファイルが露出しても読めるようにする。"""
    for root in UNTRACKED_PATHS:
        found = [p for p in paths if p == root or p.startswith(root + "/")]
        if found:
            yield f"{message}: {root}（{len(found)} 件、例: {found[0]}）"


def has_agents_import(text):
    """Markdown のコードの外に、有効な @AGENTS.md の import があれば True。"""
    lines = []
    fence = None  # 開いているフェンスの (字下げなどの接頭辞, 記号列)
    for line in text.splitlines():
        if fence is None:
            opened = CODE_FENCE.match(line)
            # バッククォートのフェンスは、同じ行に別のバッククォートを含められない。
            if opened and not (opened.group(2)[0] == "`" and "`" in opened.group(3)):
                fence = opened.group(1), opened.group(2)
                line = ""
            lines.append(line)
            continue
        prefix, marker = fence
        body = line.lstrip(" \t>" if ">" in prefix else " \t")
        closing = body.rstrip()
        # 終了行は、開始行と同じ記号だけを同じ数以上並べた、深く字下げしていない行。
        if (len(closing) >= len(marker) and not closing.strip(marker[0])
                and len(line) - len(body) <= len(prefix) + 3):
            fence = None
    return bool(AGENTS_IMPORT.search(CODE_SPAN.sub("`", "\n".join(lines))))


def has_hardcoded_home(line):
    """URL の中を除き、固定ホームパスが行にあれば True。"""
    # JSON などでエスケープされた `\\` も、1つの区切りとして扱う。
    return bool(HARDCODED_PATH.search(URL.sub("URL", re.sub(r"\\+", "/", line))))


def check_team(report, project):
    """チーム設定とロール規約を調べる。旧形式は移行を強制せず、警告に留める。"""
    errors, warnings = [], []
    try:
        _, legacy = team.load(project)
        if legacy:
            warnings.append(team.LEGACY_NOTICE)
    except HANDLED_ERRORS as exc:
        errors.append(str(exc))
    report.add("team", errors, warnings)


def check_project(report, root, project):
    check_rule_files(report, project)
    check_team(report, project)
    check_skills(report, root, project)
    report.add("settings", warnings=[f"設定ファイルがありません: {project / name}"
                                     for name in PROJECT_SETTINGS
                                     if not (project / name).is_file()])
    claude = project / "CLAUDE.md"
    if claude.is_file():
        text = claude.read_text(encoding="utf-8-sig", errors="replace")
        report.add("agents-import", [] if has_agents_import(text) else
                   [f"@AGENTS.md の参照がありません: {claude}"])
    walk_errors = []
    links = list(find_links(project, walk_errors))
    check_links(report, links, walk_errors)
    # .git がなければ、上位リポジトリの追跡情報を誤って読まないよう検査しない。
    if (project / ".git").exists():
        try:
            errors = [
                *summarize_forbidden("Git に登録してはいけないパスです",
                                     tracked_forbidden_paths(project)),
                *summarize_forbidden("Git の除外設定から漏れています",
                                     exposed_forbidden_paths(project)),
            ]
            if not team.is_legacy(project):
                errors += [f"必須ファイルが Git に登録されていません: {path}"
                           for path in untracked_required_paths(project)]
        except HANDLED_ERRORS as exc:
            errors = [f"Git の追跡状態を検査できません: {exc}"]
        report.add("git-tracking", errors)


def check_workspace(report, root):
    check_rule_files(report, root)
    links = [root / name for name in RULE_FILES]
    scan_errors = []
    for target in SKILL_TARGETS:
        path = root / target
        links.append(path)
        if path.is_dir():
            try:
                links.extend(path.iterdir())
            except OSError as exc:
                scan_errors.append(f"ディレクトリを走査できません: {path}（{exc.strerror or exc}）")
    check_links(report, (p for p in links if p.is_symlink()), scan_errors)
    check_skills(report, root, root)

    schema = root / ".devconfig" / "schemas" / "handoff.schema.json"
    errors = []
    try:
        if not isinstance(json.loads(schema.read_text(encoding="utf-8-sig")), dict):
            errors.append(f"Handoff スキーマがオブジェクトではありません: {schema}")
    except (OSError, ValueError) as exc:
        errors.append(f"Handoff スキーマを読めません: {schema}（{exc}）")
    report.add("handoff-schema", errors)

    config = root / ".devconfig"
    errors = []
    paths = [p for p in (config / n for n in (
        "global-rules.md", "README.md", "new-project.sh", "new-project.ps1")) if p.is_file()]
    for directory in (config / "templates", root / "shared" / "skills"):
        if directory.is_dir():
            paths += sorted(p for p in directory.rglob("*")
                            if p.is_file() and p.name != ".DS_Store")
        else:
            errors.append(f"必須ディレクトリがありません: {directory}")
    for path in paths:
        text = path.read_text(encoding="utf-8-sig", errors="replace")
        for number, line in enumerate(text.splitlines(), 1):
            if has_hardcoded_home(line):
                errors.append(f"固定ホームパスが残っています: {path}:{number}")
    report.add("hardcoded-paths", errors)


def command_doctor(args):
    report = Report()
    try:
        root = resolve_root(args.root)
        if args.project_path is None:
            check_workspace(report, root)
        else:
            check_project(report, root, resolve_project(root, args.project_path))
    except HANDLED_ERRORS as exc:
        # --json の利用側が常に同じ形式で読めるよう、中断も結果として返す。
        report.add("doctor", [str(exc)])
    if args.json:
        # 端末の文字コードに左右されないよう ASCII で出力する。
        print(json.dumps({"ok": not report.errors, "checks": report.checks,
                          "errors": report.errors}, indent=2))
    else:
        for check in report.checks:
            print(f"[{check['status'].upper()}] {check['name']}")
            for detail in check["details"]:
                print(f"    {detail}")
        print(f"エラー {len(report.errors)} 件")
    return 1 if report.errors else 0


# --- エントリーポイント ------------------------------------------------------


class StoreOnce(argparse.Action):
    """同じオプションの繰り返しを拒否する。argparse の既定では、後の値が黙って採用される。"""

    def __call__(self, parser, namespace, values, option_string=None):
        if getattr(namespace, self.dest, None) is not None:
            parser.error(f"{option_string} は1回だけ指定してください")
        setattr(namespace, self.dest, values)


def build_parser():
    parser = argparse.ArgumentParser(
        prog="devctl.py", description="マルチエージェント開発ワークスペースの管理 CLI")
    commands = parser.add_subparsers(dest="command", metavar="<command>", required=True)

    def add_command(name, handler, summary, group=commands, **options):
        command = group.add_parser(name, help=summary, description=summary, **options)
        command.add_argument("--root", metavar="PATH",
                             help="ワークスペースルート（既定: .devconfig の親）")
        command.set_defaults(handler=handler)
        return command

    def add_skill_mode(command):
        command.add_argument("--skill-mode", choices=("auto", "symlink", "copy"),
                             default="auto", help="配置方式（既定: auto）")

    def add_assign(command, summary):
        command.add_argument("--assign", action="append", metavar="ROLE=PROVIDER",
                             help=f"{summary}。席ごとに繰り返し指定できる"
                                  f"（ROLE: {', '.join(team.ROLES)}。"
                                  f"PROVIDER: {', '.join(team.PROVIDERS)}）")

    new = add_command("new-project", command_new_project, "新規プロジェクトを作成する")
    new.add_argument("name", metavar="<category>/<project_name>")
    new.add_argument("--non-interactive", action="store_true",
                     help="入力を求めず、未指定の項目に既定値を使う")
    new.add_argument("--description", help="プロジェクトの説明")
    new.add_argument("--tech-stack", help="技術スタック")
    new.add_argument("--skill-level", choices=[*SKILL_LEVEL_ALIASES, *SKILL_LEVELS],
                     help="スキルレベル")
    new.add_argument("--naming", choices=[*NAMING_ALIASES, *NAMING_STYLES], help="命名規約")
    new.add_argument("--phase", help="初期フェーズ（docs/STATUS.md に記載）")
    new.add_argument("--requirements", help="必要環境")
    new.add_argument("--author", help="LICENSE の著作権者（既定: 作成先で有効な Git の user.name）")
    new.add_argument("--team", choices=[*team.PRESETS, team.CUSTOM], action="append",
                     help="3席の担当のプリセット（既定: standard）。1回だけ指定できる。"
                          "custom では3席すべてを --assign で指定する")
    add_assign(new, "プリセットの担当を変更する")
    add_skill_mode(new)

    team_parser = commands.add_parser("team", help="3席の担当を確認する",
                                      description="3席の担当を確認する")
    team_commands = team_parser.add_subparsers(
        dest="team_command", metavar="<team_command>", required=True)
    show = add_command("show", command_team_show,
                       "個人設定も反映した3席の担当を表示する（変更はしない）", team_commands)
    show.add_argument("project_path", metavar="<project_path>")
    add_assign(show, "今回の表示にだけ反映する（保存しない）")
    show.add_argument("--json", action="store_true",
                      help="解決済みの設定を team.json と同じ形式で出力する")

    sync = add_command("sync-skills", command_sync_skills, "共有スキルをプロジェクトへ配布する")
    sync.add_argument("project_path", nargs="?", metavar="<project_path>")
    sync.add_argument("--all", action="store_true",
                      help=f"{' と '.join(SYNC_ALL_CONTAINERS)} 直下の全プロジェクトを対象にする"
                           "（external は対象外。個別に指定する）")
    add_skill_mode(sync)

    add_skill_mode(add_command("bootstrap", command_bootstrap, "ワークスペース直下を整備する"))

    doctor = add_command("doctor", command_doctor, "健全性を検査する")
    doctor.add_argument("project_path", nargs="?", metavar="<project_path>",
                        help="省略時はワークスペース全体を検査する")
    doctor.add_argument("--json", action="store_true", help="結果を JSON で出力する")

    run = add_command(
        "run", command_run, "エージェントの CLI を実行し、進行状況をイベントログに記録する",
        allow_abbrev=False,
        usage="devctl.py run [--project PATH] --role ROLE --provider PROVIDER --task-id TASK_ID"
              " [--handoff-out PATH] [--raw-out PATH] [--root PATH] -- <command> [args...]",
        epilog="子の出力は表示しない。別の端末の devctl.py watch で確認する")
    run.add_argument("--project", action=StoreOnce, metavar="PATH",
                     help="ログを置くプロジェクト（既定: ワークスペースルート）")
    run.add_argument("--role", action=StoreOnce, required=True, choices=team.ROLES,
                     help="担当するロール")
    run.add_argument("--provider", action=StoreOnce, required=True, choices=team.PROVIDERS,
                     help="起動するサービス。出力の読み取り方を決める")
    run.add_argument("--task-id", action=StoreOnce, required=True, metavar="TASK_ID",
                     help="タスク ID")
    run.add_argument("--handoff-out", action=StoreOnce, metavar="PATH",
                     help=f"最終報告の JSON object だけを保存する新規ファイル"
                          f"（{' と '.join(live.HANDOFFS)} のみ）")
    run.add_argument("--raw-out", action=StoreOnce, metavar="PATH",
                     help="子の標準出力をそのまま保存する新規ファイル。機密情報を含むことがある")

    watch = add_command("watch", command_watch, "イベントログを表示する（変更はしない）",
                        allow_abbrev=False)
    watch.add_argument("project_path", nargs="?", metavar="<project_path>",
                       help="省略時はワークスペースルートのログを表示する")
    watch.add_argument("--from-start", action="store_true",
                       help="既存の行も先頭から表示する（既定: 追記分だけ）")
    watch.add_argument("--no-color", action="store_true", help="色を付けない")
    watch.add_argument("--once", action="store_true",
                       help="既存の行をすべて表示して終了する")
    watch.add_argument("--poll-interval", type=poll_interval, default=0.5, metavar="SEC",
                       help="ログを確認する間隔（既定: 0.5 秒）")
    return parser


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):
        # 日本語を表示できない端末でも、出力の失敗で処理を止めない。
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="replace")
    argv, child = split_child_command(sys.argv[1:] if argv is None else argv)
    args = build_parser().parse_args(argv)
    args.child = child
    try:
        return args.handler(args)
    except HANDLED_ERRORS as exc:
        print(f"エラー: {exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("中断しました", file=sys.stderr)
        return 130


if __name__ == "__main__":
    sys.exit(main())
