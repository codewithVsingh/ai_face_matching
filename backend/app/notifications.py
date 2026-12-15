"""In-app notifications (Phase 8 foundation). Rows are per user AND per workspace, so a person who
belongs to two studios sees each studio's notifications only while that studio is active.
E-mail / WhatsApp delivery is a later phase; nothing here pretends to send anything."""

from __future__ import annotations

import uuid
from collections.abc import Iterable

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Membership, Notification, User

ADMIN_ROLES = ("owner", "admin")
CATEGORIES = {
    "team": "Team and members",
    "uploads": "Photos and uploads",
    "system": "Workspace and system",
}


def category_of(kind: str) -> str:
    return kind.split(".", 1)[0] if kind.split(".", 1)[0] in CATEGORIES else "system"


def notify(
    db: Session,
    org_id: uuid.UUID,
    user_ids: Iterable[uuid.UUID],
    kind: str,
    title: str,
    *,
    body: str | None = None,
    link: str | None = None,
    skip: uuid.UUID | None = None,
) -> int:
    """Add a notification for each user (honouring their in-app category preference). The caller
    commits. `link` must be an in-app path."""
    if link is not None and not link.startswith("/app"):
        raise ValueError("notification links are in-app paths")
    n = 0
    users = {u.id: u for u in db.scalars(select(User).where(User.id.in_(list(set(user_ids)))))}
    for uid, user in users.items():
        if uid == skip:
            continue
        prefs = (user.preferences or {}).get("notifications", {})
        if prefs.get(category_of(kind)) is False:
            continue
        db.add(
            Notification(org_id=org_id, user_id=uid, kind=kind, title=title, body=body, link=link)
        )
        n += 1
    return n


def admins_of(db: Session, org_id: uuid.UUID) -> list[uuid.UUID]:
    return list(
        db.scalars(
            select(Membership.user_id).where(
                Membership.org_id == org_id, Membership.role.in_(ADMIN_ROLES)
            )
        )
    )
