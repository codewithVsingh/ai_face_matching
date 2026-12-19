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
from datetime import UTC, datetime

from app.config import get_settings

# Phase 17 adds the invitation purposes: `invite` (the invitation's own link; `extra` is its link
# version, so "Replace link" kills the old one), `rsvp` (a guest's right to change or withdraw THEIR
# reply; `extra` is the event id), `rsvp_confirm` and `rsvp_unsub` (the links in an RSVP e-mail).
# Phase 18: `report` (the read-only report link; `extra` is its link version) and `lead_confirm` /
# `lead_unsub` (the links in a lead's confirmation e-mail).
# Phase 19: `enquiry` (the studio's public enquiry form; the id is the workspace, `extra` its link
# version) and `doc` (a client's quotation, contract or invoice page; `extra` is the document's link
# version, so "Replace link" kills the old one).
PURPOSES = (
    "stop",  # 22.3: "stop sending me these", in a studio's message to its client
    "confirm",
    "unsub",
    "return",
    "invite",
    "feed",  # 22.7: the studio calendar subscription address (the id is the workspace, `extra` its version)
    "invite_guest",  # 22.7: a guest-list person's personal link on an invitation
    "rsvp",
    "rsvp_confirm",
    "rsvp_unsub",
    "report",
    "lead_confirm",
    "lead_unsub",
    "enquiry",
    "doc",
    "verify",
    "reset",
    "email_change",
    "email_cancel",
    "email_undo",
    "privacy",
    "favlist",  # 27.2: a guest's e-mailed list of favourites (open, confirm a share, withdraw)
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


def sign_timed(
    purpose: str, obj_id: uuid.UUID, ttl_seconds: int, extra: str = "", now: datetime | None = None
) -> str:
    """A token that also expires: `<id>.<expiry>.<MAC>` where the MAC covers the expiry and `extra`.
    Phase 22: `verify` (extra = the e-mail address being confirmed, so changing the address kills it)
    and `reset` (extra = a fingerprint of the current password hash, so it works once)."""
    if purpose not in PURPOSES:
        raise ValueError("unknown token purpose")
    exp = int((now or datetime.now(UTC)).timestamp()) + ttl_seconds
    return f"{_b64(obj_id.bytes)}.{exp}.{_b64(_mac(purpose, obj_id, f'{exp}|{extra}'))}"


def verify_timed(
    purpose: str, token: str, extra: str = "", now: datetime | None = None
) -> uuid.UUID | None:
    try:
        id_part, exp_part, mac_part = token.split(".", 2)
        obj_id = uuid.UUID(bytes=_unb64(id_part))
        exp = int(exp_part)
        given = _unb64(mac_part)
    except (ValueError, TypeError):
        return None
    if exp < int((now or datetime.now(UTC)).timestamp()):
        return None
    ok = hmac.compare_digest(given, _mac(purpose, obj_id, f"{exp}|{extra}"))
    return obj_id if ok else None


def grant_token(grant_id: uuid.UUID) -> str:
    """Derive a deterministic 256-bit secret link token from a grant's UUID and server key.

    The database stores only `sha256(token)`, never this secret, while authorized server calls
    can reconstruct the exact URL/QR code without breaking already-printed venue QR codes.
    """
    key = get_settings().secret_key.encode()
    digest = hmac.new(key, f"grant:{grant_id}".encode(), hashlib.sha256).digest()
    return _b64(digest)


def recoverable_grant_token(grant_id: uuid.UUID, stored_hash: str) -> str | None:
    """Return the derived link token iff its SHA-256 matches `stored_hash` (False for legacy random grants)."""
    from app.security import token_hash

    candidate = grant_token(grant_id)
    return candidate if hmac.compare_digest(token_hash(candidate), stored_hash) else None
