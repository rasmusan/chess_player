"""PyInstaller entry script: runs the chess_player package shipped as plain
source in <bundle>/app/ (see chess_player.spec).

Keeping the app's own code out of PyInstaller's analysis lets the build reuse
its cached analysis when only app code changed, which saves most of the build
time. This file must stay unchanged for that cache to remain valid.
"""

import os
import runpy
import sys

sys.path.insert(0, os.path.join(sys._MEIPASS, "app"))
runpy.run_module("chess_player", run_name="__main__", alter_sys=True)
