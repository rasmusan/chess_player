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
    def make(self, n=6, count=6, max_diff=150.0):
        t = Tournament([str(i) for i in range(n)], "elo", count)
        t.elo.update(max_diff=max_diff, known={str(i): 1500.0 + 100 * i for i in range(n)},
                     games={str(i): 1000 for i in range(n)})
        return t

    def test_full_rounds_without_back_to_back_rematch(self):
        t = self.make()
        rnd, prev = 0, set()
        while t.has_round(rnd):
            pairs = t.pairings(rnd)[0]
            this = {frozenset(p) for p in pairs}
            players = [p for pair in pairs for p in pair]
            self.assertEqual(len(players), len(set(players)))
            # Chain 0-1-2-3-4-5 in range: 3 games, or 2 avoiding last round's.
            # Once 1-4 are done, 0 and 5 can only replay 1 and 4.
            if rnd < 6:
                self.assertFalse(this & prev, f"round {rnd}: {pairs}")
                self.assertGreaterEqual(len(pairs), 2, f"round {rnd}: {pairs}")
            for w, b in pairs:
                t.record(rnd, w, b, "1/2-1/2")
            prev, rnd = this, rnd + 1
        self.assertTrue(all(c >= 6 for c in t._games_per_engine()))

    def test_only_pair_may_repeat(self):
        t = self.make(n=2, count=3)
        for rnd in range(3):
            pairs = t.pairings(rnd)[0]
            self.assertEqual(len(pairs), 1)
            t.record(rnd, *pairs[0], "1/2-1/2")
        self.assertFalse(t.has_round(3))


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
