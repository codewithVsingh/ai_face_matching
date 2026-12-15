"""Direct-to-storage upload API (Phase 6.2). See app/uploads.py for the rules.

Every route authorizes through the caller's membership of the workspace that owns the event or the
session (outsiders get 404, never 403). Nothing here accepts a bucket, an object key, an upload id,
a provider or a filesystem path from the client: all of that is decided and stored by the server.
Responses carry signed URLs, so they are never cached.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Response, status
from pydantic import BaseModel, Field
from sqlalchemy import func, select

from app import imagepolicy, uploads
from app.api.assets import AssetOut, _out
from app.deps import WRITE_ROLES, CurrentUser, DbSession, load_event
from app.models import UPLOAD_ACTIVE_STATES, MediaAsset, Membership, UploadSession
from app.ratelimit import RateLimited, enforce
from app.resources import ScratchSpaceLow, ensure_scratch_space
from app.storage import get_storage
from app.storage.base import StorageAdapter
from app.storage.registry import StorageRegistry

router = APIRouter(prefix="/api", tags=["uploads"])
NO_STORE = {"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"}


def registry_dep(storage: Annotated[StorageAdapter, Depends(get_storage)]) -> StorageRegistry:
    """The real app has a registry; a bare adapter (unit tests) is wrapped as a one-provider one."""
    if isinstance(storage, StorageRegistry):
        return storage
    return StorageRegistry({storage.name: storage}, default=storage.name)


Registry = Annotated[StorageRegistry, Depends(registry_dep)]


class UploadCreate(BaseModel):
    filename: str = Field(min_length=1, max_length=1024)
    size: int = Field(gt=0, le=2**40)
    content_type: str = Field(max_length=100)
    sha256: str | None = Field(
        default=None, max_length=64
    )  # a hint to detect corruption in transit
    album_id: uuid.UUID | None = None
    folder_id: uuid.UUID | None = None
    relative_path: str | None = Field(default=None, max_length=1024)


class PartUrl(BaseModel):
    number: int
    size: int
    method: str
    url: str
    headers: dict[str, str]


class PartState(BaseModel):
    number: int
    size: int


class UploadOut(BaseModel):
    id: uuid.UUID
    event_id: uuid.UUID
    state: str
    mode: str
    filename: str
    size: int
    content_type: str
    part_size: int | None
    part_count: int | None
    expires_at: datetime
    asset_id: uuid.UUID | None
    duplicate: bool = False
    failure_code: str | None = None
    message: str | None = None
    uploads: list[PartUrl] = []
    uploaded_parts: list[PartState] | None = None
    max_part_urls: int
    asset: AssetOut | None = None


class UrlRequest(BaseModel):
    parts: list[int] = Field(default_factory=list, max_length=50)


def _http(exc: uploads.UploadError) -> HTTPException:
    return HTTPException(exc.status, detail=exc.detail(), headers=NO_STORE)


def _view(
    db,
    s: UploadSession,
    *,
    urls: list[dict] | None = None,
    parts=None,
    asset: MediaAsset | None = None,
) -> UploadOut:
    from app.config import get_settings

    return UploadOut(
        id=s.id,
        event_id=s.event_id,
        state=s.state,
        mode=s.mode,
        filename=s.display_filename,
        size=s.declared_size,
        content_type=s.declared_content_type,
        part_size=s.part_size,
        part_count=s.part_count,
        expires_at=s.expires_at,
        asset_id=s.asset_id,
        duplicate=s.duplicate_of is not None,
        failure_code=s.failure_code,
        message=imagepolicy.MESSAGES.get(s.failure_code or "", None) if s.failure_code else None,
        uploads=[PartUrl(**u) for u in (urls or [])],
        uploaded_parts=None
        if parts is None
        else [PartState(number=p.part_number, size=p.size) for p in parts],
        max_part_urls=get_settings().upload_max_part_urls_per_call,
        asset=_out(asset, duplicate=s.duplicate_of is not None) if asset is not None else None,
    )


def load_session(db, user, session_id: uuid.UUID) -> UploadSession:
    s = db.scalar(
        select(UploadSession)
        .join(Membership, Membership.org_id == UploadSession.org_id)
        .where(
            UploadSession.id == session_id,
            Membership.user_id == user.id,
            Membership.role.in_(WRITE_ROLES),
        )
    )
    if s is None:
        raise HTTPException(404, "Upload not found", headers=NO_STORE)
    return s


@router.post(
    "/events/{event_id}/uploads", response_model=UploadOut, status_code=status.HTTP_201_CREATED
)
def create_upload(
    event_id: uuid.UUID,
    body: UploadCreate,
    response: Response,
    user: CurrentUser,
    db: DbSession,
    registry: Registry,
    idempotency_key: Annotated[str, Header(alias="Idempotency-Key")],
) -> UploadOut:
    """Reserve space and get restricted URL(s) to upload ONE file to private staging."""
    response.headers.update(NO_STORE)
    enforce(db, "upload.initiate", str(user.id))
    event = load_event(db, user, event_id)
    try:
        session, created = uploads.initiate(
            db,
            registry,
            user,
            event,
            uploads.NewUpload(
                filename=body.filename,
                size=body.size,
                content_type=body.content_type,
                sha256=body.sha256,
                album_id=body.album_id,
                folder_id=body.folder_id,
                relative_path=body.relative_path,
            ),
            idempotency_key,
        )
        urls = None
        if session.state in ("created", "uploading"):
            wanted = list(range(1, (session.part_count or 0) + 1))[
                : uploads.get_settings().upload_max_part_urls_per_call
            ]
            urls = uploads.sign_urls(db, registry, session, wanted or None)
        parts = uploads.authoritative_parts(registry, session) if not created else None
        asset = db.get(MediaAsset, session.asset_id) if session.asset_id else None
    except uploads.UploadError as exc:
        raise _http(exc) from None
    if not created:
        response.status_code = status.HTTP_200_OK
    return _view(db, session, urls=urls, parts=parts, asset=asset)


@router.get("/events/{event_id}/uploads", response_model=list[UploadOut])
def list_uploads(
    event_id: uuid.UUID,
    response: Response,
    user: CurrentUser,
    db: DbSession,
    active: Annotated[bool, Query()] = True,
    limit: Annotated[int, Query(ge=1, le=200)] = 100,
) -> list[UploadOut]:
    """Uploads still in flight for this event (how the portal restores its queue after a reload)."""
    response.headers.update(NO_STORE)
    event = load_event(db, user, event_id)
    q = select(UploadSession).where(
        UploadSession.event_id == event.id, UploadSession.created_by == user.id
    )
    if active:
        q = q.where(UploadSession.state.in_(UPLOAD_ACTIVE_STATES))
    rows = db.scalars(q.order_by(UploadSession.created_at.desc()).limit(limit)).all()
    return [_view(db, r) for r in rows]


@router.get("/uploads/{session_id}", response_model=UploadOut)
def get_upload(
    session_id: uuid.UUID, response: Response, user: CurrentUser, db: DbSession, registry: Registry
) -> UploadOut:
    """Authoritative status: for a multipart upload the parts listed come from the provider."""
    response.headers.update(NO_STORE)
    session = load_session(db, user, session_id)
    try:
        session = uploads._lazy_expire(db, registry, session)
        parts = uploads.authoritative_parts(registry, session)
    except uploads.UploadError as exc:
        raise _http(exc) from None
    asset = db.get(MediaAsset, session.asset_id) if session.asset_id else None
    return _view(db, session, parts=parts if session.mode == "multipart" else None, asset=asset)


@router.post("/uploads/{session_id}/urls", response_model=UploadOut)
def renew_urls(
    session_id: uuid.UUID,
    body: UrlRequest,
    response: Response,
    user: CurrentUser,
    db: DbSession,
    registry: Registry,
) -> UploadOut:
    """Fresh signed URL(s) for an ACTIVE session (an expired URL is renewed here; an expired,
    canceled or finished session is not)."""
    response.headers.update(NO_STORE)
    enforce(db, "upload.urls", str(user.id))
    session = load_session(db, user, session_id)
    try:
        urls = uploads.sign_urls(db, registry, session, body.parts)
    except uploads.UploadError as exc:
        raise _http(exc) from None
    return _view(db, session, urls=urls)


@router.post("/uploads/{session_id}/complete", response_model=UploadOut)
def complete_upload(
    session_id: uuid.UUID, response: Response, user: CurrentUser, db: DbSession, registry: Registry
) -> UploadOut:
    """Verify and commit. Idempotent. The request carries no parts or sizes: the server asks the
    storage provider what it really holds."""
    response.headers.update(NO_STORE)
    enforce(db, "upload.complete", str(user.id))
    session = load_session(db, user, session_id)
    busy = db.scalar(
        select(func.count())
        .select_from(UploadSession)
        .where(
            UploadSession.org_id == session.org_id,
            UploadSession.state == "finalizing",
            UploadSession.id != session.id,
        )
    )
    if session.state != "verified" and (busy or 0) >= uploads.get_settings().max_finalizing_per_org:
        # Verification reads the whole staged file: cap how many run at once per workspace.
        raise RateLimited(3, "Several uploads are being verified. Try again in a few seconds.")
    try:
        ensure_scratch_space(session.declared_size)
    except ScratchSpaceLow:
        raise RateLimited(30, "The server is short of disk space. Try again later.") from None
    try:
        done = uploads.finalize(db, registry, user, session)
    except uploads.UploadError as exc:
        raise _http(exc) from None
    return _view(db, done.session, asset=done.asset)


@router.post("/uploads/{session_id}/cancel", response_model=UploadOut)
def cancel_upload(
    session_id: uuid.UUID, response: Response, user: CurrentUser, db: DbSession, registry: Registry
) -> UploadOut:
    response.headers.update(NO_STORE)
    session = load_session(db, user, session_id)
    try:
        session = uploads.cancel(db, registry, user, session)
    except uploads.UploadError as exc:
        raise _http(exc) from None
    return _view(db, session)
