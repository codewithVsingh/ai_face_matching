"""Photographer-side "preview as a guest" (Phase 11).

A signed-in staff member with the right to manage sharing starts a short-lived, event-bound guest
session from the control center. It is built like a real guest session, so every guest endpoint
applies its normal rules to it, but:

* it needs no link secret: no existing secret is read, shown or reused, and the new grant's secret is
  never returned (nothing can open it from outside);
* the grant is marked `preview`: it is not listed as a link, never makes the event "published", and
  its sessions are not counted as guest activity;
* it imitates an existing link's policy (album scope, downloads, quality, password-protected) when
  asked to, or a stated custom policy; it never exceeds what the policy allows;
* face search is not run in a preview (no consent, no match records); everything else behaves as for a
  guest. It ends after two hours, when the staff member leaves, or when the event is archived.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from pydantic import BaseModel
from sqlalchemy import select, update

from app import tombstones
from app.api.guest import GUEST_COOKIE, _end_session_data, _set_cookie
from app.audit import audit
from app.deps import CurrentUser, DbSession, load_event
from app.models import AccessGrant, Album, Collection, GuestSession, ProofClient
from app.security import new_token, token_hash
from app.storage import get_storage
from app.storage.base import StorageAdapter

router = APIRouter(prefix="/api/events/{event_id}", tags=["guest-preview"])
Storage = Annotated[StorageAdapter, Depends(get_storage)]
PREVIEW_HOURS = 2


class PreviewIn(BaseModel):
    grant_id: uuid.UUID | None = None  # imitate this existing link's policy
    album_id: uuid.UUID | None = None  # or a custom policy: one album (None = whole event)
    collection_id: uuid.UUID | None = None  # ... or one collection (not together with an album)
    can_download: bool = False
    download_quality: Literal["web", "original"] = "web"
    # 22.7: look at one proofing client's page exactly as they see it (read-only: nothing can be marked)
    proof_client_id: uuid.UUID | None = None
    # "draft" shows the unpublished gallery design instead of the one guests see now
    design: Literal["published", "draft"] = "published"


class PreviewOut(BaseModel):
    path: str
    expires_at: datetime
    album_id: uuid.UUID | None
    collection_id: uuid.UUID | None = None
    can_download: bool
    download_quality: str
    protected: bool  # imitating a password-protected link (the preview skips the prompt)
    design: str = "published"


@router.post("/guest-preview", response_model=PreviewOut, status_code=status.HTTP_201_CREATED)
def start_preview(
    event_id: uuid.UUID,
    body: PreviewIn,
    request: Request,
    response: Response,
    user: CurrentUser,
    db: DbSession,
    storage: Storage,
) -> PreviewOut:
    event = load_event(db, user, event_id, need="sharing.manage")
    if event.state != "active":
        raise HTTPException(status.HTTP_409_CONFLICT, "Event is archived")
    now = datetime.now(UTC)

    if body.album_id is not None and body.collection_id is not None:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, "Choose an album or a collection, not both"
        )
    as_client: ProofClient | None = None
    if body.proof_client_id is not None:
        as_client = db.scalar(
            select(ProofClient).where(ProofClient.id == body.proof_client_id, ProofClient.event_id == event.id)
        )
        if as_client is None or as_client.grant_id is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Client not found")
        body = body.model_copy(update={"grant_id": as_client.grant_id})  # the client's own link policy
    album_id, collection_id, can_download, quality, kind = (
        body.album_id,
        body.collection_id,
        body.can_download,
        body.download_quality,
        "invite",
    )
    if body.grant_id is not None:
        src = db.scalar(
            select(AccessGrant).where(
                AccessGrant.id == body.grant_id,
                AccessGrant.event_id == event.id,
                AccessGrant.preview.is_(False),
            )
        )
        if src is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Link not found")
        if src.revoked_at is not None or (src.expires_at is not None and src.expires_at <= now):
            raise HTTPException(
                status.HTTP_409_CONFLICT, "That link has expired or been switched off."
            )
        album_id, collection_id, can_download, quality, kind = (
            src.album_id,
            src.collection_id,
            src.can_download,
            src.download_quality,
            src.kind,
        )
    if album_id is not None and not db.scalar(
        select(Album.id).where(Album.id == album_id, Album.event_id == event.id)
    ):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Album not found")
    if collection_id is not None and not db.scalar(
        select(Collection.id).where(Collection.id == collection_id, Collection.event_id == event.id)
    ):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Collection not found")

    # one preview per person and event: a previous one (and any guest session this browser held) ends
    ended: list[uuid.UUID] = []
    stale = db.scalars(
        select(AccessGrant.id).where(
            AccessGrant.event_id == event.id,
            AccessGrant.preview.is_(True),
            AccessGrant.created_by == user.id,
            AccessGrant.revoked_at.is_(None),
        )
    ).all()
    if stale:
        db.execute(update(AccessGrant).where(AccessGrant.id.in_(stale)).values(revoked_at=now))
        ids = db.scalars(
            select(GuestSession.id).where(
                GuestSession.grant_id.in_(stale), GuestSession.revoked_at.is_(None)
            )
        ).all()
        if ids:
            db.execute(update(GuestSession).where(GuestSession.id.in_(ids)).values(revoked_at=now))
            ended += _end_session_data(db, ids)
    old = request.cookies.get(GUEST_COOKIE)
    if old:
        old_ids = db.scalars(
            select(GuestSession.id).where(
                GuestSession.token_hash == token_hash(old), GuestSession.revoked_at.is_(None)
            )
        ).all()
        if old_ids:
            db.execute(
                update(GuestSession).where(GuestSession.id.in_(old_ids)).values(revoked_at=now)
            )
            ended += _end_session_data(db, old_ids)

    expires = now + timedelta(hours=PREVIEW_HOURS)
    grant = AccessGrant(
        org_id=event.org_id,
        event_id=event.id,
        album_id=album_id,
        collection_id=collection_id,
        preview_draft=body.design == "draft",
        kind="invite",
        label="Preview",
        token_hash=token_hash(new_token()),  # random and discarded: nothing can open this grant
        can_download=can_download,
        download_quality=quality,
        expires_at=expires,
        created_by=user.id,
        preview=True,
        preview_of_kind=kind,
        preview_client_id=as_client.id if as_client else None,
    )
    db.add(grant)
    db.flush()
    token = new_token()
    session = GuestSession(
        org_id=event.org_id,
        event_id=event.id,
        grant_id=grant.id,
        token_hash=token_hash(token),
        expires_at=expires,
    )
    db.add(session)
    db.flush()
    audit(
        db,
        "guest.preview",
        org_id=event.org_id,
        event_id=event.id,
        actor=user.id,
        object_type="guest_session",
        object_id=session.id,
        scoped_to_album=album_id is not None,
        scoped_to_collection=collection_id is not None,
        can_download=can_download,
        design=body.design,
        as_proof_client=as_client is not None,
    )
    db.commit()
    tombstones.run_and_commit(db, storage, ended)
    _set_cookie(response, token, int((expires - now).total_seconds()))
    return PreviewOut(
        path="/guest",
        expires_at=expires,
        album_id=album_id,
        collection_id=collection_id,
        can_download=can_download,
        download_quality=quality,
        protected=kind == "password",
        design=body.design,
    )
