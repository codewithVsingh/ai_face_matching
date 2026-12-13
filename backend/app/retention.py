"""Retention sweeps: remove guest-side derived data when its reason to exist has ended.

Run periodically by the worker (and callable from tests). Idempotent.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from sqlalchemy import delete, or_, select, update
from sqlalchemy.orm import Session

from app import exports
from app.models import ConsentRecord, Favorite, GuestMatch, GuestSession

# Ended sessions are kept this long (for support/audit context) before the row itself is removed.
SESSION_ROW_GRACE = timedelta(days=7)


def purge_guest_data(db: Session, now: datetime | None = None) -> dict[str, int]:
    """Matches, favourites and consent of expired/revoked guest sessions; old session rows.

    Consent *records* are evidence and are kept (they hold no biometric data and no identifiers),
    but a consent whose session ended is marked ended (`withdrawn_at`)."""
    now = now or datetime.now(UTC)
    dead = select(GuestSession.id).where(
        or_(GuestSession.revoked_at.is_not(None), GuestSession.expires_at <= now)
    )
    matches = db.execute(delete(GuestMatch).where(GuestMatch.guest_session_id.in_(dead))).rowcount
    favorites = db.execute(delete(Favorite).where(Favorite.guest_session_id.in_(dead))).rowcount
    consents = db.execute(
        update(ConsentRecord)
        .where(ConsentRecord.guest_session_id.in_(dead), ConsentRecord.withdrawn_at.is_(None))
        .values(withdrawn_at=now)
    ).rowcount
    old = now - SESSION_ROW_GRACE
    # a session row takes its download ZIPs with it (cascade), so their files must be queued for
    # removal first; the worker's tombstone sweep deletes them
    gone = db.scalars(
        select(GuestSession.id).where(
            or_(GuestSession.expires_at <= old, GuestSession.revoked_at <= old)
        )
    ).all()
    zips = len(exports.expire_for_sessions(db, gone))
    db.flush()  # save those changes BEFORE the bulk delete below removes the rows they touch
    sessions = db.execute(
        delete(GuestSession).where(
            or_(GuestSession.expires_at <= old, GuestSession.revoked_at <= old)
        )
    ).rowcount
    db.commit()
    return {
        "matches": matches,
        "favorites": favorites,
        "consents_ended": consents,
        "sessions": sessions,
        "downloads_removed": zips,
    }
