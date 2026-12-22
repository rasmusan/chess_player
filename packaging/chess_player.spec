# PyInstaller spec — builds two executables sharing one folder:
#   ChessPlayer.exe      windowed GUI app (what the Start menu shortcut runs)
#   chess_player_cli.exe console app, for --nogui runs and seeing console output
#
# Run via build.ps1 (or: pyinstaller packaging/chess_player.spec from repo root).
#
# Fast rebuilds: PyInstaller analyses only packaging/launcher.py, plus the
# modules the app imports (found below and passed as hiddenimports). The app's
# own .py files are copied into the bundle unanalysed, under app/. So changing
# app code reuses the cached analysis (~40 s saved); the analysis only reruns
# when the set of imported modules changes.

import ast
import os

ROOT   = os.path.abspath(os.path.join(SPECPATH, ".."))
PKG    = os.path.join(ROOT, "chess_player")
ASSETS = os.path.join(PKG, "assets")
ICON   = os.path.join(ASSETS, "chess_player.ico")

app_files = []      # (dest name, source path, typecode) for COLLECT
app_imports = set()
for dirpath, dirnames, filenames in os.walk(PKG):
    dirnames[:] = [d for d in dirnames if d not in ("__pycache__", "assets")]
    for fn in filenames:
        if not fn.endswith(".py"):
            continue
        src = os.path.join(dirpath, fn)
        app_files.append((os.path.join("app", os.path.relpath(src, ROOT)), src, "DATA"))
        with open(src, encoding="utf-8") as f:
            tree = ast.parse(f.read(), src)
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                app_imports.update(n.name for n in node.names)
            elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                app_imports.add(node.module)
app_imports = sorted(m for m in app_imports if m.split(".")[0] != "chess_player")

a = Analysis(
    [os.path.join(SPECPATH, "launcher.py")],
    pathex=[ROOT],
    hiddenimports=app_imports,
    datas=[(ASSETS, "assets")],
    # Not used by the app. Leaving them out makes the build faster and the app
    # smaller. ssl (OpenSSL, ~6 MB) is only an optional import of stdlib
    # modules; Pillow only needs PNG support (AVIF alone is ~7.5 MB).
    excludes=["numpy", "matplotlib", "scipy", "pandas", "IPython", "pytest",
              "ssl", "_ssl",
              "PIL._avif", "PIL.AvifImagePlugin", "PIL._webp", "PIL.WebPImagePlugin",
              "PIL._imagingcms", "PIL.ImageCms", "PIL._imagingft",
              # PyInstaller appends "__main__" to this list in place, so the
              # cached analysis always looked out of date and every build
              # redid it (~40 s). Listing it here keeps the cache valid.
              "__main__"],
)
pyz = PYZ(a.pure)

gui_exe = EXE(
    pyz, a.scripts, [],
    exclude_binaries=True,
    name="ChessPlayer",
    console=False,
    icon=ICON,
)
cli_exe = EXE(
    pyz, a.scripts, [],
    exclude_binaries=True,
    name="chess_player_cli",
    console=True,
    icon=ICON,
)

coll = COLLECT(
    gui_exe, cli_exe,
    a.binaries, a.datas + app_files,
    name="ChessPlayer",
)
