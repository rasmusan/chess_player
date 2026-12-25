"""Engine profiles: an engine exe plus UCI options, under a name of its own.

A profile is a small JSON file in PROFILES_DIR named after the profile. Its
path is used like an engine exe path everywhere (pickers, history, saved
tournaments); UCIEngine starts the profile's exe and sets its options.

A profile may also limit the engine's search ("limit": {"kind": "depth" |
"nodes" | "movetime", "value": int}): the engine then gets "go depth N" etc.
instead of the clock, so it moves at once at a fixed (weaker) strength. The
clock still runs; a limit that takes longer than the time left loses on time.
"""

import json
import os
from typing import Optional
from .paths import DATA_DIR

PROFILES_DIR = os.path.join(DATA_DIR, "engine_profiles")
_KIND = "chess_player engine profile"
_BAD_CHARS = '\\/:*?"<>|'
# Search limits a profile can set instead of the clock: kind -> (label, unit)
LIMIT_KINDS = {"depth": ("Depth", "plies"), "nodes": ("Nodes", "nodes"),
               "movetime": ("Time per move", "ms")}


def is_profile(path: str) -> bool:
    return load_profile(path) is not None


def load_profile(path: str) -> Optional[dict]:
    """{"exe": abs path, "options": {name: value str}, "limit": {"kind",
    "value"} or None} or None if `path` is not a profile file."""
    if not path or not path.lower().endswith(".json"):
        return None
    try:
        with open(path, encoding="utf-8-sig") as f:
            d = json.load(f)
    except (OSError, json.JSONDecodeError):
        return None
    if not isinstance(d, dict) or d.get("kind") != _KIND or not d.get("exe"):
        return None
    opts = d.get("options") if isinstance(d.get("options"), dict) else {}
    return {"exe": str(d["exe"]), "options": {str(k): str(v) for k, v in opts.items()},
            "limit": _check_limit(d.get("limit"))}


def _check_limit(limit) -> Optional[dict]:
    """A valid search limit {"kind", "value"} or None."""
    if not isinstance(limit, dict) or limit.get("kind") not in LIMIT_KINDS:
        return None
    try:
        value = int(limit.get("value"))
    except (TypeError, ValueError):
        return None
    return {"kind": limit["kind"], "value": value} if value > 0 else None


def limit_go_args(limit: Optional[dict]) -> Optional[str]:
    """The arguments of the UCI 'go' command for a search limit, e.g.
    'depth 3', or None (no limit: the engine gets the clock)."""
    limit = _check_limit(limit)
    return f"{limit['kind']} {limit['value']}" if limit else None


def limit_text(limit: Optional[dict]) -> str:
    """A search limit for display, e.g. 'depth 3' or '200 ms per move'."""
    limit = _check_limit(limit)
    if not limit:
        return ""
    if limit["kind"] == "movetime":
        return f"{limit['value']} ms per move"
    return f"{limit['kind']} {limit['value']}"


def profile_name(path: str) -> str:
    return os.path.splitext(os.path.basename(path))[0]


def profile_path(name: str) -> str:
    return os.path.join(PROFILES_DIR, f"{name}.json")


def check_profile_name(name: str) -> Optional[str]:
    """Error message for an unusable profile name, or None."""
    name = name.strip()
    if not name:
        return "Enter a name."
    if any(c in _BAD_CHARS for c in name) or name.endswith("."):
        return f"A name can't contain any of {_BAD_CHARS} or end with '.'."
    if len(name) > 60:
        return "The name is too long."
    return None


def save_profile(name: str, exe: str, options: dict, limit: Optional[dict] = None) -> str:
    """Write the profile; returns its path. Raises OSError."""
    os.makedirs(PROFILES_DIR, exist_ok=True)
    path = profile_path(name.strip())
    tmp = path + ".tmp"
    d = {"kind": _KIND, "exe": os.path.abspath(exe),
         "options": {k: str(v) for k, v in options.items()}}
    limit = _check_limit(limit)
    if limit:
        d["limit"] = limit
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(d, f, indent=2)
    os.replace(tmp, path)
    return path


def delete_profile(path: str):
    try:
        os.remove(path)
    except OSError:
        pass


def list_profiles() -> list:
    """Paths of all profile files."""
    try:
        names = sorted(os.listdir(PROFILES_DIR))
    except OSError:
        return []
    paths = [os.path.join(PROFILES_DIR, n) for n in names if n.lower().endswith(".json")]
    return [p for p in paths if is_profile(p)]


def profile_elo(path: str) -> Optional[int]:
    """The Elo a profile limits its engine to (UCI_LimitStrength + UCI_Elo)."""
    p = load_profile(path)
    if not p:
        return None
    opts = {k.lower(): v for k, v in p["options"].items()}
    if opts.get("uci_limitstrength", "").lower() != "true":
        return None
    try:
        return int(float(opts["uci_elo"]))
    except (KeyError, ValueError):
        return None
