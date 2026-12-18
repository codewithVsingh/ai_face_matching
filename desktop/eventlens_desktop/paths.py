"""Where the desktop app keeps its own files. Never inside a photographer's photo folders."""

from __future__ import annotations

import os
import sys
from pathlib import Path

VERSION = "0.2.0"


def frozen() -> bool:
    """True in the installed (PyInstaller) app."""
    return bool(getattr(sys, "frozen", False))


def home() -> Path:
    """State folder: EVENTLENS_DESKTOP_HOME (tests, disposable runs) or %LOCALAPPDATA%\\EventLensDesktop."""
    raw = os.environ.get("EVENTLENS_DESKTOP_HOME")
    if raw:
        p = Path(raw)
    else:
        base = os.environ.get("LOCALAPPDATA") or str(Path.home() / ".local" / "share")
        p = Path(base) / "EventLensDesktop"
    p.mkdir(parents=True, exist_ok=True)
    return p


def state_db() -> Path:
    return home() / "state.db"


def cache_dir() -> Path:
    p = home() / "cache"
    p.mkdir(parents=True, exist_ok=True)
    return p


def converted_dir() -> Path:
    p = cache_dir() / "converted"
    p.mkdir(parents=True, exist_ok=True)
    return p


def thumbs_dir() -> Path:
    p = cache_dir() / "thumbs"
    p.mkdir(parents=True, exist_ok=True)
    return p


def models_dir() -> Path:
    """The pinned YuNet model lives in the repository's models/ folder (EVENTLENS_MODELS overrides)."""
    raw = os.environ.get("EVENTLENS_MODELS")
    if raw:
        return Path(raw)
    if frozen():  # the installer puts the model next to the program
        return Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent)) / "models"
    return Path(__file__).resolve().parents[2] / "models"
