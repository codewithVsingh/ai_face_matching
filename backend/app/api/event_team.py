"""Who works on one event (Phase 9). Owners, admins and photographers reach every event of their
workspace (the established policy); collaborators and organisers reach only events they are assigned to.
Assigning and removing is a team-management action (owner/admin)."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import or_, select

from app import permissions, team
from app.api.events import _check_assignee
from app.deps import CurrentUser, DbSession, event_has_perm, load_event
from app.models import EventAssignment, Membership, User

router = APIRouter(prefix="/api/events/{event_id}/team", tags=["event-team"])


class TeamMember(BaseModel):
    user_id: uuid.UUID
    display_name: str
    email: str | None  # only shown to people who manage the team
    role: str
    role_label: str
    access: str  # "workspace" = sees every event by role; "assigned" = only through this assignment
    assigned: bool
    until: datetime | None = None  # a time-limited assignment ends then
    is_you: bool


class EventTeam(BaseModel):
    members: list[TeamMember]
    candidates: list[TeamMember]  # workspace members who could be assigned (managers only)
    can_manage: bool


class AssignIn(BaseModel):
    user_id: uuid.UUID
    expires_at: datetime | None = None


def _until(value: datetime | None) -> datetime | None:
    """An end date must be in the future and within two years."""
    if value is None:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=UTC)
    now = datetime.now(UTC)
    if value <= now or value > now + timedelta(days=731):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Choose an end date between now and two years from now.")
    return value


def _member(m: Membership, u: User, assigned: bool, you: uuid.UUID, show_email: bool, until: datetime | None = None) -> TeamMember:
    return TeamMember(
        user_id=u.id,
        display_name=u.display_name,
        email=u.email if show_email else None,
        role=m.role,
        role_label=permissions.ROLE_LABELS[m.role],
        access="assigned" if m.role in permissions.EVENT_SCOPED_ROLES else "workspace",
        assigned=assigned,
        until=until,
        is_you=u.id == you,
    )


@router.get("", response_model=EventTeam)
def get_team(event_id: uuid.UUID, user: CurrentUser, db: DbSession) -> EventTeam:
    event = load_event(db, user, event_id, need="event.view")
    can_manage = event_has_perm(db, user, event, "events.team")
    rows = db.execute(
        select(Membership, User)
        .join(User, User.id == Membership.user_id)
        .where(Membership.org_id == event.org_id)
        .order_by(Membership.created_at, User.display_name)
    ).all()
    live = db.execute(
        select(EventAssignment.user_id, EventAssignment.expires_at).where(
            EventAssignment.event_id == event.id,
            or_(EventAssignment.expires_at.is_(None), EventAssignment.expires_at > datetime.now(UTC)),
        )
    ).all()
    assigned = {u for u, _e in live}
    ends = dict(live)
    members, candidates = [], []
    for m, u in rows:
        has_access = m.role not in permissions.EVENT_SCOPED_ROLES or u.id in assigned
        item = _member(m, u, u.id in assigned, user.id, can_manage, ends.get(u.id))
        if has_access:
            members.append(item)
        elif can_manage:
            candidates.append(item)
    if can_manage:  # photographers already see everything but may still be marked as assigned
        candidates += [
            c
            for c in members
            if c.role == "photographer" and not c.assigned and c not in candidates
        ]
    return EventTeam(members=members, candidates=candidates, can_manage=can_manage)


@router.post("", status_code=status.HTTP_201_CREATED)
def assign(event_id: uuid.UUID, body: AssignIn, user: CurrentUser, db: DbSession) -> dict:
    event = load_event(db, user, event_id, need="events.team")
    _check_assignee(db, event.org_id, body.user_id)
    created = team.event_assign(db, event, body.user_id, user.id, _until(body.expires_at))
    db.commit()
    return {"assigned": True, "created": created}


@router.delete("/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
def unassign(event_id: uuid.UUID, user_id: uuid.UUID, user: CurrentUser, db: DbSession) -> None:
    event = load_event(db, user, event_id, need="events.team")
    if not team.event_unassign(db, event, user_id, user.id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "That person is not assigned to this event.")
    db.commit()


bulk_router = APIRouter(prefix="/api/event-assignments", tags=["event-team"])


class BulkAssignIn(BaseModel):
    user_ids: list[uuid.UUID] = Field(min_length=1, max_length=50)
    event_ids: list[uuid.UUID] = Field(min_length=1, max_length=50)
    expires_at: datetime | None = None


@bulk_router.post("", status_code=status.HTTP_201_CREATED)
def assign_many(body: BulkAssignIn, user: CurrentUser, db: DbSession) -> dict:
    """Assign several people to several events at once, optionally until a date (22.7). All or nothing:
    one event or person the caller may not manage cancels the whole request."""
    until = _until(body.expires_at)
    created = changed = 0
    for event_id in dict.fromkeys(body.event_ids):
        event = load_event(db, user, event_id, need="events.team")
        for user_id in dict.fromkeys(body.user_ids):
            _check_assignee(db, event.org_id, user_id)
            if team.event_assign(db, event, user_id, user.id, until):
                created += 1
            else:
                changed += 1
    db.commit()
    return {"created": created, "already_assigned": changed}
