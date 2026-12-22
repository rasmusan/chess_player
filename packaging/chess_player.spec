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
import importlib.util
import os

ROOT   = os.path.abspath(os.path.join(SPECPATH, ".."))
PKG    = os.path.join(ROOT, "chess_player")
ASSETS = os.path.join(PKG, "assets")
ICON   = os.path.join(ASSETS, "chess_player.ico")

def _is_module(name):
    try:
        return importlib.util.find_spec(name) is not None
    except Exception:   # e.g. typing.Optional: typing is no package
        return False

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
                # "from tkinter import filedialog" imports a submodule
                app_imports.add(node.module)
                for n in node.names:
                    if _is_module(f"{node.module}.{n.name}"):
                        app_imports.add(f"{node.module}.{n.name}")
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

# Fail the build if a module the app imports was left out (the app's own
# code isn't analysed, so a miss here would only show when the app runs)
import zipfile
_bundled = {name for name, _, _ in a.pure}
_base = os.path.join(workpath, "base_library.zip")   # stdlib core modules
if os.path.exists(_base):
    with zipfile.ZipFile(_base) as _z:
        for _n in _z.namelist():
            _n = _n[:-len(".pyc")].replace("/", ".") if _n.endswith(".pyc") else ""
            _bundled.add(_n[:-len(".__init__")] if _n.endswith(".__init__") else _n)
_missing = []
for _m in app_imports:
    _spec = importlib.util.find_spec(_m) if _is_module(_m) else None
    if _spec and str(_spec.origin).endswith(".py") and _m not in _bundled:
        _missing.append(_m)
if _missing:
    raise SystemExit(f"Modules missing from the bundle: {', '.join(sorted(_missing))}")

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
