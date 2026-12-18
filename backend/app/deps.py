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
from sqlalchemy import or_, select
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
    request.state.session_id, request.state.reauth_at = sess.id, sess.reauth_at
    return user


CurrentUser = Annotated[User, Depends(current_user)]


def platform_admin(user: CurrentUser) -> User:
    """The platform operator. Anyone else gets the same 404 as for a page that does not exist. The flag
    is set only from the server command line; it opens the admin API and NOTHING else (no photos, no
    guests, no CRM, no workspace route: `load_membership` does not look at it)."""
    if not user.is_platform_admin:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not found")
    return user


PlatformAdmin = Annotated[User, Depends(platform_admin)]

WORKSPACE_HEADER = "X-Workspace-Id"


def load_membership(
    db: Session,
    user: User,
    org_id: uuid.UUID,
    roles: tuple[str, ...] | None = None,
    *,
    perm: str | None = None,
) -> Membership:
    """The caller's membership of a workspace, optionally limited to roles or a permission."""
    q = select(Membership).where(Membership.org_id == org_id, Membership.user_id == user.id)
    if roles is not None:
        q = q.where(Membership.role.in_(roles))
    m = db.scalar(q)
    if m is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Workspace not found")
    if perm is not None and not permissions.has_perm(m.role, m.permissions, perm):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Your role does not allow this.")
    return m


def active_workspace(request: Request, user: CurrentUser, db: DbSession) -> uuid.UUID | None:
    """The workspace the portal is currently showing (`X-Workspace-Id`), validated against the
    caller's memberships; None when the header is absent."""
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


def _forbidden() -> HTTPException:
    return HTTPException(
        status.HTTP_403_FORBIDDEN, "You do not have permission to perform this action."
    )


def _assigned(db: Session, user_id: uuid.UUID, event_id: uuid.UUID) -> bool:
    return (
        db.scalar(
            select(EventAssignment.id).where(
                EventAssignment.event_id == event_id,
                EventAssignment.user_id == user_id,
                or_(EventAssignment.expires_at.is_(None), EventAssignment.expires_at > datetime.now(UTC)),
            )
        )
        is not None
    )


def _check_member_event_access(
    db: Session,
    m: Membership,
    user_id: uuid.UUID,
    event_id: uuid.UUID,
    roles: tuple[str, ...],
    required_perm: str | None,
    what: str,
) -> None:
    if roles == OWNER_ONLY and m.role != "owner":
        raise _not_found(what)
    if m.role in permissions.EVENT_SCOPED_ROLES and not _assigned(db, user_id, event_id):
        raise _not_found(what)
    if required_perm is not None and not permissions.has_perm(m.role, m.permissions, required_perm):
        raise _forbidden()


def load_event(
    db: Session,
    user: User,
    event_id: uuid.UUID,
    roles: tuple[str, ...] = WRITE_ROLES,
    need: str | None = None,
    *,
    perm: str | None = None,
) -> Event:
    """The event, if the caller may act on it.

    * Outsiders and unassigned scoped roles get 404.
    * Strictly OWNER_ONLY operations return 404 to non-owners.
    * Inside-event missing permissions return 403 when `perm` or `need` is not granted.
    """
    row = db.execute(
        select(Event, Membership)
        .join(Membership, Membership.org_id == Event.org_id)
        .where(Event.id == event_id, Membership.user_id == user.id)
    ).first()
    if row is None:
        raise _not_found("Event")
    event, membership = row
    _check_member_event_access(
        db, membership, user.id, event.id, roles, perm or need, "Event"
    )
    return event


def event_role(db: Session, user: User, event: Event) -> str | None:
    """The caller's workspace role in the event's workspace (None = not a member)."""
    return db.scalar(
        select(Membership.role).where(
            Membership.org_id == event.org_id, Membership.user_id == user.id
        )
    )


def event_membership(db: Session, user: User, event: Event) -> Membership | None:
    """The caller's Membership row for the event's workspace."""
    return db.scalar(
        select(Membership).where(
            Membership.org_id == event.org_id, Membership.user_id == user.id
        )
    )


def event_has_perm(db: Session, user: User, event: Event, perm: str) -> bool:
    m = event_membership(db, user, event)
    return m is not None and permissions.has_perm(m.role, m.permissions, perm)


def require_event_perm(db: Session, user: User, event: Event, perm: str) -> None:
    m = event_membership(db, user, event)
    if m is None:
        raise _not_found("Event")
    if not permissions.has_perm(m.role, m.permissions, perm):
        raise _forbidden()


def load_scoped(
    db: Session,
    user: User,
    model,
    row_id: uuid.UUID,
    what: str,
    roles: tuple[str, ...],
    need: str | None,
    *,
    perm: str | None = None,
):
    """Album/folder/asset/upload/grant: found through the workspace, authorised like its event."""
    obj = db.get(model, row_id)
    if obj is None:
        raise _not_found(what)
    m = db.scalar(
        select(Membership).where(
            Membership.org_id == obj.org_id, Membership.user_id == user.id
        )
    )
    if m is None:
        raise _not_found(what)
    _check_member_event_access(db, m, user.id, obj.event_id, roles, perm or need, what)
    return obj


def load_album(
    db: Session, user: User, album_id: uuid.UUID, need: str | None = None, *, perm: str | None = None
) -> Album:
    return load_scoped(db, user, Album, album_id, "Album", WRITE_ROLES, need, perm=perm)


def load_folder(
    db: Session, user: User, folder_id: uuid.UUID, need: str | None = None, *, perm: str | None = None
) -> Folder:
    folder = db.get(Folder, folder_id)
    if folder is None:
        raise _not_found("Folder")
    album = db.get(Album, folder.album_id)
    if album is None:
        raise _not_found("Folder")
    load_album(db, user, album.id, need, perm=perm)
    return folder


def load_asset(
    db: Session,
    user: User,
    asset_id: uuid.UUID,
    roles: tuple[str, ...] = WRITE_ROLES,
    need: str | None = None,
    *,
    perm: str | None = None,
) -> MediaAsset:
    return load_scoped(db, user, MediaAsset, asset_id, "Asset", roles, need, perm=perm)
