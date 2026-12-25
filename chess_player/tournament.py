"""Tournament logic (pairings, standings) and tournament state files."""

import datetime
import json
import os
import random
from typing import Optional, Tuple
from .paths import DATA_DIR


# ──────────────────────────────────────────────────────────────────────────────
# Tournament state files — the running tournament is autosaved after every
# game and resumed on the next start; a stopped one can be saved to a file
# ──────────────────────────────────────────────────────────────────────────────

CURRENT_TOURNAMENT_FILE = os.path.join(DATA_DIR, ".current_tournament.json")
# The last finished tournament, kept so that it can be extended later
FINISHED_TOURNAMENT_FILE = os.path.join(DATA_DIR, ".finished_tournament.json")
TOURNAMENTS_DIR          = os.path.join(DATA_DIR, "tournaments")
TOURNAMENT_STATE_VERSION = 1

def new_autosave_path() -> str:
    """A new file in TOURNAMENTS_DIR that a tournament keeps up to date after
    every game. Unlike CURRENT_TOURNAMENT_FILE it is never removed, so it can
    always be continued with "Continue from file…"."""
    stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    path = os.path.join(TOURNAMENTS_DIR, f"autosave_{stamp}.json")
    k = 2
    while os.path.exists(path):
        path = os.path.join(TOURNAMENTS_DIR, f"autosave_{stamp}_{k}.json")
        k += 1
    return path

def named_save_path(name: str) -> str:
    """A new file in TOURNAMENTS_DIR named after the tournament, which it
    keeps up to date after every game (like new_autosave_path)."""
    base = "".join("_" if c in '<>:"/\\|?*' or ord(c) < 32 else c for c in name)
    base = base.strip().rstrip(".") or "tournament"
    path = os.path.join(TOURNAMENTS_DIR, f"{base}.json")
    k = 2
    while os.path.exists(path):
        path = os.path.join(TOURNAMENTS_DIR, f"{base} ({k}).json")
        k += 1
    return path

def tournament_name(st: dict) -> str:
    """Display name of a saved tournament state (older files have none)."""
    if st.get("name"):
        return str(st["name"])
    if st.get("autosave"):
        return os.path.splitext(os.path.basename(st["autosave"]))[0]
    return "Tournament"

def check_tournament_state(d) -> dict:
    """Validate a tournament state dict (see run_tournament). Raises ValueError."""
    if not isinstance(d, dict) or d.get("kind") != "chess_player tournament":
        raise ValueError("not a chess_player tournament file")
    if d.get("version") != TOURNAMENT_STATE_VERSION:
        raise ValueError(f"unsupported tournament file version: {d.get('version')!r}")
    try:
        engines = [{"name": str(e["name"]), "path": str(e["path"])} for e in d["engines"]]
        t, inc = float(d["time"]), float(d["inc"])
        tour = Tournament.from_dict(d["tournament"])
    except (KeyError, TypeError, ValueError) as e:
        raise ValueError(f"invalid tournament file ({e})") from None
    if t <= 0 or inc < 0:
        raise ValueError("invalid time control in tournament file")
    if [e["name"] for e in engines] != tour.names:
        raise ValueError("engine list does not match the tournament")
    return {**d, "engines": engines, "time": t, "inc": inc}

def load_tournament_file(path: str, check_engines: bool = True) -> dict:
    """Load and validate a saved tournament. Raises ValueError."""
    try:
        with open(path, encoding="utf-8-sig") as f:
            d = json.load(f)
    except (OSError, json.JSONDecodeError) as e:
        raise ValueError(f"could not read {os.path.basename(path)}: {e}") from None
    d = check_tournament_state(d)
    if check_engines:
        for e in d["engines"]:
            if not os.path.isfile(e["path"]):
                raise ValueError(f"engine not found: {e['path']}")
    return d

def remove_current_tournament():
    try:
        os.remove(CURRENT_TOURNAMENT_FILE)
    except OSError:
        pass


# ──────────────────────────────────────────────────────────────────────────────
# Tournament logic (pairings, standings) — no engine or GUI code here
# ──────────────────────────────────────────────────────────────────────────────

_SHORT_REASON = {
    "checkmate": "mate", "stalemate": "stalemate",
    "insufficient material": "material", "threefold repetition": "3-fold",
    "fivefold repetition": "5-fold", "fifty moves": "50-move",
    "seventyfive moves": "75-move", "time forfeit": "time",
    "no move": "no move", "illegal move": "illegal", "malformed move": "malformed",
}

def _game_points(result: str) -> Tuple[float, float]:
    """(white points, black points) for a PGN result string."""
    return {"1-0": (1.0, 0.0), "0-1": (0.0, 1.0), "1/2-1/2": (0.5, 0.5)}.get(result, (0.0, 0.0))


ELO_DEFAULTS = {"k": 300.0, "k_settled": 40.0, "settle_games": 10,
                "initial": 1500.0, "max_diff": 0.0, "ignore_time": False}

def check_elo_config(e) -> Optional[dict]:
    """Validate an Elo config (or None = Elo off). Raises ValueError.
    {"k" (max change per game for an engine with no games), "k_settled"
    (... with `settle_games` or more games; linear in between), "initial",
    "max_diff" (0 = no limit), "known": {name: Elo or None} at the start,
    "games": {name: games its known Elo is based on}, "fixed": {name: bool},
    "ignore_time": bool (games lost on time don't change ratings),
    "subject": name of the one estimated engine (Elo Single) or None,
    "fix_others": bool (Elo Single: the others' Elo stays fixed; else each
    is fixed or estimated as in Elo All), "start": {name: Elo} each
    estimated engine's start Elo, frozen at its first game (see _elo_run),
    "adjust": [{"name", "round", "elo", "games", "saved": [Elo, games]}]
    estimated engines that continue from their saved Elo (see adopt_elos)}.
    Older files have one "k" (no settling) and "fixed_known" (all known Elos
    fixed) instead of "fixed"."""
    if not e:
        return None
    try:
        k, init = float(e["k"]), float(e["initial"])
        k_settled = float(e.get("k_settled", k))
        settle = int(e.get("settle_games") or 0)
        max_diff = float(e.get("max_diff") or 0)
        known = {str(n): (None if v is None else float(v))
                 for n, v in (e.get("known") or {}).items()}
        games = {str(n): max(0, int(v)) for n, v in (e.get("games") or {}).items()}
        if "fixed" in e:
            fixed = {str(n): bool(v) for n, v in (e["fixed"] or {}).items()}
        else:
            fixed = {n: bool(e.get("fixed_known")) for n in known}
        ignore_time = bool(e.get("ignore_time", False))
        subject = None if e.get("subject") is None else str(e["subject"])
        fix_others = bool(e.get("fix_others", True))
        start = {str(n): float(v) for n, v in (e.get("start") or {}).items()}
        adjust = [{"name": str(a["name"]), "round": int(a["round"]), "elo": float(a["elo"]),
                   "games": max(0, int(a["games"])),
                   "saved": [int(x) for x in a.get("saved") or (a["elo"], a["games"])]}
                  for a in (e.get("adjust") or [])]
    except (KeyError, TypeError, ValueError, AttributeError):
        raise ValueError("invalid Elo settings") from None
    if (not (0 < k <= 1000) or not (0 < k_settled <= 1000) or not 0 <= settle <= 100000
            or not (-5000 < init < 10000) or not 0 <= max_diff < 10000):
        raise ValueError("invalid Elo settings")
    return {"k": k, "k_settled": k_settled, "settle_games": settle, "initial": init,
            "max_diff": max_diff, "known": known, "games": games, "fixed": fixed,
            "ignore_time": ignore_time, "subject": subject, "fix_others": fix_others,
            "start": start, "adjust": adjust}

def elo_k(cfg: dict, games: int) -> float:
    """Max Elo change per game for an engine whose Elo is based on `games`
    games: cfg["k"] at 0 games, going linearly to cfg["k_settled"] at
    cfg["settle_games"] games."""
    k0, k1 = float(cfg["k"]), float(cfg.get("k_settled", cfg["k"]))
    n = int(cfg.get("settle_games") or 0)
    if n <= 0 or games >= n:
        return k1
    return k0 + (k1 - k0) * games / n

FORMAT_NAMES = {"rr": "Round robin", "swiss": "Swiss", "elo": "Elo All",
                "elo1": "Elo Single"}
ELO_FORMATS = ("elo", "elo1")   # formats that estimate Elo
# Elo All with a pairing window: how much an engine wants an opponent at the
# window's edge (max_diff away), relative to an equally rated one (1)
ELO_EDGE_WEIGHT = 0.1


class Tournament:
    """
    Round robin ("rr"):  `count` = number of rounds, i.e. full cycles in which
                         every engine meets every other engine once. Colors
                         are reversed in every second cycle.
    Swiss ("swiss"):     `count` = number of matches per engine (Swiss rounds).
                         Each round pairs engines with equal or similar scores
                         who have not met yet, balancing colors. With an odd
                         number of engines one gets a bye worth 1 point.
    Elo All ("elo"):     `count` = number of matches per estimated engine;
                         see _elo_pairings. Standings are by Elo.
    Elo Single ("elo1"): one engine (elo["subject"]) plays `count` matches
                         against each of the others, one game per round; see
                         _single_pairings. Its Elo is estimated; the others
                         count as fixed (elo["fix_others"], the default) or
                         are fixed / estimated as in Elo All. Standings are
                         by Elo.

    Engines can be added to and removed from round robin and Elo
    tournaments (add_engine / remove_engine, then restructure): an added
    engine first plays the games it missed; a removed one takes its games
    with it.

    Tie-break: Sonneborn-Berger (SB) = sum of the final scores of the opponents
    this engine beat, plus half the scores of the opponents it drew with.
    """

    def __init__(self, names: list, fmt: str, count: int):
        if len(names) < 2:
            raise ValueError("a tournament needs at least 2 engines")
        if fmt not in FORMAT_NAMES:
            raise ValueError(f"unknown tournament format: {fmt!r}")
        self.names = list(names)
        self.n     = len(names)
        self.fmt   = fmt
        self.count = max(1, int(count))
        self.events: list = []   # chronological: {"type": "game"|"bye", ...}
        self.current: Optional[Tuple[int, int, int]] = None   # (round, white, black)
        # Swiss pairings per round, fixed once made (they depend on results,
        # so a resumed tournament must not recompute a half-played round)
        self._pairings: dict = {}
        # Elo estimate (None = off; always on for the Elo formats): see
        # check_elo_config and elo_history()
        self.elo: Optional[dict] = None
        if fmt in ELO_FORMATS:
            self.elo = check_elo_config(ELO_DEFAULTS)
        # Round robin schedule: [(pairs, sitting out)] per round
        self._rr: list = self._round_robin_schedule() if fmt == "rr" else []

    @property
    def total_rounds(self) -> int:
        """Rounds in the schedule (Elo All: the rounds made so far)."""
        if self.fmt == "rr":
            return len(self._rr)
        if self.fmt == "swiss":
            return self.count
        if self.fmt == "elo1":   # one game per round
            return max(len(self._pairings), self.total_games)
        return len(self._pairings)

    @property
    def total_games(self) -> int:
        """Games in the whole tournament (Elo All: an estimate)."""
        if self.fmt == "rr":
            return sum(len(pairs) for pairs, _ in self._rr)
        if self.fmt == "swiss":
            return self.count * (self.n // 2)
        if self.fmt == "elo1":
            return len(self.games) + sum(self._single_need().values())
        needy, g, _ = self._elo_need()
        return len(self.games) + (sum(self.count - g[i] for i in needy) + 1) // 2

    def set_count(self, count: int, restructure: bool = True):
        """Change the number of rounds (rr) / matches per engine (swiss, elo)
        of a running tournament. Games played keep their rounds. Without
        `restructure`, call restructure() later (e.g. after the game in
        progress)."""
        self.count = max(1, int(count))
        if self.fmt == "swiss":
            for r in [r for r in self._pairings if r >= self.count]:
                del self._pairings[r]
        elif restructure:
            self.restructure()

    def min_count(self, started_round: int) -> int:
        """Smallest count that keeps round `started_round` (0-based) and the
        rounds before it."""
        if self.fmt == "rr":
            per_pair = {}
            for pairs, _ in self._rr[:started_round + 1]:
                for a, b in pairs:
                    k = (min(a, b), max(a, b))
                    per_pair[k] = per_pair.get(k, 0) + 1
            return max([1, *per_pair.values(), *self._meetings().values()])
        if self.fmt in ELO_FORMATS:
            return 1
        return started_round + 1

    # ── Adding / removing engines (round robin, Elo formats) ──

    def add_engine(self, name: str, restructure: bool = True):
        """A new engine joins; it first plays the games it missed."""
        self.names.append(name)
        self.n += 1
        if self.elo:   # a former engine of that name may have left its Elo
            self.elo.get("start", {}).pop(name, None)
            self.elo["adjust"] = [a for a in self.elo.get("adjust") or []
                                  if a["name"] != name]
        if restructure:
            self.restructure()

    def remove_engine(self, i: int, restructure: bool = True):
        """Engine i leaves, with all its games; later engines move down one."""
        def m(x):
            return x - 1 if x > i else x

        def mp(pairs):
            return [(m(a), m(b)) for a, b in pairs if i not in (a, b)]

        events = []
        for e in self.events:
            if e["type"] == "bye":
                if e["player"] != i:
                    events.append({**e, "player": m(e["player"])})
            elif i not in (e["white"], e["black"]):
                events.append({**e, "white": m(e["white"]), "black": m(e["black"])})
        self.events = events
        self._rr = [(mp(p), None if bye in (None, i) else m(bye)) for p, bye in self._rr]
        self._pairings = {r: (mp(p), None if bye in (None, i) else m(bye))
                          for r, (p, bye) in self._pairings.items()}
        if self.current:
            r, w, b = self.current
            self.current = None if i in (w, b) else (r, m(w), m(b))
        del self.names[i]
        self.n -= 1
        if restructure:
            self.restructure()

    def restructure(self):
        """Plan the rest of the tournament anew after the engines or the
        count changed. Games played stay in their rounds."""
        self.current = None
        if self.fmt == "rr":
            self._rebuild_rr()
        elif self.fmt in ELO_FORMATS:
            # Keep made rounds up to the first one with unplayed games; that
            # one keeps only its played games, later ones are made again
            for r in sorted(self._pairings):
                pairs, _ = self._pairings[r]
                played = [p for p in pairs if self.has_game(r, *p)]
                if len(played) == len(pairs):
                    continue
                for r2 in [r2 for r2 in self._pairings if r2 >= r]:
                    del self._pairings[r2]
                if played:
                    self._pairings[r] = (played, None)
                break

    def _rebuild_rr(self):
        """Rounds with games played stay (with only their played games); the
        rest is a fresh schedule for the current engines without the games
        already played (a pair's earliest games; colors balanced per pair).
        A new engine's missed
        games are early in the fresh schedule, so it catches up first."""
        games = self.games
        last = max((g["round"] for g in games), default=-1)
        frozen = []
        for r in range(last + 1):
            played = [(g["white"], g["black"]) for g in games if g["round"] == r]
            old = self._rr[r] if r < len(self._rr) else ([], None)
            if sorted(map(tuple, old[0])) == sorted(played):
                frozen.append((list(map(tuple, old[0])), old[1]))   # as scheduled
            else:
                frozen.append((played, None))
        fresh = self._round_robin_schedule()
        left = dict(self._meetings())   # games played per pair
        # White games per (pair, engine), to balance each pair's colors
        whites = {}
        for g in games:
            key = (min(g["white"], g["black"]), max(g["white"], g["black"]))
            whites[key, g["white"]] = whites.get((key, g["white"]), 0) + 1
        rest = []
        for pairs, bye in fresh:
            todo = []
            for a, b in pairs:
                key = (min(a, b), max(a, b))
                if left.get(key, 0) > 0:   # the earliest games of a pair are played
                    left[key] -= 1
                    continue
                wa, wb = whites.get((key, a), 0), whites.get((key, b), 0)
                if wa > wb:
                    a, b = b, a
                whites[key, a] = whites.get((key, a), 0) + 1
                todo.append((a, b))
            if todo:
                rest.append((todo, bye))
        self._rr = frozen + rest

    def has_round(self, rnd: int) -> bool:
        """True if round `rnd` has (or, for an Elo format, will have) games."""
        if self.fmt == "rr":
            return rnd < len(self._rr)
        if self.fmt == "swiss":
            return rnd < self.count
        need = (any(self._single_need().values()) if self.fmt == "elo1"
                else bool(self._elo_need()[0]))
        return rnd < len(self._pairings) or (rnd == len(self._pairings) and need)

    def next_round(self, rnd: int) -> int:
        """The round to continue with after restructure() (swiss: `rnd`)."""
        if self.fmt == "swiss":
            return rnd
        rounds = (enumerate(p for p, _ in self._rr) if self.fmt == "rr" else
                  ((r, self._pairings[r][0]) for r in sorted(self._pairings)))
        for r, pairs in rounds:
            if any(not self.has_game(r, a, b) for a, b in pairs):
                return r
        return len(self._rr) if self.fmt == "rr" else len(self._pairings)

    # ── Results ──

    @property
    def games(self) -> list:
        return [e for e in self.events if e["type"] == "game"]

    def record(self, rnd: int, white: int, black: int, result: str, reason: str = "",
               elo: Optional[dict] = None):
        """A game result. With Elo on, its Elo changes are worked out now, by
        the current settings, and kept with it (`elo`: as kept, when
        loading); see _elo_run."""
        e = {"type": "game", "round": rnd, "white": white,
             "black": black, "result": result, "reason": reason}
        if elo is not None:
            e["elo"] = elo
        self.events.append(e)
        if elo is None and self.elo:
            self._elo_run()   # rates the new game

    def record_bye(self, rnd: int, player: int):
        self.events.append({"type": "bye", "round": rnd, "player": player})

    def has_game(self, rnd: int, white: int, black: int) -> bool:
        return any(e["type"] == "game" and (e["round"], e["white"], e["black"]) == (rnd, white, black)
                   for e in self.events)

    def has_bye(self, rnd: int) -> bool:
        return any(e["type"] == "bye" and e["round"] == rnd for e in self.events)

    # ── Persistence ──

    def to_dict(self) -> dict:
        return {"names": list(self.names), "format": self.fmt, "count": self.count,
                "schedule": [[[list(p) for p in pairs], bye] for pairs, bye in self._rr],
                "elo": dict(self.elo) if self.elo else None,
                "events": [dict(e) for e in self.events],
                "pairings": {str(r): {"pairs": [list(p) for p in pairs], "bye": bye}
                             for r, (pairs, bye) in self._pairings.items()}}

    @classmethod
    def from_dict(cls, d: dict) -> "Tournament":
        """Inverse of to_dict. Raises ValueError/KeyError/TypeError on bad data."""
        t = cls([str(n) for n in d["names"]], d["format"], int(d["count"]))
        idx = range(t.n)
        if t.fmt == "rr" and d.get("schedule"):   # may differ: engines added / removed
            t._rr = []
            for pairs, bye in d["schedule"]:
                pairs = [(int(a), int(b)) for a, b in pairs]
                if any(a not in idx or b not in idx or a == b for a, b in pairs):
                    raise ValueError("bad schedule")
                t._rr.append((pairs, None if bye is None else int(bye)))
        default_elo, t.elo = t.elo, None   # games are rated once loaded
        for e in d.get("events", []):
            rnd = int(e["round"])
            if rnd < 0 or (t.fmt not in ELO_FORMATS and rnd >= t.total_rounds):
                raise ValueError(f"round out of range: {rnd}")
            if e["type"] == "bye":
                if int(e["player"]) not in idx:
                    raise ValueError("bad bye player")
                t.record_bye(rnd, int(e["player"]))
            elif e["type"] == "game":
                w, b = int(e["white"]), int(e["black"])
                if w not in idx or b not in idx or w == b:
                    raise ValueError("bad game players")
                if e["result"] not in ("1-0", "0-1", "1/2-1/2"):
                    raise ValueError(f"bad result: {e['result']!r}")
                elo = e.get("elo")
                if elo is not None and not (
                        elo.get("ignored") or
                        (len(elo.get("d", ())) == 2 and len(elo.get("before", ())) == 2)):
                    raise ValueError("bad game Elo")
                t.record(rnd, w, b, e["result"], str(e.get("reason", "")), elo)
            else:
                raise ValueError(f"unknown event type: {e['type']!r}")
        for r, p in (d.get("pairings") or {}).items():
            pairs = [(int(a), int(b)) for a, b in p["pairs"]]
            bye = None if p.get("bye") is None else int(p["bye"])
            t._pairings[int(r)] = (pairs, bye)
        t.elo = check_elo_config(d.get("elo")) or default_elo
        t._elo_run()   # older files: rates their games now (see _elo_run)
        return t

    def set_elo(self, cfg: Optional[dict]):
        """New Elo settings (None = off) for a running tournament. They apply
        to the games still to come: games played keep their Elo changes and
        the engines that played keep their start Elo."""
        old = self.elo or {}
        self.elo = check_elo_config(cfg)
        if self.elo:
            self.elo["start"] = {**(old.get("start") or {}), **self.elo["start"]}
            if not self.elo["adjust"]:
                self.elo["adjust"] = list(old.get("adjust") or [])
            self._elo_run()   # games played while Elo was off: rated now

    # ── Elo estimate ──

    def elo_subject(self) -> Optional[int]:
        """Elo Single: index of the estimated engine (None if not found)."""
        name = (self.elo or {}).get("subject")
        return self.names.index(name) if self.fmt == "elo1" and name in self.names else None

    def elo_fixed(self) -> list:
        """Per engine: True if its Elo is known and fixed (not estimated).
        Elo Single: all but the estimated engine (an unknown Elo stays at
        the start Elo), unless "fix_others" is off."""
        e = self.elo or {}
        known, fixed = e.get("known") or {}, e.get("fixed") or {}
        own = [bool(fixed.get(n)) and known.get(n) is not None for n in self.names]
        if self.fmt == "elo1":
            s = self.elo_subject()
            fix_others = e.get("fix_others", True)
            return [False if i == s else (True if fix_others else own[i])
                    for i in range(self.n)]
        return own

    def elo_start_games(self) -> list:
        """Per engine: games its start Elo is based on (0 if unknown)."""
        e = self.elo or {}
        known, games = e.get("known") or {}, e.get("games") or {}
        return [int(games.get(n) or 0) if known.get(n) is not None else 0
                for n in self.names]

    def elo_counts(self, g: dict) -> bool:
        """True if game `g` counts for the Elo estimate (not a loss on time
        that was ignored when the game ended)."""
        rec = g.get("elo")
        if rec is not None:
            return not rec.get("ignored")
        return not ((self.elo or {}).get("ignore_time") and g.get("reason") == "time forfeit")

    def elo_games(self) -> list:
        """Per engine: games its current Elo is based on (start + played and
        counted; from a saved game count, see adopt_elos)."""
        run = self._elo_run()
        if run:
            return list(run[3])
        g = [0] * self.n
        for e in self.games:
            if self.elo_counts(e):
                g[e["white"]] += 1
                g[e["black"]] += 1
        return [s + x for s, x in zip(self.elo_start_games(), g)]

    def elo_history(self) -> Optional[list]:
        """Ratings per engine at the start and after each round:
        [[r_0, r_1, ...] at round 0, after round 1, ...]. None if Elo is off.
        Engines start at their known Elo, else at the initial rating. After
        each game each side changes by K * (its score - expected), with its
        own K (see elo_k: large while its Elo is based on few games), so two
        equally rated engines with the same K trade K/2 for a decisive game.
        Fixed engines don't change. Each game's changes are worked out when
        it ends, by the settings then, and kept: see _elo_run."""
        run = self._elo_run()
        return run and run[0]

    def elo_changes(self) -> dict:
        """id(game event) -> (White's Elo change, Black's Elo change, White's
        Elo before, Black's Elo before). Empty if Elo is off."""
        run = self._elo_run()
        return run[1] if run else {}

    def elo_jumps(self) -> list:
        """[(x, engine, from, to)]: Elo set from the saved one (adopt_elos)
        at the start of round x, i.e. between history[x] (from) and the
        round's games."""
        run = self._elo_run()
        return run[2] if run else []

    def adopt_elos(self, saved: dict) -> list:
        """Resuming: saved = {engine: (Elo, games)} as its engine info has
        them now. An estimated engine whose saved Elo or game count is not
        where this tournament left it (another tournament has rated it
        since) continues from the saved values, from the round to be played
        next (elo_jumps shows the step). Returns the names of those."""
        run = self._elo_run()
        if not run:
            return []
        hist, changes, _, n_games = run
        fixed = self.elo_fixed()
        rnd = max([self.next_round(0)] + [g["round"] for g in self.games])
        adjust = self.elo.setdefault("adjust", [])
        moved = []
        for i, (elo, games) in saved.items():
            if fixed[i] or elo is None:
                continue
            name = self.names[i]
            if abs(hist[-1][i] - elo) <= 0.51 and n_games[i] == games:
                continue
            # The saved values include this engine's games of round rnd so far
            d, n = 0.0, 0
            for g in self.games:
                if g["round"] == rnd and i in (g["white"], g["black"]) and id(g) in changes:
                    d += changes[id(g)][0 if g["white"] == i else 1]
                    n += 1
            adjust[:] = [a for a in adjust if not (a["name"] == name and a["round"] == rnd)]
            adjust.append({"name": name, "round": rnd, "elo": round(elo - d, 3),
                           "games": max(0, games - n), "saved": [int(elo), int(games)]})
            moved.append(name)
        return moved

    def _elo_run(self):
        """(history, changes) for elo_history / elo_changes, or None if Elo
        is off. A game's Elo changes are worked out once, by the settings
        when it is rated, and kept in the game (g["elo"]: {"d": [White's
        change, Black's], "before": [White's Elo, Black's]}, or {"ignored":
        True} for a loss on time ignored then), so later changes to the
        settings apply only to games still to come. A game without them
        (just recorded; from an older file; played while Elo was off) is
        rated here, in order. An estimated engine's start Elo is frozen at
        its first game (elo["start"]), so a changed start Elo doesn't move
        engines that have played; fixed engines are at their known Elo. An
        engine in elo["adjust"] continues from its saved Elo and game count
        at the start of that round (adopt_elos). Returns (history, changes,
        jumps (see elo_jumps), games per engine)."""
        if not self.elo:
            return None
        changes = {}
        init = float(self.elo["initial"])
        n_games = self.elo_start_games()
        known = self.elo.get("known") or {}
        start = self.elo.setdefault("start", {})
        fixed = self.elo_fixed()
        base = [float(known[n]) if known.get(n) is not None else init for n in self.names]
        r = [base[i] if fixed[i] else start.get(n, base[i]) for i, n in enumerate(self.names)]
        hist = [list(r)]
        jumps = []
        adjust: dict = {}
        for a in self.elo.get("adjust") or []:
            if a["name"] in self.names:
                adjust.setdefault(a["round"], []).append(a)
        last = max([g["round"] for g in self.games] + list(adjust), default=-1)
        by_round: dict = {}
        for g in self.games:
            by_round.setdefault(g["round"], []).append(g)
        for rnd in range(last + 1):
            for a in adjust.get(rnd, ()):   # continues from its saved Elo
                i = self.names.index(a["name"])
                if not fixed[i]:
                    jumps.append((rnd, i, r[i], a["elo"]))
                    r[i], n_games[i] = a["elo"], a["games"]
            for g in by_round.get(rnd, ()):
                w, b = g["white"], g["black"]
                rec = g.get("elo")
                if rec is None:   # rate it now, by the current settings
                    for i in (w, b):
                        if not fixed[i]:
                            start.setdefault(self.names[i], hist[0][i])
                    if not self.elo_counts(g):
                        rec = {"ignored": True}
                    else:
                        s_w, _ = _game_points(g["result"])
                        d = s_w - 1.0 / (1.0 + 10 ** ((r[b] - r[w]) / 400.0))
                        dw = 0.0 if fixed[w] else elo_k(self.elo, n_games[w]) * d
                        db = 0.0 if fixed[b] else -elo_k(self.elo, n_games[b]) * d
                        rec = {"d": [round(dw, 3), round(db, 3)],
                               "before": [round(r[w], 3), round(r[b], 3)]}
                    g["elo"] = rec
                if rec.get("ignored"):
                    continue
                dw, db = (0.0 if fixed[w] else float(rec["d"][0]),
                          0.0 if fixed[b] else float(rec["d"][1]))
                n_games[w] += 1
                n_games[b] += 1
                changes[id(g)] = (dw, db, float(rec["before"][0]), float(rec["before"][1]))
                r[w] += dw
                r[b] += db
            hist.append(list(r))
        return hist, changes, jumps, n_games

    def score(self, i: int) -> float:
        pts = 0.0
        for e in self.events:
            if e["type"] == "bye":
                if e["player"] == i:
                    pts += 1.0
            elif i in (e["white"], e["black"]):
                wp, bp = _game_points(e["result"])
                pts += wp if e["white"] == i else bp
        return pts

    def sb(self, i: int) -> float:
        """Sonneborn-Berger tie-break score."""
        total = 0.0
        for g in self.games:
            if i not in (g["white"], g["black"]):
                continue
            wp, bp = _game_points(g["result"])
            mine, opp = (wp, g["black"]) if g["white"] == i else (bp, g["white"])
            total += mine * self.score(opp)
        return total

    def standings(self) -> list:
        rows = []
        for i, name in enumerate(self.names):
            w = d = l = 0
            for g in self.games:
                if i not in (g["white"], g["black"]):
                    continue
                wp, bp = _game_points(g["result"])
                mine = wp if g["white"] == i else bp
                if mine == 1.0:
                    w += 1
                elif mine == 0.5:
                    d += 1
                else:
                    l += 1
            rows.append({"idx": i, "name": name, "games": w + d + l,
                         "wins": w, "draws": d, "losses": l,
                         "points": self.score(i), "sb": self.sb(i)})
        if self.fmt in ELO_FORMATS:   # ranked by Elo estimate
            elo = self.elo_history()[-1]
            rows.sort(key=lambda r: (-elo[r["idx"]], r["idx"]))
            for k, r in enumerate(rows):
                prev = rows[k - 1] if k else None
                same = prev and round(elo[prev["idx"]]) == round(elo[r["idx"]])
                r["rank"] = prev["rank"] if same else k + 1
            return rows
        rows.sort(key=lambda r: (-r["points"], -r["sb"], -r["wins"], r["idx"]))
        # Shared rank when points and tie-break are both equal
        for k, r in enumerate(rows):
            prev = rows[k - 1] if k else None
            same = prev and (prev["points"], prev["sb"]) == (r["points"], r["sb"])
            r["rank"] = prev["rank"] if same else k + 1
        return rows

    # ── Pairings ──

    def pairings(self, rnd: int) -> Tuple[list, Optional[int]]:
        """([(white, black), ...], bye player or None) for round `rnd` (0-based).
        Swiss pairings depend on earlier results: call once the previous round
        is complete."""
        if self.fmt == "rr":
            pairs, bye = self._rr[rnd]
            return list(pairs), bye
        if rnd not in self._pairings:
            made = (self._elo_pairings(rnd) if self.fmt == "elo" else
                    self._single_pairings(rnd) if self.fmt == "elo1" else
                    self._swiss_pairings(rnd))
            if not made[0] and self.fmt in ELO_FORMATS:
                return [], None
            self._pairings[rnd] = made
        pairs, bye = self._pairings[rnd]
        return list(pairs), bye

    def _round_robin_schedule(self) -> list:
        """Circle method. Returns [(pairs, sitting_out_player)] per round."""
        arr = list(range(self.n)) + ([None] if self.n % 2 else [])
        m = len(arr)
        cycle = []
        balance = [0] * self.n   # whites minus blacks so far in the cycle
        for k in range(m - 1):
            pairs, bye = [], None
            for i in range(m // 2):
                a, b = arr[i], arr[m - 1 - i]
                if a is None or b is None:
                    bye = b if a is None else a
                    continue
                # White to whoever has had it less; alternate on a tie
                if balance[a] != balance[b]:
                    w, bl = (a, b) if balance[a] < balance[b] else (b, a)
                else:
                    w, bl = (a, b) if (k + i) % 2 == 0 else (b, a)
                balance[w] += 1
                balance[bl] -= 1
                pairs.append((w, bl))
            cycle.append((pairs, bye))
            arr = [arr[0], arr[-1]] + arr[1:-1]
        rounds = []
        for c in range(self.count):
            for pairs, bye in cycle:
                rounds.append(([(b, a) for a, b in pairs] if c % 2 else list(pairs), bye))
        return rounds

    def _colors(self, i: int) -> list:
        """Color history of player i: +1 = White, -1 = Black."""
        out = []
        for g in self.games:
            if g["white"] == i:
                out.append(1)
            elif g["black"] == i:
                out.append(-1)
        return out

    def _meetings(self) -> dict:
        met: dict = {}
        for g in self.games:
            key = (min(g["white"], g["black"]), max(g["white"], g["black"]))
            met[key] = met.get(key, 0) + 1
        return met

    def _swiss_pairings(self, rnd: int) -> Tuple[list, Optional[int]]:
        order = sorted(range(self.n), key=lambda i: (-self.score(i), -self.sb(i), i))
        bye = None
        if self.n % 2:
            had_bye = {e["player"] for e in self.events if e["type"] == "bye"}
            bottom_up = [p for p in reversed(order) if p not in had_bye] or list(reversed(order))
            bye = bottom_up[0]
            order.remove(bye)

        if rnd == 0:
            # Top half vs bottom half, alternating colors by board
            h = len(order) // 2
            pairs = [(order[i], order[i + h]) if i % 2 == 0 else (order[i + h], order[i])
                     for i in range(h)]
            return pairs, bye

        met = self._meetings()
        # Avoid rematches; relax only when no pairing exists (more rounds
        # than opponents), allowing at most `limit` earlier meetings per pair.
        result = None
        for limit in range(0, self.total_rounds + 1):
            self._budget = 20000
            result = self._pair_rec(order, met, limit)
            if result is not None:
                break
        if result is None:   # unreachable in practice; fall back to adjacent pairs
            result = [(order[i], order[i + 1]) for i in range(0, len(order) - 1, 2)]
        return [self._assign_colors(a, b, rnd) for a, b in result], bye

    def elo_in_range(self, a: int, b: int, ratings: list) -> bool:
        md = float((self.elo or {}).get("max_diff") or 0)
        return md <= 0 or abs(ratings[a] - ratings[b]) <= md

    def _games_per_engine(self) -> list:
        g = [0] * self.n
        for e in self.games:
            g[e["white"]] += 1
            g[e["black"]] += 1
        return g

    def _elo_need(self):
        """(estimated engines that still need games and have an opponent in
        range, games per engine, in-range opponents per engine). Engines
        with a fixed Elo never need games of their own: they play as the
        opponents of estimated engines, and two of them never meet (their
        game would tell nothing). An estimated engine with no one within
        max_diff (its estimate ran away) plays the nearest rated engine, so
        it isn't stranded."""
        ratings = self.elo_history()[-1]
        fixed = self.elo_fixed()
        g = self._games_per_engine()
        ok = {i: [j for j in range(self.n) if j != i and not (fixed[i] and fixed[j])
                  and self.elo_in_range(i, j, ratings)]
              for i in range(self.n)}
        for i in range(self.n):
            if not ok[i] and not fixed[i] and self.n > 1:
                near = min(abs(ratings[i] - ratings[j]) for j in range(self.n) if j != i)
                ok[i] = [j for j in range(self.n)
                         if j != i and abs(ratings[i] - ratings[j]) == near]
        return ([i for i in range(self.n) if not fixed[i] and g[i] < self.count and ok[i]],
                g, ok)

    def elo_weight(self, diff: float) -> float:
        """How much an engine wants to meet one rated `diff` away: 1 for an
        equal rating, falling linearly to ELO_EDGE_WEIGHT at max_diff (all 1
        without a limit)."""
        md = float((self.elo or {}).get("max_diff") or 0)
        return 1.0 if md <= 0 else 1.0 - (1.0 - ELO_EDGE_WEIGHT) * min(1.0, abs(diff) / md)

    def _elo_wants(self, p: int, ok: dict, ratings: list, met: dict) -> dict:
        """Estimated engine p: opponent -> how many games p is short against
        it (may be negative), if its games against the engines in its window
        are to be shared out by elo_weight, counting the next game."""
        opp = ok[p]
        if not opp:
            return {}
        w = {q: self.elo_weight(ratings[p] - ratings[q]) for q in opp}
        total = sum(w.values())
        m = {q: met.get((min(p, q), max(p, q)), 0) for q in opp}
        n_next = sum(m.values()) + 1
        return {q: w[q] / total * n_next - m[q] for q in opp}

    def _elo_pairings(self, rnd: int) -> Tuple[list, None]:
        """Pairings of an Elo estimate round. R = estimated engine, F = fixed
        Elo. Every R plays every round as long as it needs games, F play as
        the opponents of R (two F never meet) and need no number of games.
        Tries many pairings and keeps the best by, in order:
          1. no pair from the previous round again (unless neither of the
             two has anyone else to play);
          2. R stay within one game of each other: an R may get two or more
             games ahead of the lowest R only by playing an R behind it. An R
             that fell behind (added late, or long out of rating reach)
             catches up at once, the others waiting. An R that can't play
             this round without a pair from rule 1 sits out, and the others
             play on;
          3. as many R playing as possible. An F game counts only where the
             F takes the seat of an R sitting out in turn (rule 5); else F
             games count for nothing, so two R meeting is as good as each
             playing an F;
          4. as few extra games as possible for R that have their games;
          5. equal turns at sitting out, for R and F alike, when someone must
             sit: whoever has played the longest since last sitting out
             sits. This goes by rounds, not games, so an F that missed
             rounds (added late, out of reach) plays the next one but
             doesn't catch up. Which F sits doesn't matter (F don't care),
             so all F count as the one that sat out longest ago, and F
             sitting out beyond that (as when two R meet) costs nothing;
          6. the R's wishes: games shared out over the engines in its window
             by elo_weight (equal ratings preferred, a tenth as much at the
             limit); F have no wishes. So two R rated alike meet often, even
             if F in their window then sit out.
        Opponents are within max_diff (by the current estimate)."""
        needy_l, g, ok = self._elo_need()
        if not needy_l:
            return [], None
        needy = set(needy_l)
        fixed = self.elo_fixed()
        ratings = self.elo_history()[-1]
        lvl = min(g[i] for i in needy)
        met = self._meetings()
        wants = {p: self._elo_wants(p, ok, ratings, met)
                 for p in range(self.n) if not fixed[p]}

        def want(p, q):   # how much the pair wants this game
            return wants.get(p, {}).get(q, 0.0) + wants.get(q, {}).get(p, 0.0)

        # Who may play whom: an R that needs games against anyone in range;
        # others (F, R with all their games) only against such an R
        partners = {i: set() for i in range(self.n)}
        for i in range(self.n):
            for j in ok[i]:
                if i in needy or j in needy:
                    partners[i].add(j)
                    partners[j].add(i)

        prev = {frozenset(p) for p in self._pairings.get(rnd - 1, ([], None))[0]}
        prev |= {frozenset((e["white"], e["black"])) for e in self.games
                 if e["round"] == rnd - 1}

        allow_repeats = False

        def repeat(p, q):
            return (not allow_repeats and frozenset((p, q)) in prev
                    and not (len(partners[p]) == 1 and len(partners[q]) == 1))

        # Last round each engine sat out (-1: never)
        played: dict = {}
        for r, (pairs, _) in self._pairings.items():
            played.setdefault(r, set()).update(x for pq in pairs for x in pq)
        for e in self.games:
            played.setdefault(e["round"], set()).update((e["white"], e["black"]))
        last_sit = [-1] * self.n
        for i in range(self.n):
            for r in range(rnd - 1, -1, -1):
                if i not in played.get(r, ()):
                    last_sit[i] = r
                    break
        turn_f = [i for i in range(self.n) if fixed[i] and partners[i]]
        in_turns = needy | set(turn_f)
        f_turn = min((last_sit[i] for i in turn_f), default=-1)
        n_turn_sit = 0   # how many of in_turns sit out at the least (set below)

        def key(pairs):   # smaller is better
            on = {x for pq in pairs for x in pq}
            opp = {}
            for p, q in pairs:
                opp[p], opp[q] = q, p
            after = {i: g[i] + (i in on) for i in needy}
            low = min((after[i] for i in can_play if i in after), default=0)
            ahead = sum(1 for i in needy if i in on and after[i] > low + 1
                        and not (opp[i] in needy and g[opp[i]] < g[i]))
            # Rule 3: R that could play but sit out, less those whose seat
            # went to an F taking its turn; other F games count for nothing
            r_sit = [i for i in can_play if i not in on]
            f_on = sum(1 for x in on if fixed[x])
            short = max(0, len(r_sit) - f_on)
            extra = sum(1 for x in on if x not in needy and not fixed[x])
            # Rule 5: the sitters, F counted only as far as they take turns
            # with R (up to the fewest that must sit); more F sitting is free
            f_sit = sum(1 for i in turn_f if i not in on)
            sits = sorted([last_sit[i] for i in needy if i not in on] +
                          [f_turn] * min(f_sit, max(0, n_turn_sit - len(r_sit))),
                          reverse=True)
            return (sum(repeat(p, q) for p, q in pairs), ahead, short, extra,
                    sits, -sum(want(p, q) for p, q in pairs))

        rng = random.Random()
        starters = sorted(in_turns)

        def candidate(t):
            if t % 2:
                order = sorted(starters, key=lambda i: rng.random())
            else:   # those behind first
                order = sorted(starters, key=lambda i: (lvl + 1 if fixed[i] else g[i])
                               + rng.random() * 2)
            free, pairs = set(range(self.n)), []
            for p in order:
                if p not in free or rng.random() < 0.08:
                    continue
                c = [q for q in partners[p] if q in free]
                if not c:
                    continue
                q = min(c, key=lambda q: (repeat(p, q),
                                          (g[q] - lvl if q in needy else
                                           0.5 if fixed[q] else 3)
                                          - 0.5 * want(p, q) + rng.random() * 2))
                free.difference_update((p, q))
                pairs.append((p, q))
            return pairs

        best, best_key = [], None
        for allow_repeats in (False, True):   # repeats only if nothing else
            can_play = {i for i in needy
                        if any(not repeat(i, q) for q in partners[i])}
            cands = [candidate(t) for t in range(300)]
            n_turn_sit = len(in_turns) - max(
                (len(in_turns & {x for pq in c for x in pq}) for c in cands
                 if not any(repeat(p, q) for p, q in c)), default=0)
            for pairs in cands:
                # Drop games that make the pairing worse (e.g. R running ahead)
                k = key(pairs)
                dropped = True
                while dropped:
                    dropped = False
                    for pq in list(pairs):
                        rest = [x for x in pairs if x != pq]
                        kr = key(rest)
                        if kr < k:
                            pairs, k, dropped = rest, kr, True
                if best_key is None or k < best_key:
                    best, best_key = pairs, k
            if best:
                break
        return [self._assign_colors(a, b, rnd) for a, b in best], None

    def _single_need(self) -> dict:
        """Elo Single: opponent -> games it still has to play against the
        estimated engine."""
        s = self.elo_subject()
        if s is None:
            return {}
        met = self._meetings()
        return {j: max(0, self.count - met.get((min(s, j), max(s, j)), 0))
                for j in range(self.n) if j != s}

    def _single_pairings(self, rnd: int) -> Tuple[list, None]:
        """Elo Single: the estimated engine plays the opponent it has met the
        fewest times (one added late catches up), the one met longest ago
        first. Colors alternate per opponent, starting White and Black in
        turn down the list of opponents."""
        need = self._single_need()
        if not any(need.values()):
            return [], None
        s = self.elo_subject()
        met = self._meetings()
        last = {}
        for e in self.games:
            for a, b in ((e["white"], e["black"]), (e["black"], e["white"])):
                if a == s:
                    last[b] = e["round"]
        opps = [j for j in range(self.n) if j != s]
        j = min((j for j in opps if need[j]),
                key=lambda j: (met.get((min(s, j), max(s, j)), 0), last.get(j, -1), j))
        k = met.get((min(s, j), max(s, j)), 0) + opps.index(j)
        return [(s, j) if k % 2 == 0 else (j, s)], None

    def _pair_rec(self, order: list, met: dict, limit: int) -> Optional[list]:
        if not order:
            return []
        p, rest = order[0], order[1:]
        for j, q in enumerate(rest):
            if met.get((min(p, q), max(p, q)), 0) > limit:
                continue
            self._budget -= 1
            if self._budget < 0:
                return None
            sub = self._pair_rec(rest[:j] + rest[j + 1:], met, limit)
            if sub is not None:
                return [(p, q)] + sub
        return None

    def _assign_colors(self, a: int, b: int, rnd: int) -> Tuple[int, int]:
        """a is the higher-ranked player. Returns (white, black)."""
        ca, cb = self._colors(a), self._colors(b)
        if sum(ca) != sum(cb):
            return (a, b) if sum(ca) < sum(cb) else (b, a)
        la, lb = (ca[-1] if ca else 0), (cb[-1] if cb else 0)
        if la != lb:
            return (a, b) if la < lb else (b, a)
        return (a, b) if rnd % 2 == 0 else (b, a)

    # ── Display ──

    def snapshot(self, status: str, tc_text: str) -> dict:
        """Plain-data view for the GUI. status: starting|running|finished|stopped."""
        done = len(self.games)
        rnd = (self.current[0] if self.current else
               max((e["round"] for e in self.events), default=-1))
        fmt_name = FORMAT_NAMES[self.fmt]
        results = []
        elo_ch = self.elo_changes()
        for e in reversed(self.events):
            if e["type"] == "bye":
                results.append({"type": "bye", "round": e["round"] + 1,
                                "name": self.names[e["player"]]})
            else:
                results.append({"type": "game", "round": e["round"] + 1,
                                "white": self.names[e["white"]],
                                "black": self.names[e["black"]],
                                "result": e["result"],
                                "reason": _SHORT_REASON.get(e["reason"], e["reason"]),
                                # (White's change, Black's change, ratings before)
                                "elo": elo_ch.get(id(e))})
        rows = self.standings()
        elo = None
        hist = self.elo_history()
        if hist is not None:
            fixed = self.elo_fixed()
            for r in rows:
                r["elo"] = round(hist[-1][r["idx"]])
                r["elo_fixed"] = fixed[r["idx"]]
            elo = {"names": list(self.names), "history": hist, "fixed": fixed,
                   "jumps": self.elo_jumps(),
                   "k": self.elo["k"], "initial": self.elo["initial"]}
        current = None
        if self.current and status == "running":
            current = (self.names[self.current[1]], self.names[self.current[2]])
        return {
            "title":    f"{fmt_name} · {self.n} engines",
            "progress": (f"Round {max(rnd, 0) + 1}"
                         f"{'' if self.fmt == 'elo' else f'/{self.total_rounds}'} · "
                         f"game {min(done + (1 if current else 0), self.total_games)}"
                         f"/{self.total_games}"),
            "tc":       tc_text,
            "status":   status,
            "current":  current,
            "rows":     rows,
            "results":  results,
            "elo":      elo,
        }
