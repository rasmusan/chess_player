"""Engine info: fixed and evaluated Elo. Run from the repository root:
python -m unittest"""

import json
import os
import tempfile
import unittest
from unittest import mock

from chess_player import settings


class EngineEloTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.file = os.path.join(self.dir.name, "info.json")
        p = mock.patch.object(settings, "_ENGINE_INFO_FILE", self.file)
        p.start()
        self.addCleanup(p.stop)
        self.addCleanup(self.dir.cleanup)
        self.exe = os.path.join(self.dir.name, "engine.exe")

    def write_raw(self, d: dict):
        with open(self.file, "w", encoding="utf-8") as f:
            json.dump({settings._info_key(self.exe): d}, f)

    def test_fixed_and_estimate_are_separate(self):
        settings.save_engine_info(self.exe, {"elo": 1600, "elo_games": 40,
                                             "elo_fixed": True, "elo_fixed_value": 1500})
        self.assertTrue(settings.engine_elo_fixed(self.exe))
        self.assertEqual(settings.engine_elo(self.exe), 1500)
        self.assertEqual(settings.load_engine_info(self.exe)["elo"], 1600)
        settings.save_engine_info(self.exe, {"elo_fixed": False})
        self.assertEqual(settings.engine_elo(self.exe), 1600)
        self.assertEqual(settings.engine_fixed_elo(self.exe), 1500)

    def test_estimate_written_while_fixed_keeps_fixed_value(self):
        settings.save_engine_info(self.exe, {"elo_fixed": True, "elo_fixed_value": 1500})
        settings.save_engine_info(self.exe, {"elo": 1720, "elo_games": 10})
        self.assertEqual(settings.engine_elo(self.exe), 1500)

    def test_old_file_fixed_elo_becomes_fixed_value(self):
        self.write_raw({"elo": 1800, "elo_games": 5, "elo_fixed": True})
        info = settings.load_engine_info(self.exe)
        self.assertEqual((info["elo_fixed_value"], info["elo"], info["elo_games"]),
                         (1800, None, 0))
        self.assertEqual(settings.engine_elo(self.exe), 1800)

    def test_old_file_estimate_stays_estimate(self):
        self.write_raw({"elo": 1700, "elo_games": 30})
        info = settings.load_engine_info(self.exe)
        self.assertEqual((info["elo"], info["elo_fixed_value"]), (1700, None))
        self.assertFalse(settings.engine_elo_fixed(self.exe))
        self.assertEqual(settings.engine_elo_games(self.exe), 30)


class RemoveEngineTest(unittest.TestCase):
    def test_remove_from_history_and_tournament_selection(self):
        with tempfile.TemporaryDirectory() as d:
            exe, other = os.path.join(d, "a.exe"), os.path.join(d, "b.exe")
            for p in (exe, other):
                open(p, "w").close()
            with mock.patch.object(settings, "_HISTORY_FILE", os.path.join(d, "h.json")), \
                 mock.patch.object(settings, "_TOURNAMENT_SETTINGS_FILE",
                                   os.path.join(d, "t.json")), \
                 mock.patch.object(settings, "list_profiles", lambda: []), \
                 mock.patch.object(settings, "APP_DIR", d):
                settings.save_engine_history(exe)
                settings.save_engine_history(other)
                settings.save_tournament_settings({"engines": [exe, other], "time": 60})
                self.assertTrue(settings.engine_removable(exe))
                settings.remove_engine_history(exe)
                self.assertEqual([p for _, p, _ in settings.engine_candidates()], [other])
                self.assertEqual(settings.load_tournament_settings(),
                                 {"engines": [other], "time": 60})
                self.assertTrue(os.path.isfile(exe))   # the file stays


if __name__ == "__main__":
    unittest.main()
