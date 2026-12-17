"""The owner's activity log and deletion records.

Owner-only: it shows who did what (including guest-side events that touch their photos). It never
contains selfies, face vectors, tokens, links or passwords - the audit writer refuses those keys.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Query, status
from pydantic import BaseModel
from sqlalchemy import or_, select

from app import permissions
from app.deps import ActiveWorkspace, CurrentUser, DbSession
from app.models import AccessGrant, AuditEvent, DeletionTombstone, Event, Membership, User

router = APIRouter(prefix="/api", tags=["activity"])

# what each filter chip in the website covers
CATEGORIES: dict[str, tuple[str, ...]] = {
    "photos": ("asset.",),
    "events": ("event.", "album.", "folder.", "collection.", "design."),
    "sharing": ("grant.", "proofing.", "invitation.", "report_link.", "sponsor.", "overlay.", "leads.", "analytics."),
    "guests": ("guest.",),
    "downloads": ("export.", "guest.export."),
    "people": ("people.",),
    "team": ("team.", "workspace.", "user.", "device.", "event.assign", "event.unassign"),
    "studio": ("crm.", "portfolio.", "billing.", "admin."),
}


class ActivityOut(BaseModel):
    id: int
    created_at: datetime
    action: str
    actor: str | None  # display name; None for guests and the system
    event_id: uuid.UUID | None
    event_name: str | None
    object_type: str | None
    decision: str
    details: dict


class ActivityPage(BaseModel):
    items: list[ActivityOut]
    next_before: int | None  # pass as `before` to get the next (older) page


class DeletionOut(BaseModel):
    id: uuid.UUID
    kind: str
    event_id: uuid.UUID
    event_name: str | None
    deleted_by: str | None
    asset_count: int
    created_at: datetime
    completed_at: datetime | None
    files_remaining: int
    attempts: int


def _owned_orgs(db, user, active: uuid.UUID | None = None) -> list[uuid.UUID]:
    """Workspaces whose history the caller may read, narrowed to the one the portal is showing."""
    q = select(Membership.org_id, Membership.role, Membership.permissions).where(
        Membership.user_id == user.id
    )
    if active:
        q = q.where(Membership.org_id == active)
    return [
        oid
        for oid, role, perms in db.execute(q).all()
        if permissions.has_perm(role, perms, "activity.view")
    ]


def _check_event(db, orgs: list[uuid.UUID], event_id: uuid.UUID | None) -> None:
    """The event must be the caller's. A deleted event has no row any more, but its history still
    belongs to the owner, so a record in the log is enough."""
    if event_id is None:
        return
    known = db.scalar(select(Event.id).where(Event.id == event_id, Event.org_id.in_(orgs)))
    if known is None:
        in_log = db.scalar(
            select(AuditEvent.id)
            .where(AuditEvent.event_id == event_id, AuditEvent.org_id.in_(orgs))
            .limit(1)
        )
        if in_log is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Event not found")


def _link_details(db, orgs: list[uuid.UUID], events: list[AuditEvent]) -> dict[int, dict]:
    """Audit rows hold ids only. The link's label (and, on the row that ended it, the typed reason)
    are read from the link when the history is shown, so they go when the link goes."""
    ids = {a.object_id for a in events if a.object_type == "grant" and a.object_id}
    if not ids:
        return {}
    grants = {
        str(g.id): g  # audit_event.object_id is text
        for g in db.scalars(
            select(AccessGrant).where(AccessGrant.id.in_(ids), AccessGrant.org_id.in_(orgs))
        )
    }
    out: dict[int, dict] = {}
    for a in events:
        g = grants.get(a.object_id) if a.object_type == "grant" else None
        if g is None:
            continue
        extra = {"label": g.label} if g.label else {}
        if g.revoke_reason and a.action in ("grant.revoke", "grant.replace"):
            extra["reason"] = g.revoke_reason
        out[a.id] = extra
    return out


@router.get("/activity", response_model=ActivityPage)
def activity(
    user: CurrentUser,
    db: DbSession,
    active: ActiveWorkspace,
    event_id: uuid.UUID | None = None,
    category: Literal["photos", "events", "sharing", "guests", "downloads", "people", "team", "studio"]
    | None = None,
    before: int | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
) -> ActivityPage:
    orgs = _owned_orgs(db, user, active)
    if not orgs:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not found")
    _check_event(db, orgs, event_id)
    q = (
        select(AuditEvent, User.display_name, Event.name)
        .outerjoin(User, User.id == AuditEvent.actor_user_id)
        .outerjoin(Event, Event.id == AuditEvent.event_id)
        .where(
            AuditEvent.org_id.in_(orgs),
            AuditEvent.action != "ai.event_description",
        )
        .order_by(AuditEvent.id.desc())
        .limit(limit + 1)
    )
    if event_id is not None:
        q = q.where(AuditEvent.event_id == event_id)
    if category is not None:
        q = q.where(or_(*(AuditEvent.action.like(f"{p}%") for p in CATEGORIES[category])))
    if before is not None:
        q = q.where(AuditEvent.id < before)
    rows = db.execute(q).all()
    page = rows[:limit]
    links = _link_details(db, orgs, [a for a, _actor, _name in page])
    return ActivityPage(
        items=[
            ActivityOut(
                id=a.id,
                created_at=a.created_at,
                action=a.action,
                actor="Platform support" if a.action.startswith("admin.") else actor,
                event_id=a.event_id,
                event_name=event_name,
                object_type=a.object_type,
                decision=a.decision,
                details={**(a.meta or {}), **links.get(a.id, {})},
            )
            for a, actor, event_name in page
        ],
        next_before=page[-1][0].id if len(rows) > limit else None,
    )


@router.get("/deletions", response_model=list[DeletionOut])
def deletions(
    user: CurrentUser, db: DbSession, active: ActiveWorkspace, event_id: uuid.UUID | None = None
) -> list[DeletionOut]:
    """Deletion records: what was deleted, by whom, when - and whether its stored files are gone."""
    orgs = _owned_orgs(db, user, active)
    if not orgs:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not found")
    q = (
        select(DeletionTombstone, User.display_name, Event.name)
        .outerjoin(User, User.id == DeletionTombstone.deleted_by)
        .outerjoin(Event, Event.id == DeletionTombstone.event_id)
        .where(DeletionTombstone.org_id.in_(orgs), DeletionTombstone.kind.in_(("asset", "event")))
        .order_by(DeletionTombstone.created_at.desc())
        .limit(200)
    )
    if event_id is not None:
        q = q.where(DeletionTombstone.event_id == event_id)
    return [
        DeletionOut(
            id=t.id,
            kind=t.kind,
            event_id=t.event_id,
            event_name=event_name,
            deleted_by=by,
            asset_count=t.asset_count,
            created_at=t.created_at,
            completed_at=t.completed_at,
            files_remaining=len(t.storage_keys),
            attempts=t.attempts,
        )
        for t, by, event_name in db.execute(q).all()
    ]
