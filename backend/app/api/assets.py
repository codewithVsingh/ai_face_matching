from __future__ import annotations

import hashlib
import logging
import os
import re
import tempfile
import time
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated, Literal
from urllib.parse import quote

from fastapi import (
    APIRouter,
    Depends,
    File,
    Form,
    HTTPException,
    Query,
    Response,
    UploadFile,
    status,
)
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError

from app import jobs, tombstones
from app.audit import audit
from app.config import get_settings
from app.deps import CurrentUser, DbSession, load_asset, load_event
from app.faces.registry import DEFAULT_EMBEDDER
from app.media import sniff_image_type
from app.models import (
    Album,
    Event,
    FaceEmbedding,
    Folder,
    GuestMatch,
    MediaAsset,
    StorageObject,
)
from app.storage import get_storage
from app.storage.base import EXT_FOR_TYPE, StorageAdapter, object_key

log = logging.getLogger("afm.assets")
router = APIRouter(prefix="/api", tags=["assets"])
Storage = Annotated[StorageAdapter, Depends(get_storage)]

CHUNK = 1024 * 1024
_UNSAFE = re.compile(r"[\x00-\x1f\x7f/\\]")


class AssetOut(BaseModel):
    id: uuid.UUID
    event_id: uuid.UUID
    album_id: uuid.UUID | None
    folder_id: uuid.UUID | None
    original_filename: str
    content_type: str
    byte_size: int
    status: str
    failure_reason: str | None
    width: int | None
    height: int | None
    captured_at: datetime | None
    faces_detected: int | None
    faces_indexed: int | None
    hidden: bool = False
    faces_excluded: bool = False
    created_at: datetime
    thumb_url: str
    preview_url: str
    duplicate: bool = False


class AssetPage(BaseModel):
    total: int
    items: list[AssetOut]


def _out(a: MediaAsset, duplicate: bool = False) -> AssetOut:
    return AssetOut(
        id=a.id,
        event_id=a.event_id,
        album_id=a.album_id,
        folder_id=a.folder_id,
        original_filename=a.original_filename,
        content_type=a.content_type,
        byte_size=a.byte_size,
        status=a.status,
        failure_reason=a.failure_reason,
        width=a.width,
        height=a.height,
        captured_at=a.captured_at,
        faces_detected=a.faces_detected,
        faces_indexed=a.faces_indexed,
        hidden=a.hidden_at is not None,
        faces_excluded=a.faces_excluded_at is not None,
        created_at=a.created_at,
        thumb_url=f"/api/assets/{a.id}/thumb",
        preview_url=f"/api/assets/{a.id}/preview",
        duplicate=duplicate,
    )


def _display_name(raw: str | None) -> str:
    """The client's filename is display-only: strip control chars and path parts."""
    name = _UNSAFE.sub("_", Path(raw or "upload").name).strip() or "upload"
    return name[:255]


_PRIVATE_IMAGE_HEADERS = {
    "Cache-Control": "private, no-store",  # private galleries must not sit in shared caches
    "X-Content-Type-Options": "nosniff",
}


def bytes_response(
    data: bytes, media_type: str, extra_headers: dict[str, str] | None = None
) -> Response:
    """Like `file_response`, for bytes made on the fly (watermarked or metadata-stripped)."""
    return Response(
        content=data,
        media_type=media_type,
        headers={**_PRIVATE_IMAGE_HEADERS, **(extra_headers or {})},
    )


def file_response(
    storage: StorageAdapter, obj: StorageObject, extra_headers: dict[str, str] | None = None
) -> StreamingResponse:
    """Stream a stored object with the headers every private image response needs."""
    f = storage.open(obj.key)

    def stream():
        try:
            while chunk := f.read(CHUNK):
                yield chunk
        finally:
            f.close()

    headers = {
        **_PRIVATE_IMAGE_HEADERS,
        "Content-Length": str(obj.byte_size),
        **(extra_headers or {}),
    }
    return StreamingResponse(stream(), media_type=obj.content_type, headers=headers)


@router.post(
    "/events/{event_id}/assets", response_model=AssetOut, status_code=status.HTTP_201_CREATED
)
def upload_asset(
    event_id: uuid.UUID,
    response: Response,
    user: CurrentUser,
    db: DbSession,
    storage: Storage,
    file: Annotated[UploadFile, File()],
    album_id: Annotated[uuid.UUID | None, Form()] = None,
    folder_id: Annotated[uuid.UUID | None, Form()] = None,
) -> AssetOut:
    event = load_event(db, user, event_id)
    if event.state != "active":
        raise HTTPException(status.HTTP_409_CONFLICT, "Event is archived")
    if folder_id and not album_id:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "folder_id requires album_id")
    if album_id and not db.scalar(
        select(Album.id).where(Album.id == album_id, Album.event_id == event.id)
    ):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Album not found")
    if folder_id and not db.scalar(
        select(Folder.id).where(Folder.id == folder_id, Folder.album_id == album_id)
    ):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Folder not found")

    settings = get_settings()
    # 1. stream to a temp file, hashing and enforcing the size cap as bytes arrive
    fd, tmp_name = tempfile.mkstemp(suffix=".upload")
    tmp = Path(tmp_name)
    sha, size, content_type = hashlib.sha256(), 0, None
    try:
        with os.fdopen(fd, "wb") as out:
            while chunk := file.file.read(CHUNK):
                if content_type is None:
                    content_type = sniff_image_type(chunk[:16])
                    if content_type is None:
                        raise HTTPException(
                            status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
                            "Only JPEG, PNG and WebP images are supported",
                        )
                size += len(chunk)
                if size > settings.max_upload_bytes:
                    raise HTTPException(status.HTTP_413_CONTENT_TOO_LARGE, "File too large")
                sha.update(chunk)
                out.write(chunk)
        if size == 0:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "Empty file")
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise
    digest = sha.hexdigest()

    # 2. exact duplicate inside this event: return the existing asset, store nothing new
    existing = db.scalar(
        select(MediaAsset).where(MediaAsset.event_id == event.id, MediaAsset.sha256 == digest)
    )
    if existing:
        tmp.unlink(missing_ok=True)
        response.status_code = status.HTTP_200_OK
        return _out(existing, duplicate=True)

    # 3. commit the immutable original, then the rows + job in ONE transaction
    asset_id = uuid.uuid4()
    key = object_key(event.org_id, event.id, asset_id, "original", EXT_FOR_TYPE[content_type])
    storage.put_file(key, tmp)
    try:
        asset = MediaAsset(
            id=asset_id,
            org_id=event.org_id,
            event_id=event.id,
            album_id=album_id,
            folder_id=folder_id,
            original_filename=_display_name(file.filename),
            content_type=content_type,
            byte_size=size,
            sha256=digest,
            uploaded_by=user.id,
        )
        db.add(asset)
        db.flush()
        db.add(
            StorageObject(
                org_id=event.org_id,
                asset_id=asset_id,
                kind="original",
                backend=storage.name,
                key=key,
                content_type=content_type,
                byte_size=size,
                sha256=digest,
            )
        )
        jobs.enqueue(db, jobs.PROCESS_ASSET, asset, jobs.process_asset_key(asset_id))
        audit(
            db,
            "asset.upload",
            org_id=event.org_id,
            event_id=event.id,
            actor=user.id,
            object_type="asset",
            object_id=asset_id,
            bytes=size,
        )
        db.commit()
    except IntegrityError:
        db.rollback()
        storage.delete(key)
        # lost a race with a concurrent upload of the same bytes
        existing = db.scalar(
            select(MediaAsset).where(MediaAsset.event_id == event.id, MediaAsset.sha256 == digest)
        )
        if existing is None:
            raise
        response.status_code = status.HTTP_200_OK
        return _out(existing, duplicate=True)
    except BaseException:
        db.rollback()
        storage.delete(key)
        raise
    return _out(asset)


@router.get("/events/{event_id}/assets", response_model=AssetPage)
def list_assets(
    event_id: uuid.UUID,
    user: CurrentUser,
    db: DbSession,
    album_id: uuid.UUID | None = None,
    folder_id: uuid.UUID | None = None,
    asset_status: Annotated[str | None, Query(alias="status")] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> AssetPage:
    event = load_event(db, user, event_id)
    where = [MediaAsset.event_id == event.id]
    if album_id:
        where.append(MediaAsset.album_id == album_id)
    if folder_id:
        where.append(MediaAsset.folder_id == folder_id)
    if asset_status:
        where.append(MediaAsset.status == asset_status)
    total = db.scalar(select(func.count()).select_from(MediaAsset).where(*where)) or 0
    rows = db.scalars(
        select(MediaAsset)
        .where(*where)
        .order_by(MediaAsset.captured_at.asc().nulls_last(), MediaAsset.created_at, MediaAsset.id)
        .limit(limit)
        .offset(offset)
    )
    return AssetPage(total=total, items=[_out(a) for a in rows])


@router.get("/assets/{asset_id}", response_model=AssetOut)
def get_asset(asset_id: uuid.UUID, user: CurrentUser, db: DbSession) -> AssetOut:
    return _out(load_asset(db, user, asset_id))


class AssetPatch(BaseModel):
    """Only the fields that are sent change. `album_id`/`folder_id` may be null to unfile."""

    hidden: bool | None = None
    album_id: uuid.UUID | None = None
    folder_id: uuid.UUID | None = None
    # true = never keep face vectors for this photo (e.g. a bystander asked); false = allow again
    faces_excluded: bool | None = None


@router.patch("/assets/{asset_id}", response_model=AssetOut)
def patch_asset(
    asset_id: uuid.UUID, body: AssetPatch, user: CurrentUser, db: DbSession
) -> AssetOut:
    """Hide/restore a photo for guests, and/or file it into an album and folder."""
    asset = load_asset(db, user, asset_id)
    sent = body.model_fields_set & {"hidden", "album_id", "folder_id", "faces_excluded"}
    if not sent:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Nothing to change")

    if "hidden" in sent and body.hidden is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "hidden must be true or false")
    if "faces_excluded" in sent and body.faces_excluded is None:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, "faces_excluded must be true or false"
        )
    if sent & {"album_id", "folder_id"}:
        album_id = body.album_id if "album_id" in sent else asset.album_id
        # changing the album without naming a folder drops the old folder (it belongs to the old album)
        folder_id = body.folder_id if "folder_id" in sent else None
        if folder_id and not album_id:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT, "folder_id requires album_id"
            )
        if album_id and not db.scalar(
            select(Album.id).where(Album.id == album_id, Album.event_id == asset.event_id)
        ):
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Album not found")
        if folder_id and not db.scalar(
            select(Folder.id).where(Folder.id == folder_id, Folder.album_id == album_id)
        ):
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Folder not found")
        asset.album_id, asset.folder_id = album_id, folder_id
        audit(
            db,
            "asset.move",
            org_id=asset.org_id,
            event_id=asset.event_id,
            actor=user.id,
            object_type="asset",
            object_id=asset.id,
        )

    if "hidden" in sent:
        if body.hidden and asset.hidden_at is None:
            asset.hidden_at = datetime.now(UTC)
            db.execute(delete(GuestMatch).where(GuestMatch.asset_id == asset.id))
        elif not body.hidden:
            asset.hidden_at = None
        audit(
            db,
            "asset.hide" if body.hidden else "asset.unhide",
            org_id=asset.org_id,
            event_id=asset.event_id,
            actor=user.id,
            object_type="asset",
            object_id=asset.id,
        )

    if "faces_excluded" in sent:
        _set_faces_excluded(db, asset, bool(body.faces_excluded), user.id)
    db.commit()
    return _out(asset)


def _set_faces_excluded(db, asset: MediaAsset, excluded: bool, actor: uuid.UUID) -> None:
    """Opt one photo out of (or back into) face matching."""
    if excluded and asset.faces_excluded_at is None:
        asset.faces_excluded_at = datetime.now(UTC)
        if asset.faces_indexed is not None:
            asset.faces_indexed = 0
        # write the photo row FIRST: that waits for an indexing job already working on this photo
        # (it holds a shared lock on the row), so the delete below cannot be undone by it
        db.flush()
        db.execute(delete(FaceEmbedding).where(FaceEmbedding.asset_id == asset.id))
    elif not excluded and asset.faces_excluded_at is not None:
        asset.faces_excluded_at = None
        event = db.get(Event, asset.event_id)
        if event is not None and event.face_search_enabled and event.state == "active":
            key = jobs.index_faces_key(asset.id, DEFAULT_EMBEDDER.key, time.time_ns())
            jobs.enqueue(db, jobs.INDEX_FACES, asset, key)
    else:
        return  # nothing changed, nothing to record
    audit(
        db,
        "asset.faces_excluded" if excluded else "asset.faces_included",
        org_id=asset.org_id,
        event_id=asset.event_id,
        actor=actor,
        object_type="asset",
        object_id=asset.id,
    )


@router.get("/assets/{asset_id}/{kind}")
def get_asset_file(
    asset_id: uuid.UUID,
    kind: Literal["thumb", "preview", "original"],
    user: CurrentUser,
    db: DbSession,
    storage: Storage,
) -> StreamingResponse:
    asset = load_asset(db, user, asset_id)
    obj = db.scalar(
        select(StorageObject).where(StorageObject.asset_id == asset.id, StorageObject.kind == kind)
    )
    if obj is None or not storage.exists(obj.key):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "File not available (still processing?)")
    headers: dict[str, str] = {}
    if kind == "original":
        headers["Content-Disposition"] = (
            f"attachment; filename*=UTF-8''{quote(asset.original_filename)}"
        )
    return file_response(storage, obj, headers)


@router.delete("/assets/{asset_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_asset(asset_id: uuid.UUID, user: CurrentUser, db: DbSession, storage: Storage) -> None:
    asset = load_asset(db, user, asset_id)
    keys = db.scalars(select(StorageObject.key).where(StorageObject.asset_id == asset.id)).all()
    # the tombstone is written in the SAME transaction as the delete: whatever happens next, the
    # stored files are remembered until they are really gone
    tombstone = tombstones.record(
        db,
        org_id=asset.org_id,
        event_id=asset.event_id,
        kind="asset",
        subject_id=asset.id,
        keys=list(keys),
        asset_count=1,
        actor=user.id,
    )
    tombstone_id = tombstone.id
    audit(
        db,
        "asset.delete",
        org_id=asset.org_id,
        event_id=asset.event_id,
        actor=user.id,
        object_type="asset",
        object_id=asset.id,
    )
    db.delete(asset)  # FK cascades remove storage_object, face_embedding and queued jobs
    db.commit()
    tombstones.run_and_commit(db, storage, [tombstone_id])
