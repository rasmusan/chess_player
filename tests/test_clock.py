"""Clock handling in a game. Run from the repository root:  python -m unittest"""

import contextlib
import io
import time
import unittest
from unittest import mock

from chess_player import game
from chess_player.game import Game


class FakeEngine:
    """Plays `moves` as (seconds to think, move or None)."""
    running, process = True, None
    last_depth = last_nodes = None

    def __init__(self, name, moves):
        self.name, self.moves, self.log = name, list(moves), []

    def new_game(self):
        pass

    def get_move(self, board, *args, **kw):
        self.log += [(">", "position"), (">", "go")]
        delay, move = self.moves.pop(0)
        time.sleep(delay)
        if move:
            self.log.append(("<", f"bestmove {move}"))
        return move, None


def play(white, black, total, inc):
    g = Game(FakeEngine("W", white), FakeEngine("B", black), total, inc, save_record=False)
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        result, pgn = g.run()
    return g, result, pgn, out.getvalue()


class ClockTest(unittest.TestCase):
    def test_overstepping_by_less_than_the_increment_loses_on_time(self):
        g, result, pgn, _ = play([(0.3, "e2e4")], [], 0.1, 3)
        self.assertEqual((result, g.reason), ("0-1", "time forfeit"))
        self.assertEqual(pgn.headers["Termination"], "time forfeit")
        self.assertLess(g.wtime, 0)   # no increment for a late move

    def test_a_little_overtime_is_allowed(self):
        with mock.patch.object(game, "OVERTIME_S", 0.5):   # wide, for slow machines
            g, result, _, _ = play([(0.15, "f2f3"), (0, "g2g4")],
                                   [(0, "e7e5"), (0, "d8h4")], 0.1, 3)
        self.assertEqual((result, g.reason), ("0-1", "checkmate"))
        self.assertLess(g.wtime, 6.0)   # the overtime is taken off the increment

    def test_overtime_is_not_given_anew_for_each_move(self):
        with mock.patch.object(game, "OVERTIME_S", 0.5):
            g, result, _, _ = play([(0.4, "f2f3"), (0.4, "g2g4")], [(0, "e7e5")], 0.1, 0)
        self.assertEqual((result, g.reason), ("0-1", "time forfeit"))

    def test_silent_engine_loses_on_time_and_its_exchange_is_logged(self):
        g, result, _, out = play([(0, "e2e4")], [(0.3, None)], 0.1, 3)
        self.assertEqual((result, g.reason), ("1-0", "time forfeit"))
        self.assertIn("UCI exchange", out)

    def test_increment_is_added_after_a_move_in_time(self):
        g, result, _, _ = play([(0, "f2f3"), (0, "g2g4")], [(0, "e7e5"), (0, "d8h4")], 5, 3)
        self.assertEqual((result, g.reason), ("0-1", "checkmate"))
        self.assertGreater(g.wtime, 10)

    def test_no_move_within_the_time_is_no_move(self):
        g, result, pgn, _ = play([(0, "e2e4"), (0, None)], [(0, "e7e5")], 5, 3)
        self.assertEqual((result, g.reason), ("0-1", "no move"))
        self.assertEqual(pgn.headers["Reason"], "no move")   # not the earlier bestmove


if __name__ == "__main__":
    unittest.main()
