# PyInstaller build of the EventLens desktop program: one folder (not one file), no console window.
# Run through build_windows.py, which prepares the icon and the model first.
from pathlib import Path

from PyInstaller.utils.hooks import collect_submodules

HERE = Path(SPECPATH)
ROOT = HERE.parent
MODEL = ROOT.parent / "models" / "face_detection_yunet_2026may.onnx"
assert MODEL.is_file(), f"the face model is missing: {MODEL} (afm models download)"

a = Analysis(
    [str(HERE / "launch.py")],
    pathex=[str(ROOT)],
    datas=[(str(ROOT / "eventlens_desktop" / "static"), "eventlens_desktop/static"), (str(MODEL), "models")],
    hiddenimports=collect_submodules("uvicorn") + ["keyring.backends.Windows", "pystray._win32", "win32ctypes.core"],
    excludes=["tkinter", "matplotlib", "scipy", "pandas", "pytest"],
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz, a.scripts, [], exclude_binaries=True, name="EventLens", console=False,
    icon=str(HERE / "eventlens.ico"), version=str(HERE / "version_info.txt") if (HERE / "version_info.txt").exists() else None,
)
coll = COLLECT(exe, a.binaries, a.datas, name="EventLens")
