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
WRITE_ROLES = ("owner", "photographer")
OWNER_ONLY = ("owner",)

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
