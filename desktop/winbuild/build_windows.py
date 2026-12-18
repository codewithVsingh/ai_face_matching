"""Build the Windows program and, when Inno Setup is installed, its installer.

    python build_windows.py                # PyInstaller folder in dist/EventLens
    python build_windows.py --installer    # also dist/EventLensDesktop-<version>-setup.exe (needs Inno Setup 6)

Run it from a clean virtual environment with requirements-build.txt installed. Nothing here signs the
program: without a code-signing certificate Windows shows "unknown publisher" (see README.md). Release
signing of the update manifest is a separate step: make_release.py.
"""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT))


def make_icon(target: Path) -> None:
    from eventlens_desktop.tray import _image

    _image(False).save(target, sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64)])


def find_iscc() -> str | None:
    for p in (shutil.which("iscc"), r"C:\Program Files (x86)\Inno Setup 6\ISCC.exe", r"C:\Program Files\Inno Setup 6\ISCC.exe",
              str(Path.home() / "AppData" / "Local" / "Programs" / "Inno Setup 6" / "ISCC.exe")):
        if p and Path(p).is_file():
            return p
    return None


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--installer", action="store_true")
    a = ap.parse_args()
    from eventlens_desktop import paths

    make_icon(HERE / "eventlens.ico")
    subprocess.check_call(
        [sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", "--distpath", str(ROOT / "dist"),
         "--workpath", str(ROOT / "build"), str(HERE / "eventlens.spec")],
        cwd=ROOT,
    )
    exe = ROOT / "dist" / "EventLens" / "EventLens.exe"
    print(f"built {exe} ({paths.VERSION})")
    if a.installer:
        iscc = find_iscc()
        if not iscc:
            print("Inno Setup 6 was not found, so no installer was made. Install it from https://jrsoftware.org/isinfo.php and run again.")
            return 2
        subprocess.check_call([iscc, f"/DAppVersion={paths.VERSION}", f"/DSourceDir={ROOT / 'dist' / 'EventLens'}",
                               f"/DOutputDir={ROOT / 'dist'}", str(HERE / "installer.iss")])
    return 0


if __name__ == "__main__":
    sys.exit(main())
