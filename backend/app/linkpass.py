"""22.7: the short-lived "pass" a visitor gets after typing the password of a private link (a client's
document, a report). It is an HMAC over the object, its link version and a fingerprint of the password
hash, plus an expiry: nothing is stored, changing or removing the password or replacing the link ends
every pass at once, and a pass for one object means nothing for another."""

from __future__ import annotations

import hashlib
import hmac
import time
import uuid

from app.config import get_settings

TTL_SECONDS = 12 * 3600


def _mac(namespace: str, obj_id: uuid.UUID, version: int, password_hash: str | None, exp: int) -> str:
    seed = hashlib.sha256((password_hash or "").encode()).hexdigest()[:16]
    key = get_settings().secret_key.encode()
    return hmac.new(key, f"{namespace}_pass:{obj_id}:{version}:{seed}:{exp}".encode(), hashlib.sha256).hexdigest()[:40]


def make(namespace: str, obj_id: uuid.UUID, version: int, password_hash: str | None, *, now: float | None = None) -> str:
    exp = int((now if now is not None else time.time()) + TTL_SECONDS)
    return f"{exp}.{_mac(namespace, obj_id, version, password_hash, exp)}"


def ok(namespace: str, obj_id: uuid.UUID, version: int, password_hash: str | None, value: str | None, *, now: float | None = None) -> bool:
    """No password = open to anyone holding the link."""
    if password_hash is None:
        return True
    try:
        exp_s, mac = (value or "").split(".", 1)
        exp = int(exp_s)
    except ValueError:
        return False
    if exp < (now if now is not None else time.time()):
        return False
    return hmac.compare_digest(mac, _mac(namespace, obj_id, version, password_hash, exp))
