"""Engine name columns of the tournament panel. Run from the repository root:
python -m unittest"""

import unittest

from chess_player.gui.tournament_panel import name_widths


class NameWidthsTest(unittest.TestCase):
    def test_names_use_the_room_there_is(self):
        self.assertEqual(name_widths(40, 60, 29, 19, 20), (21, 20))

    def test_no_wider_than_the_longest_name(self):
        self.assertEqual(name_widths(200, 200, 29, 19, 20), (29, 29))

    def test_narrow_panel_keeps_a_few_characters(self):
        self.assertEqual(name_widths(10, 10, 29, 19, 20), (6, 6))


if __name__ == "__main__":
    unittest.main()
