"""Game-end detection tests. Run from the repository root:  python -m unittest"""

import unittest

import chess

from chess_player.game import game_outcome


def play(moves: str, fen: str = chess.STARTING_FEN) -> chess.Board:
    board = chess.Board(fen)
    for san in moves.split():
        board.push_san(san)
    return board


class GameOutcomeTest(unittest.TestCase):
    def test_threefold_only_when_it_occurred(self):
        # The start position (White to move) occurs a second time after
        # 2...Ng8 and a third after 4...Ng8. After 4.Ng1 Black *could* claim
        # by playing Ng8, but the game isn't over until Black does.
        board = play("Nf3 Nf6 Ng1 Ng8 Nf3 Nf6 Ng1")
        self.assertTrue(board.can_claim_threefold_repetition())
        self.assertIsNone(game_outcome(board))
        board.push_san("Ng8")
        self.assertEqual(game_outcome(board).termination,
                         chess.Termination.THREEFOLD_REPETITION)

    def test_fifty_moves_only_after_100_half_moves(self):
        board = chess.Board("8/8/8/4k3/8/8/2K5/7R w - - 99 80")
        self.assertIsNone(game_outcome(board))
        board.push_san("Rh2")
        self.assertEqual(game_outcome(board).termination, chess.Termination.FIFTY_MOVES)

    def test_mate_on_100th_half_move_is_mate(self):
        board = play("Qg7#", "7k/5Q2/6K1/8/8/8/8/8 w - - 99 80")
        self.assertEqual(game_outcome(board).winner, chess.WHITE)


if __name__ == "__main__":
    unittest.main()
