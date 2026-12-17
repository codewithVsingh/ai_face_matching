"""The photographer's own ZIP of an event (or one album): everything, as uploaded or web-size.

Unlike the guest side this is the owners' own material: real filenames, byte-exact originals
(nothing is stripped or stamped). It is built by the same worker and expires the same way.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Response, status
from pydantic import BaseModel
from sqlalchemy import func, select

from app import exports, tombstones
from app.api.export_common import ExportOut, export_out, zip_response
from app.audit import audit
from app.config import get_settings
from app.deps import CurrentUser, DbSession, load_event
from app.models import Album, ExportJob, MediaAsset, StorageObject
from app.ratelimit import enforce
from app.storage import get_storage
from app.storage.base import StorageAdapter

router = APIRouter(prefix="/api/events/{event_id}/exports", tags=["exports"])
Storage = Annotated[StorageAdapter, Depends(get_storage)]


def _base(event_id: uuid.UUID) -> str:
    return f"/api/events/{event_id}/exports"


class StaffExportRequest(BaseModel):
    quality: Literal["original", "web"] = "original"  # original = byte-for-byte as uploaded
    album_id: uuid.UUID | None = None  # None = the whole event


def _load(db, event_id: uuid.UUID, export_id: uuid.UUID) -> ExportJob:
    e = db.scalar(
        select(ExportJob).where(
            ExportJob.id == export_id,
            ExportJob.event_id == event_id,
            ExportJob.user_id.is_not(None),
        )
    )
    if e is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Download not found")
    return e


@router.post("", response_model=ExportOut, status_code=status.HTTP_202_ACCEPTED)
def request_export(
    event_id: uuid.UUID, body: StaffExportRequest, user: CurrentUser, db: DbSession
) -> ExportOut:
    event = load_event(db, user, event_id, need="exports")
    settings = get_settings()
    enforce(db, "export.create", f"user:{user.id}")
    if event.state != "active":
        raise HTTPException(status.HTTP_409_CONFLICT, "Event is archived")
    if body.album_id is not None and not db.scalar(
        select(Album.id).where(Album.id == body.album_id, Album.event_id == event.id)
    ):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Album not found")
    active = (
        db.scalar(
            select(func.count())
            .select_from(ExportJob)
            .where(
                ExportJob.event_id == event.id,
                ExportJob.user_id == user.id,
                ExportJob.state.in_(("queued", "running", "ready")),
            )
        )
        or 0
    )
    if active >= settings.export_max_active_per_session:
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            "You already have several downloads for this event. Download or remove one first.",
        )
    q = select(MediaAsset.id).where(
        MediaAsset.event_id == event.id,
        MediaAsset.status == "ready",
        MediaAsset.deleted_at.is_(None),
    )
    if body.album_id is not None:
        q = q.where(MediaAsset.album_id == body.album_id)
    order = (MediaAsset.captured_at.asc().nulls_last(), MediaAsset.created_at, MediaAsset.id)
    ids = list(db.scalars(q.order_by(*order).limit(settings.export_max_files_staff + 1)))
    if not ids:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, "There are no photos to download."
        )
    if len(ids) > settings.export_max_files_staff:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            f"That is more than {settings.export_max_files_staff} photos. Export one album at a time.",
        )
    size = (
        db.scalar(
            select(func.coalesce(func.sum(StorageObject.byte_size), 0)).where(
                StorageObject.asset_id.in_(ids),
                StorageObject.kind == ("original" if body.quality == "original" else "preview"),
            )
        )
        or 0
    )
    if size > settings.export_max_bytes_staff:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, exports.MSG_TOO_BIG)
    e = ExportJob(
        org_id=event.org_id,
        event_id=event.id,
        user_id=user.id,
        scope="event",
        quality=body.quality,
        asset_ids=[str(i) for i in ids],
        expires_at=datetime.now(UTC) + timedelta(hours=settings.export_ttl_hours),
    )
    db.add(e)
    db.flush()
    audit(
        db,
        "export.request",
        org_id=event.org_id,
        event_id=event.id,
        actor=user.id,
        object_type="export",
        object_id=e.id,
        quality=body.quality,
        photos=len(ids),
    )
    db.commit()
    db.refresh(e)
    return export_out(e, _base(event.id))


@router.get("", response_model=list[ExportOut])
def list_exports(event_id: uuid.UUID, user: CurrentUser, db: DbSession) -> list[ExportOut]:
    event = load_event(db, user, event_id, need="exports")
    rows = db.scalars(
        select(ExportJob)
        .where(
            ExportJob.event_id == event.id,
            ExportJob.user_id.is_not(None),
            ExportJob.state != "expired",
        )
        .order_by(ExportJob.created_at.desc())
    )
    return [export_out(e, _base(event.id)) for e in rows]


@router.get("/{export_id}", response_model=ExportOut)
def get_export(
    event_id: uuid.UUID, export_id: uuid.UUID, user: CurrentUser, db: DbSession
) -> ExportOut:
    event = load_event(db, user, event_id, need="exports")
    return export_out(_load(db, event.id, export_id), _base(event.id))


@router.get("/{export_id}/download")
def download_export(
    event_id: uuid.UUID, export_id: uuid.UUID, user: CurrentUser, db: DbSession, storage: Storage
):
    event = load_event(db, user, event_id, need="exports")
    e = _load(db, event.id, export_id)
    enforce(db, "guest.download", f"user:{user.id}")
    response = zip_response(storage, e, "event-photos.zip")
    audit(
        db,
        "export.download",
        org_id=event.org_id,
        event_id=event.id,
        actor=user.id,
        object_type="export",
        object_id=e.id,
        photos=e.file_count,
    )
    db.commit()
    return response


@router.delete("/{export_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_export(
    event_id: uuid.UUID, export_id: uuid.UUID, user: CurrentUser, db: DbSession, storage: Storage
) -> Response:
    event = load_event(db, user, event_id, need="exports")
    e = _load(db, event.id, export_id)
    leftovers = exports.expire(db, [e], user.id)
    db.commit()
    tombstones.run_and_commit(db, storage, leftovers)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
