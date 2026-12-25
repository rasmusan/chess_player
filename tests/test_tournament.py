"""Tournament logic tests. Run from the repository root:  python -m unittest"""

import unittest
from collections import Counter

from chess_player.tournament import Tournament


def play_round(t: Tournament, rnd: int, result: str = "1-0"):
    pairs, bye = t.pairings(rnd)
    if bye is not None and t.fmt == "swiss":
        t.record_bye(rnd, bye)
    for w, b in pairs:
        t.record(rnd, w, b, result)


class RoundRobinTest(unittest.TestCase):
    def test_every_pair_meets_once_per_cycle(self):
        t = Tournament(list("abcd"), "rr", 1)
        pairs = [frozenset(p) for r in range(t.total_rounds) for p in t.pairings(r)[0]]
        self.assertEqual(len(pairs), 6)
        self.assertEqual(len(set(pairs)), 6)

    def test_odd_number_sits_out(self):
        t = Tournament(list("abc"), "rr", 1)
        self.assertEqual(t.total_games, 3)
        self.assertTrue(all(t.pairings(r)[1] is not None for r in range(t.total_rounds)))


class SwissTest(unittest.TestCase):
    def test_no_rematch_while_avoidable(self):
        t = Tournament(list("abcdef"), "swiss", 3)
        for r in range(3):
            play_round(t, r)
        meetings = [frozenset((g["white"], g["black"])) for g in t.games]
        self.assertEqual(len(meetings), len(set(meetings)))

    def test_bye_rotates(self):
        t = Tournament(list("abcde"), "swiss", 3)
        for r in range(3):
            play_round(t, r)
        byes = [e["player"] for e in t.events if e["type"] == "bye"]
        self.assertEqual(len(byes), len(set(byes)))


class EloPairingTest(unittest.TestCase):
    def make(self, elos, count=6, max_diff=0.0, fixed=()):
        """Engines named by index with start Elos `elos`; ratings barely move
        (tiny max change), so the windows stay as set up."""
        names = [str(i) for i in range(len(elos))]
        t = Tournament(names, "elo", count)
        t.elo.update(max_diff=max_diff, k=0.01, k_settled=0.01,
                     known={n: float(e) for n, e in zip(names, elos)},
                     games={n: 1000 for n in names},
                     fixed={n: i in fixed for i, n in enumerate(names)})
        return t

    def rounds(self, t, rnd=0):
        """Play to the end (draws); yields (round, pairs) before recording."""
        while t.has_round(rnd):
            pairs = t.pairings(rnd)[0]
            players = [p for pair in pairs for p in pair]
            self.assertEqual(len(players), len(set(players)))
            yield rnd, pairs
            for w, b in pairs:
                t.record(rnd, w, b, "1/2-1/2")
            rnd += 1

    def r_games(self, t):
        fixed = t.elo_fixed()
        return [c for c, f in zip(t._games_per_engine(), fixed) if not f]

    def test_full_rounds_equal_games_no_back_to_back(self):
        t = self.make([1500] * 6)
        prev = set()
        for rnd, pairs in self.rounds(t):
            self.assertEqual(len(pairs), 3, f"round {rnd}")
            this = {frozenset(p) for p in pairs}
            self.assertFalse(this & prev, f"round {rnd}: {pairs}")
            prev = this
        self.assertEqual(set(t._games_per_engine()), {6})

    def test_odd_number_differs_by_at_most_one(self):
        t = self.make([1500] * 5, count=8)
        for rnd, pairs in self.rounds(t):
            g = self.r_games(t)
            self.assertLessEqual(max(g) - min(g), 1, f"round {rnd}")
            if max(g) < 7:
                self.assertEqual(len(pairs), 2, f"round {rnd}: {pairs}")

    def test_fixed_never_each_other_estimated_every_round(self):
        t = self.make([1500] * 6, count=4, fixed={4, 5})
        for rnd, pairs in self.rounds(t):
            self.assertFalse(any({a, b} == {4, 5} for a, b in pairs))
            if rnd < 4:   # every R plays every round (F need not)
                on = {x for pq in pairs for x in pq}
                self.assertTrue({0, 1, 2, 3} <= on, f"round {rnd}: {pairs}")
            g = self.r_games(t)
            self.assertLessEqual(max(g) - min(g), 1)
        self.assertEqual(set(self.r_games(t)), {4})

    def test_estimated_meet_though_fixed_then_sit(self):
        # Two R rated alike whose window also holds two F: F need no games,
        # so the R meet each other often, the F sitting out then
        t = self.make([2400, 2420, 2380, 2700], count=20, max_diff=400, fixed={2, 3})
        met = 0
        for rnd, pairs in self.rounds(t):
            self.assertEqual({x for pq in pairs for x in pq} & {0, 1}, {0, 1},
                             f"round {rnd}: {pairs}")
            met += any({a, b} == {0, 1} for a, b in pairs)
        self.assertGreaterEqual(met, 5)

    def test_late_engine_catches_up_alone(self):
        t = self.make([1500] * 4, count=8)
        for rnd, _ in self.rounds(t):
            if rnd == 2:
                break
        t.add_engine("x")   # its Elo: the start Elo, 1500
        rnd = t.next_round(0)
        first = True
        for rnd, pairs in self.rounds(t, rnd):
            g = t._games_per_engine()
            if first or g[4] < min(g[:4]) - 1:
                # x is behind: only x plays
                self.assertEqual(len(pairs), 1, f"round {rnd}: {pairs}")
                self.assertIn(4, pairs[0])
            first = False
        g = t._games_per_engine()
        self.assertGreaterEqual(min(g), 8)

    def sitters(self, t, rnd=0, hook=None):
        """Play to the end; per round the engines that sat out."""
        out = []
        while t.has_round(rnd):
            if hook:
                rnd = hook(t, rnd)
            pairs = t.pairings(rnd)[0]
            on = {p for pair in pairs for p in pair}
            out.append({i for i in range(t.n) if i not in on})
            for w, b in pairs:
                t.record(rnd, w, b, "1/2-1/2")
            rnd += 1
        return out

    def test_fixed_takes_equal_turns_sitting_out(self):
        # 4 R + 1 F: someone sits out every round, each in turn
        t = self.make([1500] * 5, count=10, fixed={4})
        sat = self.sitters(t)
        for r in range(len(sat) - 5):
            self.assertEqual(len(sat[r]), 1, f"round {r}: {sat}")
            window = set().union(*sat[r:r + 5])
            self.assertEqual(window, set(range(5)), f"rounds {r}-{r + 4}: {sat}")
        self.assertEqual(set(self.r_games(t)), {10})
        self.assertGreaterEqual(t._games_per_engine()[4], 9)

    def test_fixed_does_not_catch_up(self):
        # An F that missed rounds (added late, or out of rating reach) plays
        # the next round, then just takes its turns: it never plays more
        # than 4 rounds in 5
        def add_late(t, rnd):
            if rnd == 5 and t.n == 4:
                t.add_engine("f")
                t.elo["known"]["f"], t.elo["fixed"]["f"] = 1500.0, True
                return t.next_round(rnd)
            return rnd

        def into_reach(t, rnd):
            if rnd == 5:
                t.elo["known"]["4"] = 1500.0
            return rnd

        for elos, hook in (([1500] * 4, add_late), ([1500] * 4 + [3000], into_reach)):
            t = self.make(elos, count=12, max_diff=200, fixed={4})
            sat = self.sitters(t, hook=hook)
            if hook is into_reach:
                self.assertTrue(all(4 in s for s in sat[:5]))
            self.assertNotIn(4, sat[5])
            for r in range(5, len(sat) - 5):
                self.assertTrue(any(4 in s for s in sat[r:r + 5]), f"round {r}: {sat}")
            self.assertEqual(set(self.r_games(t)), {12})

    def test_late_engine_with_one_opponent_sits_every_other_round(self):
        # The late engine's only opponent in range (3) has others to play,
        # so they don't meet in two rounds in a row (until no one else needs
        # games)
        t = self.make([1400, 1400, 1400, 1550], count=8, max_diff=150)
        for rnd, _ in self.rounds(t):
            if rnd == 2:
                break
        t.add_engine("x")
        t.elo["known"]["x"] = 1680.0
        prev = set()
        for rnd, pairs in self.rounds(t, t.next_round(0)):
            this = {frozenset(p) for p in pairs}
            if min(t._games_per_engine()[:3]) < 8:
                self.assertFalse(this & prev, f"round {rnd}: {pairs}")
            prev = this
        self.assertGreaterEqual(t._games_per_engine()[4], 8)

    def test_wishes_follow_the_rating_window(self):
        # R engine 0 at 1500; fixed opponents at 1500, 1500, 1550 and the
        # limit 1600: weights 1, 1, 0.55, 0.1 (a tenth at the limit), so 53
        # games share out as 20, 20, 11, 2. (With fewer opponents no one can
        # get more than every other game: no back-to-back rematches.)
        t = self.make([1500, 1500, 1500, 1550, 1600], count=53, max_diff=100,
                      fixed={1, 2, 3, 4})
        for _ in self.rounds(t):
            pass
        met = t._meetings()
        got = [met.get((0, q), 0) for q in (1, 2, 3, 4)]
        self.assertEqual(sum(got), 53)
        for n, want in zip(got, (20, 20, 11, 2)):
            self.assertLessEqual(abs(n - want), 1, got)

    def test_ignore_games_lost_on_time(self):
        for ignore in (False, True):
            t = self.make([1500, 1500], count=2)
            t.elo.update(ignore_time=ignore, k=100, k_settled=100)
            t.record(0, 0, 1, "1-0", "time forfeit")
            r = t.elo_history()[-1]
            self.assertEqual(r[0] == 1500, ignore)
            self.assertEqual(t.elo_games()[0], 1000 + (0 if ignore else 1))
            self.assertEqual(t._games_per_engine()[0], 1)   # still played

    def test_only_pair_may_repeat(self):
        t = self.make([1500, 1600], count=3, max_diff=150)
        for rnd, pairs in self.rounds(t):
            self.assertEqual(len(pairs), 1)
        self.assertEqual(rnd, 2)


class EloSingleTest(unittest.TestCase):
    def make(self, n=4, count=2, subject="1"):
        names = [str(i) for i in range(n)]
        t = Tournament(names, "elo1", count)
        t.elo.update(known={"0": 1600.0, "2": 1400.0}, games={},
                     fixed={"0": True}, subject=subject)
        return t

    def play(self, t, rnd=0, result="1-0"):
        while t.has_round(rnd):
            pairs = t.pairings(rnd)[0]
            self.assertEqual(len(pairs), 1)
            for w, b in pairs:
                t.record(rnd, w, b, result)
            rnd += 1
        return rnd

    def test_plays_each_opponent_count_times_alternating_colors(self):
        t = self.make(n=4, count=3)
        self.assertEqual(t.total_games, 9)
        self.assertEqual(self.play(t), 9)
        per = Counter(g["white"] if g["black"] == 1 else g["black"] for g in t.games)
        self.assertEqual(per, {0: 3, 2: 3, 3: 3})
        whites = sum(g["white"] == 1 for g in t.games)
        self.assertIn(whites, (4, 5))
        for j in (0, 2, 3):   # colors alternate against each opponent
            cols = [g["white"] == 1 for g in t.games if j in (g["white"], g["black"])]
            self.assertTrue(all(a != b for a, b in zip(cols, cols[1:])), cols)
        # Each opponent once before any twice
        firsts = [g["white"] if g["black"] == 1 else g["black"] for g in t.games[:3]]
        self.assertEqual(sorted(firsts), [0, 2, 3])

    def test_only_subject_changes_elo(self):
        t = self.make()
        self.assertEqual(t.elo_fixed(), [True, False, True, True])
        self.play(t)
        start = t.elo_history()[0]
        end = t.elo_history()[-1]
        self.assertEqual([end[i] for i in (0, 2, 3)], [start[i] for i in (0, 2, 3)])
        self.assertEqual(start[3], 1500.0)   # unknown: the start Elo
        self.assertNotEqual(end[1], start[1])

    def test_others_estimated_unless_fixed_when_not_fix_others(self):
        # "0" has a fixed Elo of its own, "2" and "3" not
        t = self.make()
        t.elo["fix_others"] = False
        self.assertEqual(t.elo_fixed(), [True, False, False, False])
        self.play(t)
        start, end = t.elo_history()[0], t.elo_history()[-1]
        self.assertEqual(end[0], start[0])
        self.assertTrue(all(end[i] != start[i] for i in (1, 2, 3)))
        # Saved and loaded with the tournament
        t2 = Tournament.from_dict(t.to_dict())
        self.assertFalse(t2.elo["fix_others"])
        self.assertEqual(t2.elo_fixed(), t.elo_fixed())

    def test_added_opponent_catches_up_and_round_trip(self):
        t = self.make(n=3, count=2)
        rnd = 0
        for _ in range(3):
            for w, b in t.pairings(rnd)[0]:
                t.record(rnd, w, b, "1/2-1/2")
            rnd += 1
        t.add_engine("x")
        t.remove_engine(0)   # subject (by name) stays the estimated one
        self.assertEqual(t.names[t.elo_subject()], "1")
        rnd = t.next_round(rnd)
        self.assertEqual(t.pairings(rnd)[0][0].count(t.names.index("x")), 1)
        t2 = Tournament.from_dict(t.to_dict())
        self.assertEqual(t2.elo_subject(), t.elo_subject())
        self.play(t2, rnd)
        met = t2._meetings()
        s = t2.elo_subject()
        self.assertEqual({met.get((min(s, j), max(s, j))) for j in range(t2.n) if j != s}, {2})


class ExtendTest(unittest.TestCase):
    def test_set_count_keeps_played_rounds(self):
        for fmt, n in (("rr", 3), ("rr", 4), ("swiss", 5)):
            t = Tournament([str(i) for i in range(n)], fmt, 2)
            before = [t.pairings(r) for r in range(2)]
            for r in range(2):
                play_round(t, r)
            t.set_count(4)
            self.assertEqual([t.pairings(r) for r in range(2)], before, fmt)
            self.assertEqual(t.count, 4)

    def test_min_count(self):
        t = Tournament(list("abc"), "rr", 3)   # 3 rounds per cycle
        self.assertEqual(t.min_count(0), 1)
        self.assertEqual(t.min_count(3), 2)
        s = Tournament(list("abcd"), "swiss", 5)
        self.assertEqual(s.min_count(2), 3)

    def test_round_trip_with_larger_count(self):
        t = Tournament(list("abcd"), "swiss", 2)
        for r in range(2):
            play_round(t, r, "1/2-1/2")
        t2 = Tournament.from_dict({**t.to_dict(), "count": 3})
        self.assertEqual(t2.total_rounds, 3)
        self.assertEqual(len(t2.games), 4)
        self.assertEqual(len(t2.pairings(2)[0]), 2)


class EngineChangeTest(unittest.TestCase):
    def play_all(self, t: Tournament, rnd: int = 0):
        while t.has_round(rnd):
            for w, b in t.pairings(rnd)[0]:
                if not t.has_game(rnd, w, b):
                    t.record(rnd, w, b, "1-0")
            rnd += 1

    def test_rr_added_engine_catches_up_and_all_pairs_play(self):
        t = Tournament(list("abcdef"), "rr", 2)
        for r in range(6):   # past the first cycle (5 rounds)
            play_round(t, r)
        t.add_engine("x")
        rnd = t.next_round(0)
        first = t.pairings(rnd)[0]
        self.assertIn(6, first[0])   # x plays first
        self.play_all(t, rnd)
        meetings = Counter(frozenset((g["white"], g["black"])) for g in t.games)
        self.assertEqual(len(meetings), 21)
        self.assertEqual(set(meetings.values()), {2})

    def test_rr_removed_engine_takes_its_games(self):
        t = Tournament(list("abcde"), "rr", 1)
        play_round(t, 0)
        play_round(t, 1)
        t.remove_engine(1)
        self.assertTrue(all(1 not in (g["white"], g["black"]) or t.names[1] == "c"
                            for g in t.games))
        self.assertEqual(t.names, list("acde"))
        self.play_all(t, t.next_round(0))
        meetings = Counter(frozenset((g["white"], g["black"])) for g in t.games)
        self.assertEqual((len(meetings), set(meetings.values())), (6, {1}))
        t2 = Tournament.from_dict(t.to_dict())
        self.assertEqual(t2._rr, t._rr)

    def test_elo_added_engine_catches_up(self):
        t = Tournament(list("abcd"), "elo", 4)
        for r in range(2):
            for w, b in t.pairings(r)[0]:
                t.record(r, w, b, "1-0")
        t.add_engine("x")
        rnd = t.next_round(2)
        self.assertEqual({p for pair in t.pairings(rnd)[0] for p in pair} & {4}, {4})
        self.play_all(t, rnd)
        per = [0] * t.n
        for g in t.games:
            per[g["white"]] += 1
            per[g["black"]] += 1
        self.assertTrue(all(c >= 4 for c in per))
        self.assertEqual(per[4], 4)


class EloKeptTest(unittest.TestCase):
    """A game's Elo changes are worked out when it ends and kept: later
    settings apply only to games still to come."""

    def make(self):
        t = Tournament(list("abcd"), "elo", 6)
        t.elo.update(known={"a": 1500.0, "b": 1500.0, "c": None, "d": None},
                     games={"a": 0, "b": 0}, fixed={n: False for n in "abcd"})
        return t

    def cfg(self, t, **kw):
        cfg = dict(t.elo, start={}, adjust=[])   # as the dialog sends it
        cfg.update(kw)
        return cfg

    def test_settings_apply_to_later_games_only(self):
        t = self.make()
        t.record(0, 0, 1, "1-0")
        t.record(0, 2, 3, "1/2-1/2")
        before = t.elo_history()[-1]
        t.set_elo(self.cfg(t, k=20.0, k_settled=10.0, initial=1000.0))
        self.assertEqual(t.elo_history()[-1], before)
        self.assertEqual(t.elo_history()[0][2], 1500.0)   # its start stays
        t.record(1, 0, 2, "1-0")
        dw, db, _, _ = t.elo_changes()[id(t.games[-1])]
        self.assertLessEqual(abs(dw), 20.0)
        self.assertAlmostEqual(dw, -db)
        # Saved and loaded: the same
        t2 = Tournament.from_dict(t.to_dict())
        self.assertEqual(t2.elo_history(), t.elo_history())

    def test_ignore_time_as_set_when_the_game_ended(self):
        t = self.make()
        t.record(0, 0, 1, "1-0", "time forfeit")   # counts: not ignored then
        counted = t.elo_history()[-1]
        t.set_elo(self.cfg(t, ignore_time=True))
        self.assertEqual(t.elo_history()[-1], counted)
        t.record(1, 2, 3, "1-0", "time forfeit")   # ignored now
        self.assertEqual(t.elo_history()[-1][2:], counted[2:])
        self.assertEqual(t.elo_games(), [1, 1, 0, 0])
        t.set_elo(self.cfg(t, ignore_time=False))
        self.assertEqual(t.elo_games(), [1, 1, 0, 0])

    def test_older_file_rated_by_its_settings(self):
        t = self.make()
        t.elo.update(k=100.0, k_settled=100.0)
        t.record(0, 0, 1, "1-0")
        t.record(1, 0, 2, "0-1", "time forfeit")
        want = t.elo_history()
        d = t.to_dict()
        for e in d["events"]:
            del e["elo"]   # as saved by older versions
        del d["elo"]["start"]
        t2 = Tournament.from_dict(d)
        self.assertEqual(t2.elo_history(), want)
        self.assertTrue(all("elo" in g for g in t2.games))

    def test_resume_continues_from_saved_elo(self):
        t = self.make()
        t._pairings = {0: ([(0, 1), (2, 3)], None)}
        t.record(0, 0, 1, "1-0")
        t.record(0, 2, 3, "1-0")
        r = t.elo_history()[-1]
        g = t.elo_games()
        saved = {i: (round(r[i]), g[i]) for i in range(4)}
        self.assertEqual(t.adopt_elos(saved), [])   # nothing changed
        saved[1] = (1700, 25)   # rated by another tournament since
        self.assertEqual(t.adopt_elos(saved), ["b"])
        self.assertEqual(t.elo_history()[-1][1], 1700.0)
        self.assertEqual(t.elo_games()[1], 25)
        self.assertEqual(t.elo_jumps(), [(1, 1, r[1], 1700.0)])
        t.record(1, 1, 0, "1/2-1/2")
        self.assertEqual(t.elo_changes()[id(t.games[-1])][2], 1700.0)   # Elo before
        self.assertEqual(t.elo_games()[1], 26)
        t2 = Tournament.from_dict(t.to_dict())
        self.assertEqual(t2.elo_history(), t.elo_history())
        self.assertEqual(t2.elo_jumps(), t.elo_jumps())

    def test_resume_mid_round(self):
        # b played in the round to continue: its saved Elo includes that game
        t = self.make()
        t._pairings = {0: ([(0, 1), (2, 3)], None)}
        t.record(0, 0, 1, "0-1")
        d_b = t.elo_changes()[id(t.games[-1])][1]
        self.assertEqual(t.adopt_elos({1: (1650, 30)}), ["b"])
        self.assertEqual(t.elo_history()[-1][1], 1650.0)
        self.assertEqual(t.elo_games()[1], 30)
        self.assertAlmostEqual(t.elo_jumps()[0][3], 1650.0 - d_b, places=2)


if __name__ == "__main__":
    unittest.main()
