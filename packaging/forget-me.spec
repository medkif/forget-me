# PyInstaller recipe for the desktop app. Run in GitHub Actions only (release.yml):
#   python -m PyInstaller --noconfirm --clean packaging/forget-me.spec
#
# macOS: dist/Forget Me.app, a windowless app (LSUIElement) built as a folder in the bundle.
# Windows: dist/forget-me.exe, one file with no console window.
# Both contain the backend package and the frontend folder, nothing else from the repo.

import sys
from pathlib import Path

ROOT = Path(SPECPATH).resolve().parent
sys.path.insert(0, str(ROOT / "backend"))
from forgetme import __version__  # noqa: E402

a = Analysis(
    [str(ROOT / "packaging" / "launch.py")],
    pathex=[str(ROOT / "backend")],
    datas=[(str(ROOT / "frontend"), "frontend")],
    # Not used by the app. proxy.py belongs to the Docker setup only.
    excludes=["tkinter", "unittest", "pydoc", "sqlite3", "xmlrpc", "lib2to3", "forgetme.proxy"],
)
pyz = PYZ(a.pure)

if sys.platform == "darwin":
    exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="forget-me",
              console=False, upx=False)
    coll = COLLECT(exe, a.binaries, a.datas, name="forget-me", upx=False)
    app = BUNDLE(
        coll,
        name="Forget Me.app",
        version=__version__,
        info_plist={
            "CFBundleDisplayName": "Forget Me",
            "CFBundleShortVersionString": __version__,
            "LSUIElement": True,              # no Dock icon: the app's window is the browser tab
            "LSMinimumSystemVersion": "11.0",
        },
    )
else:
    exe = EXE(pyz, a.scripts, a.binaries, a.datas, [], name="forget-me",
              console=False, upx=False)
