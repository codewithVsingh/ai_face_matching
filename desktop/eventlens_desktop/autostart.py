"""Start with Windows (22.6): one value under the current user's Run key. No administrator rights, no
service, nothing for other Windows users. Turning it off removes exactly that value."""

from __future__ import annotations

import contextlib
import sys

RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
VALUE = "EventLensDesktop"


def command() -> str:
    """What Windows starts at sign-in: the installed program, or this Python for a development run."""
    if getattr(sys, "frozen", False):
        return f'"{sys.executable}" --background'
    return f'"{sys.executable}" -m eventlens_desktop --background'


def _reg(reg=None):
    if reg is not None:
        return reg
    if sys.platform != "win32":
        return None
    import winreg

    return winreg


def supported(reg=None) -> bool:
    return _reg(reg) is not None


def is_enabled(reg=None) -> bool:
    w = _reg(reg)
    if w is None:
        return False
    try:
        with w.OpenKey(w.HKEY_CURRENT_USER, RUN_KEY, 0, w.KEY_READ) as k:
            return bool(w.QueryValueEx(k, VALUE)[0])
    except OSError:
        return False


def set_enabled(on: bool, reg=None) -> None:
    w = _reg(reg)
    if w is None:
        raise OSError("Starting with Windows is only available on Windows.")
    with w.CreateKeyEx(w.HKEY_CURRENT_USER, RUN_KEY, 0, w.KEY_SET_VALUE) as k:
        if on:
            w.SetValueEx(k, VALUE, 0, w.REG_SZ, command())
        else:
            with contextlib.suppress(FileNotFoundError):
                w.DeleteValue(k, VALUE)
