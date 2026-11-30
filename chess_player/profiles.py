"""Engine profiles: an engine exe plus UCI options, under a name of its own.

A profile is a small JSON file in PROFILES_DIR named after the profile. Its
path is used like an engine exe path everywhere (pickers, history, saved
tournaments); UCIEngine starts the profile's exe and sets its options.
"""

import json
import os
from typing import Optional
from .paths import DATA_DIR

PROFILES_DIR = os.path.join(DATA_DIR, "engine_profiles")
_KIND = "chess_player engine profile"
_BAD_CHARS = '\\/:*?"<>|'


def is_profile(path: str) -> bool:
    return load_profile(path) is not None


def load_profile(path: str) -> Optional[dict]:
    """{"exe": abs path, "options": {name: value str}} or None if `path`
    is not a profile file."""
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
    return {"exe": str(d["exe"]), "options": {str(k): str(v) for k, v in opts.items()}}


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


def save_profile(name: str, exe: str, options: dict) -> str:
    """Write the profile; returns its path. Raises OSError."""
    os.makedirs(PROFILES_DIR, exist_ok=True)
    path = profile_path(name.strip())
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump({"kind": _KIND, "exe": os.path.abspath(exe),
                   "options": {k: str(v) for k, v in options.items()}}, f, indent=2)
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
