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

from app import register
from app.db import get_db
from app.models import Album, Event, Folder, MediaAsset, Membership, User, UserSession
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


def load_event(
    db: Session, user: User, event_id: uuid.UUID, roles: tuple[str, ...] = WRITE_ROLES
) -> Event:
    event = db.scalar(
        select(Event)
        .join(Membership, Membership.org_id == Event.org_id)
        .where(Event.id == event_id, Membership.user_id == user.id, Membership.role.in_(roles))
    )
    if event is None:
        raise _not_found("Event")
    return event


def load_album(db: Session, user: User, album_id: uuid.UUID) -> Album:
    album = db.scalar(
        select(Album)
        .join(Membership, Membership.org_id == Album.org_id)
        .where(
            Album.id == album_id,
            Membership.user_id == user.id,
            Membership.role.in_(WRITE_ROLES),
        )
    )
    if album is None:
        raise _not_found("Album")
    return album


def load_folder(db: Session, user: User, folder_id: uuid.UUID) -> Folder:
    folder = db.scalar(
        select(Folder)
        .join(Album, Album.id == Folder.album_id)
        .join(Membership, Membership.org_id == Album.org_id)
        .where(
            Folder.id == folder_id,
            Membership.user_id == user.id,
            Membership.role.in_(WRITE_ROLES),
        )
    )
    if folder is None:
        raise _not_found("Folder")
    return folder


def load_asset(
    db: Session, user: User, asset_id: uuid.UUID, roles: tuple[str, ...] = WRITE_ROLES
) -> MediaAsset:
    asset = db.scalar(
        select(MediaAsset)
        .join(Membership, Membership.org_id == MediaAsset.org_id)
        .where(
            MediaAsset.id == asset_id,
            Membership.user_id == user.id,
            Membership.role.in_(roles),
        )
    )
    if asset is None:
        raise _not_found("Asset")
    return asset
