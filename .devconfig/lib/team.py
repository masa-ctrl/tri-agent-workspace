"""Load, validate and resolve the team settings (who fills the three seats).

The layers apply in this order: the built-in standard, shared (team.json), personal
(team.local.json) and the current command. Every layer is always validated, even where a higher
one hides it. This module never writes files or starts an external AI. The settings can hold
private instructions, so errors never include file contents or values.
"""

import json
import os
from pathlib import Path

ROLES = ("tech-lead", "implementer", "qa-spec-controller")
PROVIDERS = ("antigravity", "claude-code", "codex")
FIELDS = ("provider", "model", "prompt")

STANDARD = "standard"
CUSTOM = "custom"
# Listed in the same order as ROLES.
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
    "This project uses the old format (no .tri-agent/). The team show result is only a reference "
    "based on standard. The role table in AGENTS.md takes precedence for the shared seats. "
    "To migrate, follow the steps in .devconfig/README.md")


class TeamError(ValueError):
    """An explainable mistake in the team settings."""


# --- Building assignments ----------------------------------------------------


def merge(base, layer):
    """Return a new assignment with layer applied over base.

    model belongs to a provider, so a lower-level model is dropped when the provider changes.
    prompt is an instruction for the seat, so it stays until it is overridden.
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
    """Convert a list of `ROLE=PROVIDER` to the same form as one settings layer."""
    layer = {}
    for value in values or ():
        role, _, provider = value.partition("=")
        if role not in ROLES or provider not in PROVIDERS:
            raise TeamError(
                "Use the form --assign ROLE=PROVIDER "
                f"(ROLE: {', '.join(ROLES)}. PROVIDER: {', '.join(PROVIDERS)})")
        if role in layer:
            raise TeamError(f"--assign can be given only once for each role: {role}")
        layer[role] = {"provider": provider}
    return layer


def compose(name, assignments):
    """Build the assignment of a new project from a preset name and single assignments."""
    if name != CUSTOM:
        return merge(preset(name), assignments)
    missing = [role for role in ROLES if role not in assignments]
    if missing:
        raise TeamError("--team custom requires --assign for all three seats "
                        f"(missing: {', '.join(missing)})")
    return assignments


# --- Validation and loading --------------------------------------------------


def check_object(value, label, allowed, required=()):
    if not isinstance(value, dict) or not value:
        raise TeamError(f"{label} must be a non-empty object")
    if any(key not in allowed for key in value):
        raise TeamError(f"{label} has an unknown key. Allowed keys: {', '.join(allowed)}")
    missing = [key for key in required if key not in value]
    if missing:
        raise TeamError(f"{label} is missing required keys: {', '.join(missing)}")


def validate(data, complete):
    """Validate one settings file and return roles. With complete, all seats need a provider."""
    check_object(data, "the top level", ("version", "roles"), ("version", "roles"))
    # True == 1 == 1.0 in Python, so check the type too.
    if type(data["version"]) is not int or data["version"] != 1:
        raise TeamError("version must be the integer 1")
    roles = data["roles"]
    check_object(roles, "roles", ROLES, ROLES if complete else ())
    for role, fields in roles.items():
        label = f"roles.{role}"
        check_object(fields, label, FIELDS, ("provider",) if complete else ())
        for key, value in fields.items():
            if key == "provider":
                if value not in PROVIDERS:
                    raise TeamError(f"{label}.{key} must be one of: {', '.join(PROVIDERS)}")
            elif not isinstance(value, str) or not value.strip():
                raise TeamError(f"{label}.{key} must be a string that is not blank")
    return roles


def unique_keys(pairs):
    """Reject duplicate keys. By default json silently keeps the last value."""
    result = dict(pairs)
    if len(result) != len(pairs):
        raise TeamError("duplicate key")
    return result


def read_layer(path, complete):
    try:
        text = path.read_bytes().decode("utf-8-sig")
        return validate(json.loads(text, object_pairs_hook=unique_keys), complete)
    except TeamError as exc:
        reason = str(exc)
    except UnicodeDecodeError:
        reason = "not UTF-8"
    except json.JSONDecodeError as exc:
        reason = f"JSON syntax error at line {exc.lineno}, column {exc.colno}"
    except (ValueError, RecursionError):
        reason = "cannot be read as JSON"
    raise TeamError(f"Invalid team settings: {path} ({reason})")


def is_present(path):
    """Return True if path exists, including a broken link.

    os.path.lexists is not used, because it also returns False on a permission error and the
    settings would then be ignored silently.
    """
    try:
        os.lstat(path)
    except FileNotFoundError:
        return False
    return True


def require_plain(project, relative, directory=False):
    """Require a real entry inside project (already resolved), not reached through a link."""
    path = project / relative
    kind = "directory" if directory else "file"
    if not is_present(path):
        raise TeamError(f"Required {kind} is missing: {path}")
    # is_symlink does not detect Windows junctions, so compare the resolved path too.
    if path.is_symlink() or os.path.normcase(path.resolve()) != os.path.normcase(path):
        raise TeamError(f"Team settings and role files cannot be links: {path}")
    if not (path.is_dir() if directory else path.is_file()):
        raise TeamError(f"Not a {kind}: {path}")
    return path


def check_role_document(project, role):
    path = require_plain(project, ROLES_DIR / f"{role}.md")
    try:
        text = path.read_bytes().decode("utf-8-sig")
    except UnicodeDecodeError:
        raise TeamError(f"The role file is not UTF-8: {path}") from None
    if not text.strip():
        raise TeamError(f"The role file is empty: {path}")


def is_legacy(project):
    """Return True if the project was created before team settings existed.

    If AGENTS.md refers to the team settings, the project has the new format and has lost its
    .tri-agent/, so it does not count.
    """
    if is_present(project / TEAM_DIR):
        return False
    rules = project / "AGENTS.md"
    return not (rules.is_file() and SHARED.as_posix()
                in rules.read_text(encoding="utf-8-sig", errors="replace"))


def load(project, assignments=None):
    """Resolve the assignment of project (a resolved path). Return (assignment, is legacy)."""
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


# --- Output ------------------------------------------------------------------


def to_json(seats):
    """Return JSON in the form of the shared settings, in ASCII for any terminal encoding."""
    roles = {role: {key: seats[role][key] for key in FIELDS if key in seats[role]}
             for role in ROLES}
    return json.dumps({"version": 1, "roles": roles}, indent=2)


def quote(text):
    """Quote text on one line. Escape control characters that could affect the terminal."""
    return "".join(c if c.isprintable() else c.encode("unicode_escape").decode("ascii")
                   for c in json.dumps(text, ensure_ascii=False))


def describe(seats):
    """Return a list for people to read."""
    lines = []
    for role in ROLES:
        lines.append(f"{role}: {seats[role]['provider']}")
        lines += [f"    {key}: {quote(seats[role][key])}"
                  for key in ("model", "prompt") if key in seats[role]]
    services = len({seats[role]["provider"] for role in ROLES})
    lines += ["", f"Services: {services}",
              "For critical work, use a separate session for each of the three seats, "
              "and always start a new session for the independent review."]
    if services < len(ROLES):
        lines.append("One service fills several seats. Name the role when you start each session. "
                     "Blind spots tend to overlap, so do not skip the counterexample checks.")
    if any("model" in seats[role] for role in ROLES):
        lines.append("model is only a note. It is not verified, and models are not switched.")
    return "\n".join(lines)
