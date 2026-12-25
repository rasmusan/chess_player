"""Engine profile tests. Run from the repository root:  python -m unittest"""

import json
import os
import tempfile
import unittest
from unittest import mock

from chess_player import profiles


class ProfileLimitTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.patch = mock.patch.object(profiles, "PROFILES_DIR", self.dir.name)
        self.patch.start()

    def tearDown(self):
        self.patch.stop()
        self.dir.cleanup()

    def test_limit_saved_and_loaded(self):
        path = profiles.save_profile("x d3", "C:/e/x.exe", {"Hash": "16"},
                                     {"kind": "depth", "value": 3})
        p = profiles.load_profile(path)
        self.assertEqual(p["limit"], {"kind": "depth", "value": 3})
        self.assertEqual(profiles.limit_go_args(p["limit"]), "depth 3")
        self.assertEqual(profiles.limit_text({"kind": "movetime", "value": 200}),
                         "200 ms per move")

    def test_no_or_bad_limit_means_the_clock(self):
        path = profiles.save_profile("y", "C:/e/y.exe", {})
        self.assertIsNone(profiles.load_profile(path)["limit"])
        with open(path, "w", encoding="utf-8") as f:   # hand-edited, broken
            json.dump({"kind": profiles._KIND, "exe": "C:/e/y.exe",
                       "limit": {"kind": "depth", "value": "zero"}}, f)
        self.assertIsNone(profiles.load_profile(path)["limit"])
        self.assertIsNone(profiles.limit_go_args({"kind": "mate", "value": 2}))
        self.assertIsNone(profiles.limit_go_args({"kind": "depth", "value": 0}))


if __name__ == "__main__":
    unittest.main()
