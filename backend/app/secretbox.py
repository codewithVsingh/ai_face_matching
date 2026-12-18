"""Encryption for the few secrets the database has to keep and read back (22.2): one-time-code secrets,
and later each studio's payment keys. A copy of the database alone does not reveal them: the key lives
in the environment (`AFM_ENCRYPTION_KEY`)."""

from __future__ import annotations

import base64
import hashlib

from cryptography.fernet import Fernet, InvalidToken

from app.config import get_settings


class SecretUnreadable(RuntimeError):
    """The value was written with a different key, or has been altered."""


def _fernet() -> Fernet:
    s = get_settings()
    source = s.encryption_key
    if not source:
        if s.env not in ("dev", "test"):
            raise RuntimeError("AFM_ENCRYPTION_KEY is not set")
        source = "afm-dev-encryption:" + s.secret_key
    return Fernet(base64.urlsafe_b64encode(hashlib.sha256(source.encode()).digest()))


def encrypt(text: str) -> str:
    return _fernet().encrypt(text.encode()).decode()


def decrypt(token: str) -> str:
    try:
        return _fernet().decrypt(token.encode()).decode()
    except (InvalidToken, ValueError) as exc:
        raise SecretUnreadable("a stored secret cannot be read with the current key") from exc
