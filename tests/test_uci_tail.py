import unittest
from chess_player.game import last_bestmove, uci_tail


class FakeEngine:
    def __init__(self, log):
        self.log = log


class UciTailTest(unittest.TestCase):
    def test_from_last_position_on(self):
        e = FakeEngine([(">", "position startpos"), (">", "go"), ("<", "bestmove e2e4"),
                        (">", "position startpos moves e2e4 e7e5"), (">", "go wtime 1200"),
                        ("<", "bestmove (none)")])
        self.assertEqual(uci_tail(e), ["    > position startpos moves e2e4 e7e5",
                                       "    > go wtime 1200", "    < bestmove (none)"])
        self.assertEqual(last_bestmove(e), "bestmove (none)")

    def test_long_exchange_keeps_position_go_and_newest(self):
        e = FakeEngine([(">", "position startpos"), (">", "go")]
                       + [("<", f"info depth {i}") for i in range(50)] + [("<", "bestmove")])
        lines = uci_tail(e, max_lines=10)
        self.assertEqual(lines[:2], ["    > position startpos", "    > go"])
        self.assertEqual(lines[-1], "    < bestmove")
        self.assertEqual(len(lines), 11)   # 10 kept plus the gap marker

    def test_no_bestmove(self):
        self.assertEqual(last_bestmove(FakeEngine([(">", "go")])), "")

    def test_bestmove_of_an_earlier_move_is_not_reported(self):
        e = FakeEngine([(">", "position startpos"), (">", "go"), ("<", "bestmove e2e4"),
                        (">", "position startpos moves e2e4 e7e5"), (">", "go"),
                        ("<", "info string thinking"), (">", "stop")])
        self.assertEqual(last_bestmove(e), "")


if __name__ == "__main__":
    unittest.main()
