"""The device token. Windows Credential Manager through `keyring` when it is installed; otherwise a
file in the app's state folder (%LOCALAPPDATA%, private to this Windows user by default). The token
is never printed, never logged and never sent anywhere but the paired server."""

from __future__ import annotations

import contextlib
import os
import sys

from eventlens_desktop import paths

SERVICE = "EventLensDesktop"
ACCOUNT = "device-token"


def _file():
    return paths.home() / "device.token"


def _restrict(path) -> None:
    """On Windows the file sits in %LOCALAPPDATA%, which only this user (and administrators) can read
    by default; the app does not change permissions (a wrong ACL change can lock the user out).
    Elsewhere the file is made private to the owner."""
    if sys.platform != "win32":
        with contextlib.suppress(OSError):
            os.chmod(path, 0o600)


def _keyring():
    try:
        import keyring  # type: ignore[import-not-found]

        return keyring
    except Exception:  # noqa: BLE001
        return None


def backend_name() -> str:
    return "Windows Credential Manager" if _keyring() else "a file in your private app-data folder"


def save(token: str) -> None:
    kr = _keyring()
    if kr is not None:
        try:
            kr.set_password(SERVICE, ACCOUNT, token)
            with contextlib.suppress(FileNotFoundError):
                _file().unlink()
            return
        except Exception:  # noqa: BLE001 - fall back to the file
            pass
    f = _file()
    f.write_text(token, encoding="utf-8")
    _restrict(f)


def load() -> str | None:
    kr = _keyring()
    if kr is not None:
        try:
            got = kr.get_password(SERVICE, ACCOUNT)
            if got:
                return got
        except Exception:  # noqa: BLE001
            pass
    f = _file()
    token = f.read_text(encoding="utf-8").strip() or None if f.exists() else None
    if token and kr is not None:
        # a key saved before the Windows credential store was available moves there, then the file goes
        # keep the file when that fails; it is tried again next time
        with contextlib.suppress(Exception):
            kr.set_password(SERVICE, ACCOUNT, token)
            f.unlink()
    return token


def clear() -> None:
    kr = _keyring()
    if kr is not None:
        with contextlib.suppress(Exception):
            kr.delete_password(SERVICE, ACCOUNT)
    with contextlib.suppress(FileNotFoundError):
        _file().unlink()
