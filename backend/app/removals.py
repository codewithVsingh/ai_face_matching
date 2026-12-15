"""Guests asking for a photo to be removed (Phase 14, P11-1): who is told, and tidy-up.

A request never hides anything by itself - a stranger could otherwise empty a gallery. It reaches the
photographer, who decides (hide, move to the trash, or dismiss)."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app import notifications
from app.models import Event, Membership, PhotoRemovalRequest

KEEP_RESOLVED = timedelta(days=30)
NOTIFY_ROLES = ("owner", "admin")


def recipients(db: Session, event: Event) -> list[uuid.UUID]:
    """Owners and admins of the workspace, plus whoever created the event (if still a member who
    can work on events)."""
    ids = set(notifications.admins_of(db, event.org_id))
    if event.created_by is not None:
        role = db.scalar(
            select(Membership.role).where(
                Membership.org_id == event.org_id, Membership.user_id == event.created_by
            )
        )
        if role in ("owner", "admin", "photographer"):
            ids.add(event.created_by)
    return list(ids)


def notify_new(db: Session, event: Event) -> None:
    notifications.notify(
        db,
        event.org_id,
        recipients(db, event),
        "guests.photo_removal",
        "A guest asked to remove a photo",
        body=event.name,
        link=f"/app/events/{event.id}/requests",
    )


def purge_resolved(db: Session, *, now: datetime | None = None) -> int:
    now = now or datetime.now(UTC)
    n = db.execute(
        delete(PhotoRemovalRequest).where(
            PhotoRemovalRequest.state != "open",
            PhotoRemovalRequest.resolved_at < now - KEEP_RESOLVED,
        )
    ).rowcount
    db.commit()
    return n
