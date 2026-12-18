"""Build the Windows program and, when Inno Setup is installed, its installer.

    python build_windows.py                # PyInstaller folder in dist/EventLens
    python build_windows.py --installer    # also dist/EventLensDesktop-<version>-setup.exe (needs Inno Setup 6)

Run it from a clean virtual environment with requirements-build.txt installed. Nothing here signs the
program: without a code-signing certificate Windows shows "unknown publisher" (see README.md). Release
signing of the update manifest is a separate step: make_release.py.
"""

from __future__ import annotations

import argparse
import os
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


def sign(files: list[Path]) -> bool:
    """Sign files with the code-signing certificate named by EVENTLENS_SIGN_THUMBPRINT (its thumbprint in the
    Windows certificate store, including one that lives on a USB token or in a cloud signing service that
    appears there). Returns False when no certificate is configured: the build then stays unsigned and says so.
    EVENTLENS_SIGN_TIMESTAMP_URL (default: DigiCert's free timestamp service) keeps signatures valid after the
    certificate expires. Uses PowerShell's Set-AuthenticodeSignature, so the Windows SDK is not needed."""
    thumb = os.environ.get("EVENTLENS_SIGN_THUMBPRINT", "").replace(" ", "")
    if not thumb:
        return False
    if not thumb.isalnum():
        raise SystemExit("EVENTLENS_SIGN_THUMBPRINT must be the certificate's thumbprint (letters and digits only)")
    stamp = os.environ.get("EVENTLENS_SIGN_TIMESTAMP_URL", "http://timestamp.digicert.com")
    for f in files:
        script = (
            f"$c = Get-ChildItem Cert:\\CurrentUser\\My, Cert:\\LocalMachine\\My | Where-Object {{ $_.Thumbprint -eq '{thumb}' }} | Select-Object -First 1; "
            "if (-not $c) { Write-Error 'certificate not found in the Windows store'; exit 3 }; "
            f"$r = Set-AuthenticodeSignature -FilePath $env:SIGN_TARGET -Certificate $c -HashAlgorithm SHA256 -TimestampServer '{stamp}'; "
            "if ($r.Status -ne 'Valid' -and $r.Status -ne 'UnknownError') { Write-Error $r.StatusMessage; exit 4 }; "
            "Write-Output $r.Status"
        )
        subprocess.check_call(["powershell", "-NoProfile", "-NonInteractive", "-Command", script],
                              env={**os.environ, "SIGN_TARGET": str(f)})
        print(f"signed {f.name}")
    return True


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
    if not sign([exe]):
        print("NOT SIGNED: set EVENTLENS_SIGN_THUMBPRINT to sign with a code-signing certificate (Windows will warn 'unknown publisher').")
    if a.installer:
        iscc = find_iscc()
        if not iscc:
            print("Inno Setup 6 was not found, so no installer was made. Install it from https://jrsoftware.org/isinfo.php and run again.")
            return 2
        subprocess.check_call([iscc, f"/DAppVersion={paths.VERSION}", f"/DSourceDir={ROOT / 'dist' / 'EventLens'}",
                               f"/DOutputDir={ROOT / 'dist'}", str(HERE / "installer.iss")])
        sign([ROOT / "dist" / f"EventLensDesktop-{paths.VERSION}-setup.exe"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
