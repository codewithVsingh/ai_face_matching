"""Only one copy of the app runs per Windows user (22.6). A second start opens the first one's page."""

from __future__ import annotations

import contextlib
import json
import os
import sys
import urllib.error
import urllib.request

from eventlens_desktop import paths

_handle = None  # kept for the life of the process
NAME = "Local\\EventLensDesktopSingleInstance"


def acquire() -> bool:
    """True if this process is the only copy. On Windows a named mutex; elsewhere a lock file."""
    global _handle
    if sys.platform == "win32":
        import ctypes

        k = ctypes.windll.kernel32
        k.CreateMutexW.restype = ctypes.c_void_p
        h = k.CreateMutexW(None, False, NAME)
        if ctypes.get_last_error() == 183 or k.GetLastError() == 183:  # ERROR_ALREADY_EXISTS
            k.CloseHandle(ctypes.c_void_p(h))
            return False
        _handle = h
        return True
    import fcntl  # pragma: no cover - not Windows

    f = open(paths.home() / "instance.lock", "w")  # noqa: SIM115 - held on purpose
    try:
        fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        return False
    _handle = f
    return True


def release() -> None:
    global _handle
    if _handle is None:
        return
    if sys.platform == "win32":
        import ctypes

        ctypes.windll.kernel32.CloseHandle(ctypes.c_void_p(_handle))
    else:  # pragma: no cover
        _handle.close()
    _handle = None


def _file():
    return paths.home() / "session.json"


def publish(port: int, secret: str) -> None:
    """Where the running copy listens, so a second start can open it. Private to this user's folder."""
    _file().write_text(json.dumps({"port": port, "secret": secret, "pid": os.getpid()}), encoding="utf-8")


def forget() -> None:
    with contextlib.suppress(OSError):
        _file().unlink()


def running_link() -> str | None:
    """The page of the copy that is running, if it answers."""
    try:
        d = json.loads(_file().read_text(encoding="utf-8"))
        link = f"http://127.0.0.1:{int(d['port'])}/?k={d['secret']}"
        urllib.request.urlopen(f"http://127.0.0.1:{int(d['port'])}/health", timeout=2).close()
        return link
    except (OSError, ValueError, KeyError, urllib.error.URLError):
        return None
