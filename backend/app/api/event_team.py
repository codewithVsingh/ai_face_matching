"""Who works on one event (Phase 9). Owners, admins and photographers reach every event of their
workspace (the established policy); collaborators and organisers reach only events they are assigned to.
Assigning and removing is a team-management action (owner/admin)."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel
from sqlalchemy import select

from app import permissions, team
from app.api.events import _check_assignee
from app.deps import CurrentUser, DbSession, event_role, load_event
from app.models import EventAssignment, Membership, User

router = APIRouter(prefix="/api/events/{event_id}/team", tags=["event-team"])

_MANAGE = permissions.CAPABILITIES["team.manage"]


class TeamMember(BaseModel):
    user_id: uuid.UUID
    display_name: str
    email: str | None  # only shown to people who manage the team
    role: str
    role_label: str
    access: str  # "workspace" = sees every event by role; "assigned" = only through this assignment
    assigned: bool
    is_you: bool


class EventTeam(BaseModel):
    members: list[TeamMember]
    candidates: list[TeamMember]  # workspace members who could be assigned (managers only)
    can_manage: bool


class AssignIn(BaseModel):
    user_id: uuid.UUID


def _member(m: Membership, u: User, assigned: bool, you: uuid.UUID, show_email: bool) -> TeamMember:
    return TeamMember(
        user_id=u.id,
        display_name=u.display_name,
        email=u.email if show_email else None,
        role=m.role,
        role_label=permissions.ROLE_LABELS[m.role],
        access="assigned" if m.role in permissions.EVENT_SCOPED_ROLES else "workspace",
        assigned=assigned,
        is_you=u.id == you,
    )


@router.get("", response_model=EventTeam)
def get_team(event_id: uuid.UUID, user: CurrentUser, db: DbSession) -> EventTeam:
    event = load_event(db, user, event_id, need="event.view")
    can_manage = event_role(db, user, event) in _MANAGE
    rows = db.execute(
        select(Membership, User)
        .join(User, User.id == Membership.user_id)
        .where(Membership.org_id == event.org_id)
        .order_by(Membership.created_at, User.display_name)
    ).all()
    assigned = set(
        db.scalars(select(EventAssignment.user_id).where(EventAssignment.event_id == event.id))
    )
    members, candidates = [], []
    for m, u in rows:
        has_access = m.role not in permissions.EVENT_SCOPED_ROLES or u.id in assigned
        item = _member(m, u, u.id in assigned, user.id, can_manage)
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
    event = load_event(db, user, event_id, _MANAGE)
    _check_assignee(db, event.org_id, body.user_id)
    created = team.event_assign(db, event, body.user_id, user.id)
    db.commit()
    return {"assigned": True, "created": created}


@router.delete("/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
def unassign(event_id: uuid.UUID, user_id: uuid.UUID, user: CurrentUser, db: DbSession) -> None:
    event = load_event(db, user, event_id, _MANAGE)
    if not team.event_unassign(db, event, user_id, user.id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "That person is not assigned to this event.")
    db.commit()
