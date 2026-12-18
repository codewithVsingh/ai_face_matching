"""Phase 25: the studio's gallery access controls - a PIN to open a gallery, a PIN to download, one
expiry date for the whole gallery, and a view-only switch.

Honest limits (shown to the studio in the portal): a 4 to 8 digit PIN is a deterrent for a shared
link, not strong security, so every wrong try is counted per visitor address and per gallery and a
burst of wrong tries locks the gallery's PIN prompt for a while. "View only" switches the download
buttons off for every link and makes the viewer harder to save from; it cannot stop a screenshot.

The PINs are stored encrypted (`app.secretbox`) because the studio needs to read them back to tell its
clients. A copy of the database alone does not reveal them."""

from __future__ import annotations

import hmac
import re
from datetime import UTC, datetime

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app import secretbox
from app.models import Event
from app.ratelimit import FailureLimiter

PIN_RE = re.compile(r"^\d{4,8}$")

# per visitor address and gallery, and per gallery as a whole (so many addresses cannot add up)
pin_visitor_limiter = FailureLimiter("gallery-pin-visitor", 5, 15 * 60)
pin_gallery_limiter = FailureLimiter("gallery-pin-gallery", 40, 15 * 60)


def valid_pin(pin: str) -> str:
    """The PIN, or ValueError with a message safe to show."""
    pin = (pin or "").strip()
    if not PIN_RE.match(pin):
        raise ValueError("A PIN is 4 to 8 digits.")
    return pin


def set_pin(event: Event, kind: str, pin: str | None) -> None:
    """kind: "view" or "download". None or blank removes it."""
    value = None if pin is None or not pin.strip() else secretbox.encrypt(valid_pin(pin))
    setattr(event, f"{kind}_pin_enc", value)


def get_pin(event: Event, kind: str) -> str | None:
    """The PIN in clear text for the studio, or None (also when it cannot be read any more)."""
    token = getattr(event, f"{kind}_pin_enc")
    if not token:
        return None
    try:
        return secretbox.decrypt(token)
    except secretbox.SecretUnreadable:
        return None


def _wrong(kind: str) -> HTTPException:
    return HTTPException(
        status.HTTP_401_UNAUTHORIZED,
        {"code": f"wrong_{kind}_pin", "message": "That PIN is not right."},
    )


def check_pin(db: Session, event: Event, kind: str, given: str | None, visitor: str) -> None:
    """Raise unless `given` is the event's PIN of this kind. Wrong tries are counted and, past the
    limits, refused with 429 before the PIN is even compared."""
    vkey = f"{event.id}:{visitor}"
    gkey = str(event.id)
    pin_visitor_limiter.raise_if_blocked(db, vkey)
    pin_gallery_limiter.raise_if_blocked(db, gkey)
    stored = get_pin(event, kind)
    if stored is None:
        # a PIN is set but unreadable (key changed): closed, never open
        raise _wrong(kind)
    if not given or not hmac.compare_digest(given.strip().encode(), stored.encode()):
        pin_visitor_limiter.record_failure(db, vkey)
        pin_gallery_limiter.record_failure(db, gkey)
        db.commit()
        raise _wrong(kind)
    pin_visitor_limiter.clear(db, vkey)


def ensure_not_expired(event: Event, *, preview: bool = False) -> None:
    """For guests only: the studio's own preview always works. The photos stay; the studio can set
    a later date to open the gallery again."""
    if preview or event.gallery_expires_at is None:
        return
    if event.gallery_expires_at <= datetime.now(UTC):
        raise HTTPException(
            status.HTTP_410_GONE,
            {
                "code": "gallery_expired",
                "message": "This gallery has expired. Ask the photographer to open it again.",
            },
        )


def can_download(grant, event: Event) -> bool:
    """What a guest link may do once the studio's view-only switch is considered."""
    return bool(grant.can_download) and not event.view_only


def download_locked(event: Event, session) -> bool:
    """A download PIN is set and this guest has not typed it yet."""
    return event.download_pin_enc is not None and session.downloads_unlocked_at is None


def require_download(ctx) -> None:
    """403 unless this guest may download right now (link allows it, not view-only, PIN typed)."""
    if not can_download(ctx.grant, ctx.event):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Downloads are not allowed for this link")
    if download_locked(ctx.event, ctx.session):
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            {"code": "download_pin_required", "message": "Enter the download PIN first."},
        )
