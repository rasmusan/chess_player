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

    def test_fixed_play_every_round_never_each_other(self):
        t = self.make([1500] * 6, count=4, fixed={4, 5})
        for rnd, pairs in self.rounds(t):
            self.assertFalse(any({a, b} == {4, 5} for a, b in pairs))
            if rnd < 4:
                self.assertEqual(len(pairs), 3, f"round {rnd}: {pairs}")
            g = self.r_games(t)
            self.assertLessEqual(max(g) - min(g), 1)
        self.assertEqual(set(self.r_games(t)), {4})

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

    def test_wishes_follow_the_rating_window(self):
        # R engine 0 at 1500; fixed opponents at 1500, 1550 and the limit
        # 1600: weights 1, 3/4, 1/2, so games 4:3:2 (16, 12, 8 of 36)
        t = self.make([1500, 1500, 1550, 1600], count=36, max_diff=100, fixed={1, 2, 3})
        for _ in self.rounds(t):
            pass
        met = t._meetings()
        got = [met.get((0, q), 0) for q in (1, 2, 3)]
        self.assertEqual(sum(got), 36)
        for n, want in zip(got, (16, 12, 8)):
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


if __name__ == "__main__":
    unittest.main()
