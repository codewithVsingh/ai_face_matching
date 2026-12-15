"""In-app notifications (Phase 8): list, unread count, mark read. Scoped to the caller and, when the
portal sends `X-Workspace-Id`, to that workspace."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, status
from pydantic import BaseModel
from sqlalchemy import func, select, update

from app.deps import ActiveWorkspace, CurrentUser, DbSession
from app.models import Membership, Notification, Organization

router = APIRouter(prefix="/api/notifications", tags=["notifications"])


class NotificationOut(BaseModel):
    id: uuid.UUID
    org_id: uuid.UUID
    org_name: str
    kind: str
    title: str
    body: str | None
    link: str | None
    created_at: datetime
    read: bool


class NotificationPage(BaseModel):
    items: list[NotificationOut]
    unread: int


def _base(user, org_id):
    q = (
        select(Notification)
        .join(
            Membership,  # a notification is visible only while the person is still in that workspace
            (Membership.org_id == Notification.org_id)
            & (Membership.user_id == Notification.user_id),
        )
        .where(Notification.user_id == user.id)
    )
    return q.where(Notification.org_id == org_id) if org_id else q


@router.get("", response_model=NotificationPage)
def list_notifications(
    user: CurrentUser,
    db: DbSession,
    org_id: ActiveWorkspace,
    unread_only: bool = False,
    limit: Annotated[int, Query(ge=1, le=100)] = 30,
) -> NotificationPage:
    q = _base(user, org_id)
    unread = db.scalar(
        select(func.count()).select_from(q.where(Notification.read_at.is_(None)).subquery())
    )
    if unread_only:
        q = q.where(Notification.read_at.is_(None))
    rows = db.scalars(q.order_by(Notification.created_at.desc()).limit(limit)).all()
    names = {
        o.id: o.name
        for o in db.scalars(
            select(Organization).where(Organization.id.in_({n.org_id for n in rows}))
        )
    }
    return NotificationPage(
        items=[
            NotificationOut(
                id=n.id,
                org_id=n.org_id,
                org_name=names.get(n.org_id, ""),
                kind=n.kind,
                title=n.title,
                body=n.body,
                link=n.link,
                created_at=n.created_at,
                read=n.read_at is not None,
            )
            for n in rows
        ],
        unread=int(unread or 0),
    )


@router.post("/{notification_id}/read", status_code=status.HTTP_204_NO_CONTENT)
def mark_read(notification_id: uuid.UUID, user: CurrentUser, db: DbSession) -> None:
    n = db.scalar(
        select(Notification).where(
            Notification.id == notification_id, Notification.user_id == user.id
        )
    )
    if n is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Notification not found")
    if n.read_at is None:
        n.read_at = datetime.now(UTC)
    db.commit()


@router.post("/read-all", status_code=status.HTTP_204_NO_CONTENT)
def mark_all_read(user: CurrentUser, db: DbSession, org_id: ActiveWorkspace) -> None:
    q = update(Notification).where(Notification.user_id == user.id, Notification.read_at.is_(None))
    if org_id:
        q = q.where(Notification.org_id == org_id)
    db.execute(q.values(read_at=datetime.now(UTC)))
    db.commit()
