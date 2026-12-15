"""Authentication and authorization dependencies.

Authorization rule used everywhere: look the object up THROUGH the caller's membership. If the
caller has no role on the object's organization the answer is 404, never 403, so outsiders cannot
learn that an event/album/asset exists.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Annotated

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import permissions, register
from app.db import get_db
from app.models import (
    Album,
    Event,
    EventAssignment,
    Folder,
    MediaAsset,
    Membership,
    User,
    UserSession,
)
from app.security import token_hash

SESSION_COOKIE = "afm_session"
from app.permissions import ACTIVITY_ROLES, OWNER_ONLY, WRITE_ROLES  # noqa: F401

DbSession = Annotated[Session, Depends(get_db)]


def current_user(request: Request, db: DbSession) -> User:
    token = request.cookies.get(SESSION_COOKIE)
    unauth = HTTPException(status.HTTP_401_UNAUTHORIZED, "Not authenticated")
    if not token:
        raise unauth
    sess = db.scalar(
        select(UserSession).where(
            UserSession.token_hash == token_hash(token),
            UserSession.revoked_at.is_(None),
            UserSession.expires_at > datetime.now(UTC),
        )
    )
    user = db.get(User, sess.user_id) if sess else None
    if user is None or not user.is_active:
        raise unauth
    if register.session_revoked(user.id, sess.id, sess.created_at):
        raise unauth  # ended by a recorded password change, even if an old backup says otherwise
    return user


CurrentUser = Annotated[User, Depends(current_user)]

WORKSPACE_HEADER = "X-Workspace-Id"


def load_membership(
    db: Session, user: User, org_id: uuid.UUID, roles: tuple[str, ...] | None = None
) -> Membership:
    """The caller's membership of a workspace, optionally limited to some roles. Anything else is
    a 404 (a workspace the caller is not in does not exist for them)."""
    q = select(Membership).where(Membership.org_id == org_id, Membership.user_id == user.id)
    if roles is not None:
        q = q.where(Membership.role.in_(roles))
    m = db.scalar(q)
    if m is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Workspace not found")
    return m


def active_workspace(request: Request, user: CurrentUser, db: DbSession) -> uuid.UUID | None:
    """The workspace the portal is currently showing (`X-Workspace-Id`), validated against the
    caller's memberships; None when the header is absent (lists then span every workspace, as
    before Phase 8). A workspace the caller does not belong to is a 404."""
    raw = request.headers.get(WORKSPACE_HEADER)
    if not raw:
        return None
    try:
        org_id = uuid.UUID(raw)
    except ValueError:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Workspace not found") from None
    load_membership(db, user, org_id)
    return org_id


ActiveWorkspace = Annotated[uuid.UUID | None, Depends(active_workspace)]


def _not_found(what: str) -> HTTPException:
    return HTTPException(status.HTTP_404_NOT_FOUND, f"{what} not found")


def _assigned(db: Session, user_id: uuid.UUID, event_id: uuid.UUID) -> bool:
    return (
        db.scalar(
            select(EventAssignment.id).where(
                EventAssignment.event_id == event_id, EventAssignment.user_id == user_id
            )
        )
        is not None
    )


def _scoped_ok(
    db: Session, role: str, user_id: uuid.UUID, event_id: uuid.UUID, need: str | None
) -> bool:
    """May a collaborator/organiser do `need` on this event? Only when they are assigned to it AND their
    role carries that capability. Checked on every request, so removing the assignment ends access."""
    return bool(need) and permissions.event_can(role, need) and _assigned(db, user_id, event_id)


def load_event(
    db: Session,
    user: User,
    event_id: uuid.UUID,
    roles: tuple[str, ...] = WRITE_ROLES,
    need: str | None = None,
) -> Event:
    """The event, if the caller may act on it. `roles` are the workspace roles that may always do it
    (as before Phase 9). `need` additionally lets an *assigned* collaborator/organiser in when their
    role carries that event capability; endpoints that pass no `need` stay closed to them."""
    row = db.execute(
        select(Event, Membership.role)
        .join(Membership, Membership.org_id == Event.org_id)
        .where(Event.id == event_id, Membership.user_id == user.id)
    ).first()
    if row is not None:
        event, role = row
        if role in roles or _scoped_ok(db, role, user.id, event.id, need):
            return event
    raise _not_found("Event")


def event_role(db: Session, user: User, event: Event) -> str | None:
    """The caller's workspace role in the event's workspace (None = not a member)."""
    return db.scalar(
        select(Membership.role).where(
            Membership.org_id == event.org_id, Membership.user_id == user.id
        )
    )


def load_scoped(
    db: Session,
    user: User,
    model,
    row_id: uuid.UUID,
    what: str,
    roles: tuple[str, ...],
    need: str | None,
):
    """Album/folder/asset/upload/grant: found through the workspace, authorised like its event."""
    obj = db.get(model, row_id)
    if obj is None:
        raise _not_found(what)
    role = db.scalar(
        select(Membership.role).where(
            Membership.org_id == obj.org_id, Membership.user_id == user.id
        )
    )
    if role is not None and (role in roles or _scoped_ok(db, role, user.id, obj.event_id, need)):
        return obj
    raise _not_found(what)


def load_album(db: Session, user: User, album_id: uuid.UUID, need: str | None = None) -> Album:
    return load_scoped(db, user, Album, album_id, "Album", WRITE_ROLES, need)


def load_folder(db: Session, user: User, folder_id: uuid.UUID, need: str | None = None) -> Folder:
    folder = db.get(Folder, folder_id)
    if folder is None:
        raise _not_found("Folder")
    album = db.get(Album, folder.album_id)
    if album is None:
        raise _not_found("Folder")
    load_album(db, user, album.id, need)  # same rule as the album it lives in
    return folder


def load_asset(
    db: Session,
    user: User,
    asset_id: uuid.UUID,
    roles: tuple[str, ...] = WRITE_ROLES,
    need: str | None = None,
) -> MediaAsset:
    return load_scoped(db, user, MediaAsset, asset_id, "Asset", roles, need)
