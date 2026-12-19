"""Phase 27.1: a guest adds photos through a link whose owner switched "allow guests to add photos" on.

Rules: a photo a guest adds is ALWAYS held (pending and hidden) until a team member approves it, it is
not face-scanned while it waits, it counts against the studio's storage and Frames like any photo, and
it keeps no trace of the guest: only the LINK it came through. Previews, one-photo links and
proofing links never take uploads."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, File, HTTPException, Request, UploadFile, status
from pydantic import BaseModel
from sqlalchemy import func, select

from app.api.assets import ingest_original
from app.api.guest import Storage
from app.config import get_settings
from app.deps import DbSession
from app.guest_deps import Guest, upload_allowed
from app.models import MediaAsset
from app.ratelimit import client_ip, enforce
from app.resources import ScratchSpaceLow, ensure_scratch_space

router = APIRouter(prefix="/api/guest", tags=["guest"])

NOT_TAKING = "This gallery is not taking more photos."


class UploadOut(BaseModel):
    accepted: bool = True


@router.post("/uploads", response_model=UploadOut, status_code=status.HTTP_201_CREATED)
def add_photo(
    request: Request, ctx: Guest, db: DbSession, storage: Storage, file: Annotated[UploadFile, File()]
) -> UploadOut:
    if not upload_allowed(db, ctx):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "This link does not take photos.")
    enforce(db, "guest.upload", f"session:{ctx.session.id}")
    enforce(db, "guest.upload_ip", f"ip:{client_ip(request)}")
    settings = get_settings()
    taken = (
        db.scalar(
            select(func.count()).where(
                MediaAsset.event_id == ctx.event.id,
                MediaAsset.source_grant_id.is_not(None),
                MediaAsset.uploaded_by.is_(None),
                MediaAsset.deleted_at.is_(None),
            )
        )
        or 0
    )
    if taken >= settings.guest_upload_per_event:
        raise HTTPException(status.HTTP_409_CONFLICT, NOT_TAKING)
    try:
        ensure_scratch_space(settings.guest_upload_max_bytes)
    except ScratchSpaceLow:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "Try again a little later.") from None
    try:
        # a duplicate of a photo already there is answered like a new one: nothing is revealed
        ingest_original(
            db, storage, ctx.event, file,
            album_id=ctx.grant.album_id, folder_id=None,
            uploader_id=None, source_grant_id=ctx.grant.id, guest=True,
        )
    except HTTPException as e:
        if isinstance(e.detail, dict):  # storage quota or the plan's Frames: never say which
            raise HTTPException(status.HTTP_409_CONFLICT, NOT_TAKING) from None
        if e.status_code == status.HTTP_413_CONTENT_TOO_LARGE:
            mb = settings.guest_upload_max_bytes // (1024 * 1024)
            raise HTTPException(status.HTTP_413_CONTENT_TOO_LARGE, f"That photo is over {mb} MB.") from None
        raise
    return UploadOut()
