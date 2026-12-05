"""Settings and history files in the user data folder (JSON)."""

import json
import os
import threading
from typing import Optional
from .paths import APP_DIR, DATA_DIR
from .profiles import list_profiles, profile_elo


# ──────────────────────────────────────────────────────────────────────────────
# Engine history helpers
# ──────────────────────────────────────────────────────────────────────────────

_HISTORY_FILE = os.path.join(DATA_DIR, ".engine_history.json")

def load_engine_history() -> list:
    try:
        with open(_HISTORY_FILE, encoding="utf-8") as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError, OSError):
        return []

def save_engine_history(path: str):
    path = os.path.abspath(path)
    history = [p for p in load_engine_history() if p != path]
    history.insert(0, path)
    try:
        with open(_HISTORY_FILE, "w", encoding="utf-8") as f:
            json.dump(history[:30], f, indent=2)
    except OSError:
        pass

def remove_engine_history(path: str):
    """Take an engine off the engine lists: the recently used engines and
    the saved tournament selection. Raises OSError."""
    key = os.path.normcase(os.path.abspath(path))

    def keep(p):
        return os.path.normcase(os.path.abspath(str(p))) != key

    history = [p for p in load_engine_history() if keep(p)]
    with open(_HISTORY_FILE, "w", encoding="utf-8") as f:
        json.dump(history, f, indent=2)
    tour = load_tournament_settings()
    if any(not keep(p) for p in tour.get("engines") or []):
        tour["engines"] = [p for p in tour["engines"] if keep(p)]
        save_tournament_settings(tour)

def engine_removable(path: str) -> bool:
    """True if the engine is listed only as a recently used one (not from
    the engines folder, not a profile), so it can be removed from the lists."""
    key = os.path.normcase(os.path.abspath(path))
    return any(os.path.normcase(p) == key and src == "recent"
               for _, p, src in engine_candidates())


# Last engines used for White/Black, restored on the next start
_LAST_ENGINES_FILE = os.path.join(DATA_DIR, ".last_engines.json")

def load_last_engines() -> dict:
    try:
        with open(_LAST_ENGINES_FILE, encoding="utf-8-sig") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except (FileNotFoundError, json.JSONDecodeError, OSError):
        return {}

def save_last_engines(white, black):
    """white/black: UCIEngine or None."""
    d = {
        "white": os.path.abspath(white.path) if white else None,
        "black": os.path.abspath(black.path) if black else None,
    }
    try:
        with open(_LAST_ENGINES_FILE, "w", encoding="utf-8") as f:
            json.dump(d, f, indent=2)
    except OSError:
        pass


# Time control settings (per side), edited via the ⚙ settings dialog
_TIME_SETTINGS_FILE = os.path.join(DATA_DIR, ".time_settings.json")

def default_time_control(total: float = 60.0, inc: float = 0.0) -> dict:
    return {"separate": False,
            "white_time": total, "white_inc": inc,
            "black_time": total, "black_inc": inc}

def load_time_settings() -> Optional[dict]:
    try:
        with open(_TIME_SETTINGS_FILE, encoding="utf-8-sig") as f:
            d = json.load(f)
        if not isinstance(d, dict):
            return None
        tc = default_time_control()
        tc["separate"] = bool(d.get("separate", False))
        for k in ("white_time", "white_inc", "black_time", "black_inc"):
            v = float(d.get(k, tc[k]))
            if v < 0 or (k.endswith("_time") and v <= 0):
                return None
            tc[k] = v
        return tc
    except (FileNotFoundError, json.JSONDecodeError, OSError, TypeError, ValueError):
        return None

def save_time_settings(tc: dict):
    try:
        with open(_TIME_SETTINGS_FILE, "w", encoding="utf-8") as f:
            json.dump(tc, f, indent=2)
    except OSError:
        pass


# ──────────────────────────────────────────────────────────────────────────────
# GUI / tournament settings
# ──────────────────────────────────────────────────────────────────────────────

_GUI_SETTINGS_FILE        = os.path.join(DATA_DIR, ".gui_settings.json")
_TOURNAMENT_SETTINGS_FILE = os.path.join(DATA_DIR, ".tournament_settings.json")

def _load_json_dict(path: str) -> dict:
    try:
        with open(path, encoding="utf-8-sig") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except (FileNotFoundError, json.JSONDecodeError, OSError):
        return {}

def _save_json_dict(path: str, d: dict):
    try:
        with open(path, "w", encoding="utf-8") as f:
            json.dump(d, f, indent=2)
    except OSError:
        pass

def load_gui_settings() -> dict:
    return _load_json_dict(_GUI_SETTINGS_FILE)

def save_gui_settings(update: dict):
    d = load_gui_settings()
    d.update(update)
    _save_json_dict(_GUI_SETTINGS_FILE, d)

def load_tournament_settings() -> dict:
    return _load_json_dict(_TOURNAMENT_SETTINGS_FILE)

def save_tournament_settings(d: dict):
    _save_json_dict(_TOURNAMENT_SETTINGS_FILE, d)


def write_json_atomic(path: str, d: dict):
    """Write JSON via a temp file so a crash never leaves a half-written file.
    Raises OSError."""
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(d, f, indent=2)
        f.flush()
        os.fsync(f.fileno())   # on disk before it replaces the old file
    os.replace(tmp, path)


# ──────────────────────────────────────────────────────────────────────────────
# Engine info (Elo; name and author as the engine reports them), edited in
# the engine Info dialog. Keyed by the engine's absolute path. An engine's
# Elo is either fixed (a value set by hand) or evaluated (the estimate from
# Elo estimate tournaments); both values are kept apart. None = unknown.
# ──────────────────────────────────────────────────────────────────────────────

_ENGINE_INFO_FILE = os.path.join(DATA_DIR, ".engine_info.json")

def _info_key(path: str) -> str:
    return os.path.normcase(os.path.abspath(path))

def _int_or_none(v):
    try:
        return None if v is None else int(v)
    except (TypeError, ValueError):
        return None

def load_engine_info(path: str) -> dict:
    """{"elo": int|None (the estimate), "elo_games": int (games the estimate
    is based on), "elo_fixed": bool|None (the mode; None = the default, see
    engine_elo_fixed), "elo_fixed_value": int|None (the fixed Elo; None =
    the profile's UCI_Elo, if any), "uci_name": str, "uci_author": str (both
    as the engine reports them)}"""
    d = _load_json_dict(_ENGINE_INFO_FILE).get(_info_key(path))
    d = d if isinstance(d, dict) else {}
    elo = _int_or_none(d.get("elo"))
    try:
        elo_games = max(0, int(d.get("elo_games") or 0))
    except (TypeError, ValueError):
        elo_games = 0
    fixed = d.get("elo_fixed")
    fixed = None if fixed is None else bool(fixed)
    fixed_value = _int_or_none(d.get("elo_fixed_value"))
    if "elo_fixed_value" not in d and elo is not None and (
            fixed or (fixed is None and profile_elo(path) is not None)):
        # Older files had one Elo: for a fixed engine, it was the fixed one
        fixed_value, elo, elo_games = elo, None, 0
    return {"elo": elo, "elo_games": elo_games, "elo_fixed": fixed,
            "elo_fixed_value": fixed_value,
            "uci_name": str(d.get("uci_name") or ""),
            "uci_author": str(d.get("uci_author") or "")}

_engine_info_lock = threading.Lock()   # engines may start in parallel

def save_engine_info(path: str, update: dict):
    with _engine_info_lock:
        all_info = _load_json_dict(_ENGINE_INFO_FILE)
        key = _info_key(path)
        cur = all_info.get(key) if isinstance(all_info.get(key), dict) else {}
        cur.update(update)
        all_info[key] = cur
        _save_json_dict(_ENGINE_INFO_FILE, all_info)

def engine_fixed_elo(path: str):
    """The engine's fixed Elo: set by hand, else the Elo an engine profile
    limits its engine to, else None."""
    v = load_engine_info(path)["elo_fixed_value"]
    return v if v is not None else profile_elo(path)

def engine_elo(path: str):
    """The engine's known Elo: the fixed one if its Elo is fixed, else its
    estimate (before any estimate: a profile's UCI_Elo), else None."""
    if engine_elo_fixed(path):
        return engine_fixed_elo(path)
    elo = load_engine_info(path)["elo"]
    return elo if elo is not None else profile_elo(path)

def engine_elo_games(path: str) -> int:
    """Games the engine's estimate is based on (0 if none recorded)."""
    return load_engine_info(path)["elo_games"]

def engine_elo_fixed(path: str) -> bool:
    """True if the engine's Elo is fixed: used as a reference in Elo estimate
    tournaments, not estimated (and not updated). Default: fixed for an
    engine profile that limits strength (its UCI_Elo), else not."""
    fixed = load_engine_info(path)["elo_fixed"]
    return fixed if fixed is not None else profile_elo(path) is not None


def engine_candidates() -> list:
    """Engines to offer in pickers: [(display_name, abs_path, source)], sorted
    alphabetically: the engines/ folder, engine profiles, and recently used
    engines from the history."""
    engines_dir = os.path.join(APP_DIR, "engines")
    items: list = []
    seen: set = set()
    if os.path.isdir(engines_dir):
        for fname in sorted(os.listdir(engines_dir)):
            fpath = os.path.join(engines_dir, fname)
            if os.path.isfile(fpath) and not fname.startswith("."):
                apath = os.path.abspath(fpath)
                items.append((os.path.splitext(fname)[0], apath, "default"))
                seen.add(apath)
    for ppath in list_profiles():
        apath = os.path.abspath(ppath)
        if apath not in seen:
            items.append((os.path.splitext(os.path.basename(apath))[0], apath, "profile"))
            seen.add(apath)
    for hpath in load_engine_history():
        apath = os.path.abspath(hpath)
        if apath not in seen and os.path.isfile(apath):
            name = os.path.splitext(os.path.basename(apath))[0]
            items.append((name, apath, "recent"))
            seen.add(apath)
    items.sort(key=lambda it: (it[0].casefold(), it[1]))
    return items
