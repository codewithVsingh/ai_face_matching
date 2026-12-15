"""Links in guest e-mails (Phase 14): confirm, unsubscribe, return to the gallery.

The token for a subscription is DERIVED, not stored: `<id>.<HMAC(secret_key, purpose:id)>`. Nothing
secret sits in the database, every mail can carry a working link, and a link stops working the moment
its subscription row is gone (unsubscribe, link revoked, event archived or deleted). Each purpose has
its own MAC, so an unsubscribe link can never be used to open the gallery. Changing `secret_key`
invalidates every outstanding link."""

from __future__ import annotations

import base64
import hashlib
import hmac
import uuid

from app.config import get_settings

PURPOSES = ("confirm", "unsub", "return")


def _mac(purpose: str, obj_id: uuid.UUID) -> bytes:
    key = get_settings().secret_key.encode()
    return hmac.new(key, f"{purpose}:{obj_id}".encode(), hashlib.sha256).digest()[:18]


def _b64(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def _unb64(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def sign(purpose: str, obj_id: uuid.UUID) -> str:
    if purpose not in PURPOSES:
        raise ValueError("unknown token purpose")
    return f"{_b64(obj_id.bytes)}.{_b64(_mac(purpose, obj_id))}"


def verify(purpose: str, token: str) -> uuid.UUID | None:
    """The id the token was issued for, or None for anything malformed, forged or of another purpose."""
    try:
        id_part, mac_part = token.split(".", 1)
        obj_id = uuid.UUID(bytes=_unb64(id_part))
        given = _unb64(mac_part)
    except (ValueError, TypeError):
        return None
    return obj_id if hmac.compare_digest(given, _mac(purpose, obj_id)) else None
