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

# Phase 17 adds the invitation purposes: `invite` (the invitation's own link; `extra` is its link
# version, so "Replace link" kills the old one), `rsvp` (a guest's right to change or withdraw THEIR
# reply; `extra` is the event id), `rsvp_confirm` and `rsvp_unsub` (the links in an RSVP e-mail).
# Phase 18: `report` (the read-only report link; `extra` is its link version) and `lead_confirm` /
# `lead_unsub` (the links in a lead's confirmation e-mail).
PURPOSES = (
    "confirm",
    "unsub",
    "return",
    "invite",
    "rsvp",
    "rsvp_confirm",
    "rsvp_unsub",
    "report",
    "lead_confirm",
    "lead_unsub",
)


def _mac(purpose: str, obj_id: uuid.UUID, extra: str = "") -> bytes:
    key = get_settings().secret_key.encode()
    msg = f"{purpose}:{obj_id}" + (f":{extra}" if extra else "")
    return hmac.new(key, msg.encode(), hashlib.sha256).digest()[:18]


def _b64(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def _unb64(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def sign(purpose: str, obj_id: uuid.UUID, extra: str = "") -> str:
    if purpose not in PURPOSES:
        raise ValueError("unknown token purpose")
    return f"{_b64(obj_id.bytes)}.{_b64(_mac(purpose, obj_id, extra))}"


def peek(token: str) -> uuid.UUID | None:
    """The id a token CLAIMS to be for, before its MAC is checked. Only for looking up the row whose
    `extra` the MAC depends on (the invitation's link version); never trust it on its own."""
    try:
        return uuid.UUID(bytes=_unb64(token.split(".", 1)[0]))
    except (ValueError, TypeError, IndexError):
        return None


def verify(purpose: str, token: str, extra: str = "") -> uuid.UUID | None:
    """The id the token was issued for, or None for anything malformed, forged or of another purpose
    (or, when `extra` is used, of another version)."""
    try:
        id_part, mac_part = token.split(".", 1)
        obj_id = uuid.UUID(bytes=_unb64(id_part))
        given = _unb64(mac_part)
    except (ValueError, TypeError):
        return None
    return obj_id if hmac.compare_digest(given, _mac(purpose, obj_id, extra)) else None
