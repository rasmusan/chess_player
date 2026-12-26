"""Column widths of the main window. Run from the repository root:
python -m unittest"""

import unittest

from chess_player.gui.panes import column_widths


def cols(W, H=544, board=None, elo=0, tourn=0):
    return column_widths(W, H, board=board, elo=elo, tourn=tourn, graph_min=250,
                         board_floor=192, graph_floor=120, side_floor=140)


class ColumnWidthsTest(unittest.TestCase):
    def test_default_board_is_largest_square(self):
        self.assertEqual(cols(794), (544, 250, 0, 0))
        self.assertEqual(cols(1000), (544, 456, 0, 0))
        self.assertEqual(cols(1200, 900, elo=250, tourn=380), (320, 250, 250, 380))

    def test_user_board_width(self):
        self.assertEqual(cols(1000, board=400), (400, 600, 0, 0))
        self.assertEqual(cols(1000, board=700), (544, 456, 0, 0))   # height-limited
        self.assertEqual(cols(600, board=540), (480, 120, 0, 0))    # graphs keep their floor

    def test_wide_side_columns_are_squeezed(self):
        self.assertEqual(cols(1000, elo=400, tourn=500), (192, 120, 188, 500))
        self.assertEqual(cols(1000, elo=300, tourn=900), (192, 120, 140, 548))

    def test_widths_fill_the_window(self):
        for W in range(794, 2000, 37):
            for kw in ({}, {"board": 300}, {"elo": 250, "tourn": 700}, {"tourn": 400}):
                self.assertEqual(sum(cols(W, **kw)), W)


if __name__ == "__main__":
    unittest.main()
