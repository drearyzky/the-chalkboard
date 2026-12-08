# PyInstaller build for The Chalkboard (Windows). Run through packaging\build.ps1, not by hand.
# One folder, two programs sharing one Python runtime:
#   The Chalkboard.exe   the app (no console window)
#   chalkboard-fmsave.exe the fmsave command line the app runs hidden (the PC has no Python)
from pathlib import Path

from PyInstaller.utils.hooks import collect_all

ROOT = Path(SPECPATH).parent
SRC = ROOT / "src" / "backroom"

datas = [
    (str(SRC / "ui"), "backroom/ui"),
    (str(SRC / "db" / "schema.sql"), "backroom/db"),
    (str(SRC / "data"), "backroom/data"),
]
binaries, hidden = [], ["keyring.backends.Windows", "fmsave.__main__"]
for package in ("fmsave", "webview"):
    d, b, h = collect_all(package)
    datas += d
    binaries += b
    hidden += h

app = Analysis([str(SRC / "__main__.py")], pathex=[str(ROOT / "src")], datas=datas, binaries=binaries,
               hiddenimports=hidden, excludes=["tkinter", "pytest"])
helper = Analysis([str(SRC / "fmsave_entry.py")], pathex=[str(ROOT / "src")], datas=datas, binaries=binaries,
                  hiddenimports=hidden, excludes=["tkinter", "pytest", "webview"])

app_exe = EXE(PYZ(app.pure), app.scripts, [], exclude_binaries=True, name="The Chalkboard",
              icon=str(ROOT / "packaging" / "icon.ico"), console=False, upx=False)
helper_exe = EXE(PYZ(helper.pure), helper.scripts, [], exclude_binaries=True, name="chalkboard-fmsave",
                 icon=str(ROOT / "packaging" / "icon.ico"), console=True, upx=False)

COLLECT(app_exe, app.binaries, app.datas, helper_exe, helper.binaries, helper.datas,
        upx=False, name="The Chalkboard")
