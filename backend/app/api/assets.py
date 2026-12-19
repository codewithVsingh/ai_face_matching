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

from app import collections, drive, jobs, profiling, review, storageops, tombstones, uploads, usage
from app.audit import audit
from app.billing import entitlements
from app.config import get_settings
from app.deps import (
    OWNER_ONLY,
    CurrentUser,
    DbSession,
    load_asset,
    load_event,
    require_event_perm,
)
from app.faces.registry import DEFAULT_EMBEDDER
from app.media import sniff_image_type
from app.models import (
    Album,
    Event,
    EventHighlight,
    FaceEmbedding,
    Folder,
    GuestMatch,
    MediaAsset,
    Organization,
    StorageObject,
)
from app.ratelimit import enforce
from app.resources import ScratchSpaceLow, ensure_scratch_space
from app.storage import get_storage
from app.storage.base import (
    EXT_FOR_TYPE,
    ProviderUnavailable,
    StorageAdapter,
    UnsupportedCapability,
    canonical_key,
    object_key,
)
from app.storage.registry import resolve_obj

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
    failure_code: str | None = None
    deleted: bool = False
    image_format: str | None = None
    camera_make: str | None = None
    camera_model: str | None = None
    # Phase 10 (Photo Drive)
    favorite: bool = False
    tags: list[str] = []
    deleted_at: datetime | None = None
    album_title: str | None = None  # filled by the list; where a trashed photo came from
    folder_name: str | None = None
    highlighted: bool = False  # Phase 11: chosen for the guest Highlights (filled by the list)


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
        failure_code=a.failure_code,
        deleted=a.deleted_at is not None,
        image_format=a.image_format,
        camera_make=a.camera_make,
        camera_model=a.camera_model,
        favorite=bool(a.favorite),
        tags=list(a.tags or []),
        deleted_at=a.deleted_at,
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
    f = resolve_obj(storage, obj).open(obj.key)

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
    relative_path: Annotated[str | None, Form()] = None,
) -> AssetOut:
    with profiling.record("classic_upload"):
        return _upload_asset(
            event_id, response, user, db, storage, file, album_id, folder_id, relative_path
        )


def _quota_shortfall(db: DbSession, org_id: uuid.UUID, size: int, *, lock: bool) -> int | None:
    """None when `size` more bytes fit in the workspace quota, else the bytes still available.

    `lock=True` takes the per-workspace row lock (held until the caller's transaction ends), which is what
    makes the answer authoritative against concurrent classic and direct uploads."""
    org = usage.lock_org(db, org_id) if lock else db.get(Organization, org_id)
    quota = usage.quota_for(org) if org is not None else None
    if quota is None:
        return None
    used = usage.committed_original_bytes(db, org_id) + usage.reserved_bytes(db, org_id)
    return None if used + size <= quota else max(quota - used, 0)


def _quota_exceeded(available: int) -> HTTPException:
    return HTTPException(
        status.HTTP_413_CONTENT_TOO_LARGE,
        {
            "code": "quota_exceeded",
            "message": "Not enough storage left in this workspace for this file.",
            "available_bytes": available,
        },
    )


def _upload_asset(
    event_id: uuid.UUID,
    response: Response,
    user: CurrentUser,
    db: DbSession,
    storage: StorageAdapter,
    file: UploadFile,
    album_id: uuid.UUID | None,
    folder_id: uuid.UUID | None,
    relative_path: str | None = None,
) -> AssetOut:
    lap = profiling.lap()
    enforce(db, "upload.classic", str(user.id))
    event = load_event(db, user, event_id, need="assets.upload")
    if event.state != "active":
        raise HTTPException(status.HTTP_409_CONFLICT, "Event is archived")
    try:
        ensure_scratch_space(get_settings().max_upload_bytes)
    except ScratchSpaceLow:
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE, "The server is short of disk space. Try later."
        ) from None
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
    if relative_path:
        # a picked folder keeps its sub-folders: same rules as the direct upload's relative_path
        try:
            names = uploads.normalize_relative_path(relative_path)
            if names and not album_id:
                raise HTTPException(
                    status.HTTP_422_UNPROCESSABLE_CONTENT, "A folder path needs an album"
                )
            if names:
                album = db.execute(
                    select(Album).where(Album.id == album_id).with_for_update()
                ).scalar_one()
                folder_id = uploads.ensure_folders(db, album, folder_id, names)
                db.commit()  # the folders must survive the rollback before the storage write
        except uploads.UploadError as e:
            raise HTTPException(e.status, e.message) from None
    lap = profiling.lap_to("authorize_event_db", lap)
    asset, duplicate = ingest_original(
        db, storage, event, file, album_id=album_id, folder_id=folder_id,
        uploader_id=user.id, source_grant_id=None, guest=False, lap=lap,
    )
    if duplicate:
        response.status_code = status.HTTP_200_OK
    return _out(asset, duplicate=duplicate)


def ingest_original(
    db: DbSession,
    storage: StorageAdapter,
    event: Event,
    file: UploadFile,
    *,
    album_id: uuid.UUID | None,
    folder_id: uuid.UUID | None,
    uploader_id: uuid.UUID | None,
    source_grant_id: uuid.UUID | None,
    guest: bool,
    lap: float | None = None,
) -> tuple[MediaAsset, bool]:
    """Store one uploaded original and queue its processing; returns (asset, was_duplicate).

    Shared by the staff upload and the guest upload (Phase 27.1). A guest upload (`guest=True`) has the
    smaller guest size cap and is always held for approval; everything else (type sniffing, duplicate
    check, workspace quota, the plan's Frames, the object write, the job) is the same code."""
    lap = profiling.lap() if lap is None else lap
    settings = get_settings()
    max_bytes = settings.guest_upload_max_bytes if guest else settings.max_upload_bytes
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
                if size > max_bytes:
                    raise HTTPException(status.HTTP_413_CONTENT_TOO_LARGE, "File too large")
                with profiling.stage("sha256"):
                    sha.update(chunk)
                out.write(chunk)
        if size == 0:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "Empty file")
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise
    digest = sha.hexdigest()
    profiling.count("scratch_bytes", size)
    lap = profiling.lap_to("receive_and_scratch_write_incl_sha256", lap)

    # 2. exact duplicate inside this event: return the existing asset, store nothing new
    existing = db.scalar(
        select(MediaAsset).where(MediaAsset.event_id == event.id, MediaAsset.sha256 == digest)
    )
    lap = profiling.lap_to("duplicate_check_db", lap)
    if existing:
        tmp.unlink(missing_ok=True)
        return existing, True

    # 2b. workspace quota (originals + bytes reserved by direct uploads). The check that matters runs
    #     under the per-workspace lock the direct-upload sessions use, so the two paths cannot
    #     oversubscribe, but it runs TWICE (Phase 6.5): once now so an obviously too-big file is refused
    #     before any storage write, and once more, authoritatively, right before the rows are committed.
    #     The lock is NOT held across the storage write: measured with an object store, holding it
    #     there serialized every upload of a workspace behind the slowest PUT (docs/phases/
    #     PHASE_06_5_PERFORMANCE_REPORT.md). A file that no longer fits at the second check is removed
    #     again, so nothing is charged and nothing is left behind.
    org_id = event.org_id
    short = _quota_shortfall(db, org_id, size, lock=False)
    if short is not None:
        tmp.unlink(missing_ok=True)
        raise _quota_exceeded(short)
    try:  # Phase 22: the plan's Frames (checked again under the lock below)
        entitlements.check_upload(db, db.get(Organization, org_id), event)
    except entitlements.PlanLimit as exc:
        tmp.unlink(missing_ok=True)
        raise exc.http() from None
    db.rollback()  # no lock and no idle connection while the object is written
    lap = profiling.lap_to("quota_precheck_db", lap)

    # 3. commit the immutable original, then the rows + job in ONE transaction
    asset_id = uuid.uuid4()
    # The legacy local disk keeps its readable layout; every object-storage provider gets the managed
    # `v1/<org>/<event>/<asset>/original/<token>` key (the same as a direct upload), so cleanup and
    # migration treat classic and direct uploads alike (Phase 6.5, P6-B19).
    key = (
        object_key(event.org_id, event.id, asset_id, "original", EXT_FOR_TYPE[content_type])
        if storage.name == "local"
        else canonical_key(event.org_id, event.id, asset_id, "original")
    )
    storage.put_file(key, tmp)
    lap = profiling.lap_to("original_put", lap)
    try:
        # authoritative quota check, under the workspace lock, in the same transaction as the rows
        short = _quota_shortfall(db, org_id, size, lock=True)
        if (
            short is not None
        ):  # lost a race for the last bytes: the handler below removes the object
            raise _quota_exceeded(short)
        try:
            entitlements.check_upload(db, db.get(Organization, org_id), event)
        except entitlements.PlanLimit as exc:
            raise exc.http() from None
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
            uploaded_by=uploader_id,
            source_grant_id=source_grant_id,
        )
        if guest:
            review.hold_guest_upload(asset)  # Phase 27.1: a guest's photo is always held
        else:
            review.hold_if_needed(db, event, asset, uploader_id)  # Phase 22: the approval queue
        db.add(asset)
        db.flush()
        db.add(
            StorageObject(
                org_id=event.org_id,
                asset_id=asset_id,
                kind="original",
                backend=storage.name,
                bucket=getattr(storage, "bucket", None),
                key=key,
                content_type=content_type,
                byte_size=size,
                sha256=digest,
                checksum_source="server_stream_sha256",
            )
        )
        jobs.enqueue(db, jobs.PROCESS_ASSET, asset, jobs.process_asset_key(asset_id))
        audit(
            db,
            "asset.upload",
            org_id=event.org_id,
            event_id=event.id,
            actor=uploader_id,
            object_type="asset",
            object_id=asset_id,
            bytes=size,
            **({"via": "guest_link"} if guest else {}),
        )
        db.commit()
        profiling.lap_to("db_rows_and_commit", lap)
    except IntegrityError:
        db.rollback()
        storage.delete(key)
        # lost a race with a concurrent upload of the same bytes
        existing = db.scalar(
            select(MediaAsset).where(MediaAsset.event_id == event.id, MediaAsset.sha256 == digest)
        )
        if existing is None:
            raise
        return existing, True
    except BaseException:
        db.rollback()
        storage.delete(key)
        raise
    return asset, False


@router.get("/events/{event_id}/assets", response_model=AssetPage)
def list_assets(
    event_id: uuid.UUID,
    user: CurrentUser,
    db: DbSession,
    scope: Annotated[drive.AssetScope, Query()],
    sort: drive.Sort = "default",
    direction: Annotated[drive.Direction, Query(alias="dir")] = "asc",
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> AssetPage:
    """The Photo Drive listing: filtered, sorted and paged in the database."""
    event = load_event(db, user, event_id, need="assets.read")
    if scope.trash:
        require_event_perm(db, user, event, "assets.trash")
    where = drive.where_for(db, event.id, scope)
    total = db.scalar(select(func.count()).select_from(MediaAsset).where(*where)) or 0
    rows = list(
        db.scalars(
            select(MediaAsset)
            .where(*where)
            .order_by(*drive.order_for(sort, direction))
            .limit(limit)
            .offset(offset)
        )
    )
    albums = {
        r.id: r.title
        for r in db.execute(select(Album.id, Album.title).where(Album.event_id == event.id))
    }
    fids = {a.folder_id for a in rows if a.folder_id}
    folders = (
        {
            r.id: r.name
            for r in db.execute(select(Folder.id, Folder.name).where(Folder.id.in_(fids)))
        }
        if fids
        else {}
    )
    marked = (
        set(
            db.scalars(
                select(EventHighlight.asset_id).where(
                    EventHighlight.event_id == event.id,
                    EventHighlight.asset_id.in_([a.id for a in rows]),
                )
            )
        )
        if rows
        else set()
    )
    items = []
    for a in rows:
        o = _out(a)
        o.highlighted = a.id in marked
        o.album_title = albums.get(a.album_id) if a.album_id else None
        o.folder_name = folders.get(a.folder_id) if a.folder_id else None
        items.append(o)
    return AssetPage(total=total, items=items)


@router.get("/assets/{asset_id}", response_model=AssetOut)
def get_asset(asset_id: uuid.UUID, user: CurrentUser, db: DbSession) -> AssetOut:
    return _out(load_asset(db, user, asset_id, need="assets.read"))


class AssetPatch(BaseModel):
    """Only the fields that are sent change. `album_id`/`folder_id` may be null to unfile."""

    hidden: bool | None = None
    album_id: uuid.UUID | None = None
    folder_id: uuid.UUID | None = None
    # true = never keep face vectors for this photo (e.g. a bystander asked); false = allow again
    faces_excluded: bool | None = None
    favorite: bool | None = None
    tags: list[str] | None = None  # the complete tag list (replaces the old one)


@router.patch("/assets/{asset_id}", response_model=AssetOut)
def patch_asset(
    asset_id: uuid.UUID, body: AssetPatch, user: CurrentUser, db: DbSession
) -> AssetOut:
    """Hide/restore a photo for guests, and/or file it into an album and folder."""
    asset = load_asset(db, user, asset_id, need="assets.write")
    if asset.deleted_at is not None:
        raise HTTPException(
            status.HTTP_409_CONFLICT, "This photo is in the trash. Restore it first."
        )
    sent = body.model_fields_set & {
        "hidden",
        "album_id",
        "folder_id",
        "faces_excluded",
        "favorite",
        "tags",
    }
    if not sent:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Nothing to change")

    if "faces_excluded" in sent:
        require_event_perm(db, user, asset, "ai.rescan")
    if "hidden" in sent and body.hidden is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "hidden must be true or false")
    if "hidden" in sent and body.hidden is False:
        # showing a hidden photo to guests is a publication decision
        require_event_perm(db, user, asset, "assets.visibility")
    if "faces_excluded" in sent and body.faces_excluded is None:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, "faces_excluded must be true or false"
        )
    if "favorite" in sent and body.favorite is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "favorite must be true or false")
    if "tags" in sent:
        if body.tags is None:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "tags must be a list")
        try:
            tags = drive.clean_tags(body.tags)
        except ValueError as e:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(e)) from None
        if len(tags) > drive.MAX_TAGS:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT, f"At most {drive.MAX_TAGS} tags per photo"
            )
        taken_off = set(asset.tags or []) - set(tags)
        if taken_off & collections.private_tags(db, asset.event_id):
            # that tag keeps the photo in a private collection: removing it publishes the photo
            require_event_perm(db, user, asset, "assets.visibility")
        asset.tags = tags
        audit(
            db,
            "asset.tag",
            org_id=asset.org_id,
            event_id=asset.event_id,
            actor=user.id,
            object_type="asset",
            object_id=asset.id,
        )
    if "favorite" in sent:
        asset.favorite = bool(body.favorite)
    if sent & {"album_id", "folder_id"}:
        album_id = body.album_id if "album_id" in sent else asset.album_id
        # changing the album without naming a folder drops the old folder (it belongs to the old album)
        folder_id = body.folder_id if "folder_id" in sent else None
        try:
            place_asset(db, asset, album_id, folder_id, user.id)
        except LookupError as e:
            raise HTTPException(status.HTTP_404_NOT_FOUND, str(e)) from None
        except ValueError as e:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(e)) from None

    if "hidden" in sent:
        set_hidden(db, asset, bool(body.hidden), user.id)

    if "faces_excluded" in sent:
        _set_faces_excluded(db, asset, bool(body.faces_excluded), user.id)
    db.commit()
    return _out(asset)


def place_asset(
    db, asset: MediaAsset, album_id: uuid.UUID | None, folder_id: uuid.UUID | None, actor: uuid.UUID
) -> None:
    """File a photo into an album (and folder) of ITS OWN event. Hidden photos stay hidden: moving
    never changes who can see a photo. Raises LookupError (unknown target) / ValueError."""
    if folder_id and not album_id:
        raise ValueError("folder_id requires album_id")
    if album_id and not db.scalar(
        select(Album.id).where(Album.id == album_id, Album.event_id == asset.event_id)
    ):
        raise LookupError("Album not found")
    if folder_id and not db.scalar(
        select(Folder.id).where(Folder.id == folder_id, Folder.album_id == album_id)
    ):
        raise LookupError("Folder not found")
    if (asset.album_id, asset.folder_id) == (album_id, folder_id):
        return
    asset.album_id, asset.folder_id = album_id, folder_id
    audit(
        db,
        "asset.move",
        org_id=asset.org_id,
        event_id=asset.event_id,
        actor=actor,
        object_type="asset",
        object_id=asset.id,
    )


def set_hidden(db, asset: MediaAsset, hidden: bool, actor: uuid.UUID) -> None:
    if hidden and asset.hidden_at is None:
        asset.hidden_at = datetime.now(UTC)
        db.execute(delete(GuestMatch).where(GuestMatch.asset_id == asset.id))
    elif not hidden:
        asset.hidden_at = None
        asset.hidden_by_trash = False
        if asset.review_state == "pending":  # showing a held photo IS approving it (Phase 22)
            asset.review_state, asset.reviewed_by = "approved", actor
            asset.reviewed_at = datetime.now(UTC)
    audit(
        db,
        "asset.hide" if hidden else "asset.unhide",
        org_id=asset.org_id,
        event_id=asset.event_id,
        actor=actor,
        object_type="asset",
        object_id=asset.id,
    )


def trash_one(db, asset: MediaAsset, actor: uuid.UUID) -> bool:
    """Move one (row-locked) photo to the trash. Returns False when it already was there."""
    if asset.deleted_at is not None:
        return False
    now = datetime.now(UTC)
    asset.deleted_at, asset.deleted_by = now, actor
    if asset.hidden_at is None:
        asset.hidden_at, asset.hidden_by_trash = now, True
    db.execute(delete(GuestMatch).where(GuestMatch.asset_id == asset.id))
    db.execute(delete(FaceEmbedding).where(FaceEmbedding.asset_id == asset.id))
    asset.faces_detected = asset.faces_indexed = None
    audit(
        db,
        "asset.trash",
        org_id=asset.org_id,
        event_id=asset.event_id,
        actor=actor,
        object_type="asset",
        object_id=asset.id,
    )
    return True


def restore_one(db, asset: MediaAsset, actor: uuid.UUID) -> bool:
    """Bring one (row-locked) trashed photo back as it was. False when it was not in the trash."""
    if asset.deleted_at is None:
        return False
    asset.deleted_at, asset.deleted_by = None, None
    if asset.hidden_by_trash:
        asset.hidden_at, asset.hidden_by_trash = None, False
    if asset.review_state == "rejected":
        # a rejected photo never goes live by being restored: it waits in the approval queue again
        asset.review_state, asset.reviewed_by, asset.reviewed_at = "pending", None, None
        asset.hidden_at = datetime.now(UTC)
    event = db.get(Event, asset.event_id)
    if asset.status in ("uploaded", "processing"):
        # trashed before (or while) it was processed: the worker stood down, so queue it again
        asset.status = "uploaded"
        jobs.enqueue(
            db,
            jobs.PROCESS_ASSET,
            asset,
            f"{jobs.PROCESS_ASSET}:{asset.id}:restore:{time.time_ns()}",
        )
    elif (
        asset.status == "ready"
        and asset.faces_excluded_at is None
        and event is not None
        and event.face_search_enabled
        and event.state == "active"
    ):  # the face data was removed with the trash: rebuild it
        key = jobs.index_faces_key(asset.id, DEFAULT_EMBEDDER.key, time.time_ns())
        jobs.enqueue(db, jobs.INDEX_FACES, asset, key)
    audit(
        db,
        "asset.restore",
        org_id=asset.org_id,
        event_id=asset.event_id,
        actor=actor,
        object_type="asset",
        object_id=asset.id,
    )
    return True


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
    enforce(db, "asset.file", str(user.id))
    asset = load_asset(db, user, asset_id, need="exports" if kind == "original" else "assets.read")
    if asset.status == "quarantined" and kind == "original":
        # a quarantined original (malware verdict or unreadable image) is never handed out
        raise HTTPException(status.HTTP_409_CONFLICT, "This file is quarantined")
    obj = db.scalar(
        select(StorageObject).where(StorageObject.asset_id == asset.id, StorageObject.kind == kind)
    )
    if obj is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "File not available (still processing?)")
    try:
        present = resolve_obj(storage, obj).exists(obj.key)
    except ProviderUnavailable:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "Storage is unavailable") from None
    if not present:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "File not available (still processing?)")
    headers: dict[str, str] = {}
    if kind == "original":
        headers["Content-Disposition"] = (
            f"attachment; filename*=UTF-8''{quote(asset.original_filename)}"
        )
    return file_response(storage, obj, headers)


@router.delete("/assets/{asset_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_asset(asset_id: uuid.UUID, user: CurrentUser, db: DbSession, storage: Storage) -> None:
    """Permanent deletion (also what emptying the trash does). **Workspace owners only**: a
    photographer can trash and restore, but cannot destroy an original (Phase 6.5; a non-owner gets
    the same 404 as for an unknown id). The deletion manifest is written in the SAME transaction as
    the delete: whatever happens next, the stored files are remembered until they are really gone."""
    asset = load_asset(db, user, asset_id, OWNER_ONLY)
    tombstone_id = storageops.purge_asset(db, asset, actor=user.id)
    db.commit()
    tombstones.run_and_commit(db, storage, [tombstone_id])


# ---- trash / restore / retry / signed link (Phase 6) -------------------------------------------
@router.post("/assets/{asset_id}/trash", response_model=AssetOut)
def trash_asset(asset_id: uuid.UUID, user: CurrentUser, db: DbSession) -> AssetOut:
    """Withdraw a photo: instantly gone from every guest view, not processed any more, its face
    data removed. Nothing is deleted from storage; `restore` undoes it, `DELETE` purges for good."""
    asset = load_asset(db, user, asset_id, need="assets.trash")
    asset = db.execute(
        select(MediaAsset).where(MediaAsset.id == asset.id).with_for_update()
    ).scalar_one()
    trash_one(db, asset, user.id)
    db.commit()
    return _out(asset)


@router.post("/assets/{asset_id}/restore", response_model=AssetOut)
def restore_asset(asset_id: uuid.UUID, user: CurrentUser, db: DbSession) -> AssetOut:
    """Bring a trashed photo back (as it was: a photo the owner hid before stays hidden)."""
    asset = load_asset(db, user, asset_id, need="assets.trash")
    asset = db.execute(
        select(MediaAsset).where(MediaAsset.id == asset.id).with_for_update()
    ).scalar_one()
    restore_one(db, asset, user.id)
    db.commit()
    return _out(asset)


@router.post(
    "/assets/{asset_id}/retry", response_model=AssetOut, status_code=status.HTTP_202_ACCEPTED
)
def retry_processing(asset_id: uuid.UUID, user: CurrentUser, db: DbSession) -> AssetOut:
    """Queue processing again for a photo whose processing FAILED (storage trouble, timeouts).
    A photo that was refused as not-a-photo (quarantined) is not retryable: the file is the problem."""
    asset = load_asset(db, user, asset_id, need="assets.upload")
    asset = db.execute(
        select(MediaAsset).where(MediaAsset.id == asset.id).with_for_update()
    ).scalar_one()
    if asset.deleted_at is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, "This photo is in the trash.")
    if asset.status != "failed":
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            {
                "code": "not_retryable",
                "message": "Only photos whose processing failed can be retried.",
            },
        )
    asset.status, asset.failure_reason, asset.failure_code = "uploaded", None, None
    jobs.enqueue(
        db, jobs.PROCESS_ASSET, asset, f"{jobs.PROCESS_ASSET}:{asset.id}:retry:{time.time_ns()}"
    )
    audit(
        db,
        "asset.retry",
        org_id=asset.org_id,
        event_id=asset.event_id,
        actor=user.id,
        object_type="asset",
        object_id=asset.id,
    )
    db.commit()
    return _out(asset)


class LinkOut(BaseModel):
    url: str
    expires_in: int
    kind: str


@router.get("/assets/{asset_id}/{kind}/link", response_model=LinkOut)
def asset_link(
    asset_id: uuid.UUID,
    kind: Literal["thumb", "preview", "original"],
    response: Response,
    user: CurrentUser,
    db: DbSession,
    storage: Storage,
) -> LinkOut:
    """A short-lived signed URL for one representation, issued only after the membership check.
    Once issued it is a bearer credential until it expires: it cannot be revoked early (see the
    security review), which is why the lifetime is short and nothing is cached or logged."""
    response.headers["Cache-Control"] = "no-store"
    enforce(db, "asset.link", str(user.id))
    asset = load_asset(db, user, asset_id, need="exports" if kind == "original" else "assets.read")
    if asset.status == "quarantined" and kind == "original":
        raise HTTPException(status.HTTP_409_CONFLICT, "This file is quarantined")
    obj = db.scalar(
        select(StorageObject).where(StorageObject.asset_id == asset.id, StorageObject.kind == kind)
    )
    if obj is None or asset.deleted_at is not None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "File not available")
    try:
        store = resolve_obj(storage, obj)
        ttl = get_settings().asset_link_ttl_seconds
        url = store.presign_get(
            obj.key, ttl, filename=asset.original_filename if kind == "original" else None
        )
    except ProviderUnavailable:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "Storage is unavailable") from None
    except UnsupportedCapability:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            {"code": "signed_links_unavailable", "message": "Use the standard download."},
        ) from None
    audit(
        db,
        "asset.link",
        org_id=asset.org_id,
        event_id=asset.event_id,
        actor=user.id,
        object_type="asset",
        object_id=asset.id,
        kind=kind,
    )
    db.commit()
    return LinkOut(url=url, expires_in=ttl, kind=kind)
