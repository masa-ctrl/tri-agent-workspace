"""チーム設定（3席の担当）の読み込み、検証、解決。

設定は、組込みの standard、共有（team.json）、個人（team.local.json）、今回の指定の順に重ねる。
どの層も、上位の指定で隠れる場合を含めて必ず検証する。ファイルへの書き込みと外部 AI の起動は
行わない。設定には私的な指示も書けるため、エラーにはファイルの内容や値を含めない。
"""

import json
import os
from pathlib import Path

ROLES = ("tech-lead", "implementer", "qa-spec-controller")
PROVIDERS = ("antigravity", "claude-code", "codex")
FIELDS = ("provider", "model", "prompt")

STANDARD = "standard"
CUSTOM = "custom"
# 担当は ROLES と同じ順に並べる。
PRESETS = {
    STANDARD: ("antigravity", "claude-code", "codex"),
    "claude-codex": ("codex", "claude-code", "codex"),
    "antigravity-claude": ("antigravity", "claude-code", "antigravity"),
    "antigravity-codex": ("antigravity", "codex", "antigravity"),
    "antigravity-only": ("antigravity",) * 3,
    "claude-only": ("claude-code",) * 3,
    "codex-only": ("codex",) * 3,
}

TEAM_DIR = Path(".tri-agent")
ROLES_DIR = TEAM_DIR / "roles"
SHARED = TEAM_DIR / "team.json"
LOCAL = Path(".local", "team.local.json")

LEGACY_NOTICE = (
    "旧形式のプロジェクトです（.tri-agent/ がありません）。team show の結果は standard を基にした"
    "参考値で、共有の担当は AGENTS.md のロール表が優先します。"
    "移行する場合は .devconfig/README.md の手順に従ってください")


class TeamError(ValueError):
    """利用者に説明できる、チーム設定の誤り。"""


# --- 割当の組み立て ----------------------------------------------------------


def merge(base, layer):
    """base に layer を重ねた新しい割当を返す。

    model は provider に固有なので、provider が変われば下位の model を引き継がない。
    prompt は席への指示なので、上書きされるまで残す。
    """
    merged = {role: dict(fields) for role, fields in base.items()}
    for role, fields in layer.items():
        seat = merged[role]
        if fields.get("provider", seat["provider"]) != seat["provider"]:
            seat.pop("model", None)
        seat.update(fields)
    return merged


def preset(name):
    return {role: {"provider": provider} for role, provider in zip(ROLES, PRESETS[name])}


def parse_assignments(values):
    """`ROLE=PROVIDER` の一覧を、設定の1層と同じ形に変換する。"""
    layer = {}
    for value in values or ():
        role, _, provider = value.partition("=")
        if role not in ROLES or provider not in PROVIDERS:
            raise TeamError(
                "--assign は ROLE=PROVIDER の形式で指定してください"
                f"（ROLE: {', '.join(ROLES)}。PROVIDER: {', '.join(PROVIDERS)}）")
        if role in layer:
            raise TeamError(f"--assign で同じロールを複数回指定できません: {role}")
        layer[role] = {"provider": provider}
    return layer


def compose(name, assignments):
    """新規プロジェクトの割当を、プリセット名と個別の指定から組み立てる。"""
    if name != CUSTOM:
        return merge(preset(name), assignments)
    missing = [role for role in ROLES if role not in assignments]
    if missing:
        raise TeamError("--team custom では3席すべてに --assign が必要です"
                        f"（不足: {', '.join(missing)}）")
    return assignments


# --- 検証と読み込み ----------------------------------------------------------


def check_object(value, label, allowed, required=()):
    if not isinstance(value, dict) or not value:
        raise TeamError(f"{label} は空でないオブジェクトにしてください")
    if any(key not in allowed for key in value):
        raise TeamError(f"{label} に未知のキーがあります。使えるキー: {', '.join(allowed)}")
    missing = [key for key in required if key not in value]
    if missing:
        raise TeamError(f"{label} に必須のキーがありません: {', '.join(missing)}")


def validate(data, complete):
    """設定1ファイル分を検証して roles を返す。complete なら3席すべての provider を求める。"""
    check_object(data, "最上位", ("version", "roles"), ("version", "roles"))
    # Python では True == 1 == 1.0 なので、型も調べる。
    if type(data["version"]) is not int or data["version"] != 1:
        raise TeamError("version は整数の 1 にしてください")
    roles = data["roles"]
    check_object(roles, "roles", ROLES, ROLES if complete else ())
    for role, fields in roles.items():
        label = f"roles.{role}"
        check_object(fields, label, FIELDS, ("provider",) if complete else ())
        for key, value in fields.items():
            if key == "provider":
                if value not in PROVIDERS:
                    raise TeamError(f"{label}.{key} は次から選んでください: {', '.join(PROVIDERS)}")
            elif not isinstance(value, str) or not value.strip():
                raise TeamError(f"{label}.{key} は空白だけではない文字列にしてください")
    return roles


def unique_keys(pairs):
    """重複キーを拒否する。json の既定では、後の値が黙って採用される。"""
    result = dict(pairs)
    if len(result) != len(pairs):
        raise TeamError("キーが重複しています")
    return result


def read_layer(path, complete):
    try:
        text = path.read_bytes().decode("utf-8-sig")
        return validate(json.loads(text, object_pairs_hook=unique_keys), complete)
    except TeamError as exc:
        reason = str(exc)
    except UnicodeDecodeError:
        reason = "UTF-8 ではありません"
    except json.JSONDecodeError as exc:
        reason = f"JSON の構文に誤りがあります: {exc.lineno} 行 {exc.colno} 列"
    except (ValueError, RecursionError):
        reason = "JSON として解釈できません"
    raise TeamError(f"チーム設定が不正です: {path}（{reason}）")


def is_present(path):
    """リンク切れも含めて存在すれば True。

    os.path.lexists は権限不足でも False を返し、設定を黙って無視することになるため使わない。
    """
    try:
        os.lstat(path)
    except FileNotFoundError:
        return False
    return True


def require_plain(project, relative, directory=False):
    """project（解決済み）の中に、リンクを介さない実体があることを確かめる。"""
    path = project / relative
    kind = "ディレクトリ" if directory else "ファイル"
    if not is_present(path):
        raise TeamError(f"必要な{kind}がありません: {path}")
    # Windows のジャンクションは is_symlink で分からないため、解決後のパスも比べる。
    if path.is_symlink() or os.path.normcase(path.resolve()) != os.path.normcase(path):
        raise TeamError(f"チーム設定とロール規約にリンクは使えません: {path}")
    if not (path.is_dir() if directory else path.is_file()):
        raise TeamError(f"{kind}ではありません: {path}")
    return path


def check_role_document(project, role):
    path = require_plain(project, ROLES_DIR / f"{role}.md")
    try:
        text = path.read_bytes().decode("utf-8-sig")
    except UnicodeDecodeError:
        raise TeamError(f"ロール規約が UTF-8 ではありません: {path}") from None
    if not text.strip():
        raise TeamError(f"ロール規約が空です: {path}")


def is_legacy(project):
    """チーム設定の導入前に作られたプロジェクトなら True。

    AGENTS.md がチーム設定を参照していれば、.tri-agent/ が失われた新形式なので含めない。
    """
    if is_present(project / TEAM_DIR):
        return False
    rules = project / "AGENTS.md"
    return not (rules.is_file() and SHARED.as_posix()
                in rules.read_text(encoding="utf-8-sig", errors="replace"))


def load(project, assignments=None):
    """プロジェクト（解決済みのパス）の割当を解決し、(割当, 旧形式か) を返す。"""
    legacy = is_legacy(project)
    if legacy:
        seats = preset(STANDARD)
    else:
        for directory in (TEAM_DIR, ROLES_DIR):
            require_plain(project, directory, directory=True)
        for role in ROLES:
            check_role_document(project, role)
        seats = read_layer(require_plain(project, SHARED), complete=True)
    if is_present(project / LOCAL.parent):
        require_plain(project, LOCAL.parent, directory=True)
        if is_present(project / LOCAL):
            seats = merge(seats, read_layer(require_plain(project, LOCAL), complete=False))
    return merge(seats, assignments or {}), legacy


# --- 出力 --------------------------------------------------------------------


def to_json(seats):
    """共有設定と同じ形の JSON を返す。端末の文字コードに左右されないよう ASCII にする。"""
    roles = {role: {key: seats[role][key] for key in FIELDS if key in seats[role]}
             for role in ROLES}
    return json.dumps({"version": 1, "roles": roles}, indent=2)


def quote(text):
    """1行の引用文字列にする。端末を操作する制御文字は、エスケープして表示する。"""
    return "".join(c if c.isprintable() else c.encode("unicode_escape").decode("ascii")
                   for c in json.dumps(text, ensure_ascii=False))


def describe(seats):
    """人が読むための一覧を返す。"""
    lines = []
    for role in ROLES:
        lines.append(f"{role}: {seats[role]['provider']}")
        lines += [f"    {key}: {quote(seats[role][key])}"
                  for key in ("model", "prompt") if key in seats[role]]
    services = len({seats[role]["provider"] for role in ROLES})
    lines += ["", f"サービス数: {services}",
              "重要の作業では3席を別々のセッションに分け、独立レビューは新規セッションで行ってください。"]
    if services < len(ROLES):
        lines.append("同じサービスが複数の席を担当します。起動時にロールを明示してください。"
                     "見落としが重なりやすいため、反例の確認を省かないでください。")
    if any("model" in seats[role] for role in ROLES):
        lines.append("model は記録だけです。実在の確認や切り替えは行いません。")
    return "\n".join(lines)
