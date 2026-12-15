from __future__ import annotations

import logging
import time
import uuid
from datetime import date, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field, StringConstraints
from sqlalchemy import delete, func, select, update

from app import exports, jobs, tombstones, watermark
from app.audit import audit
from app.deps import OWNER_ONLY, WRITE_ROLES, ActiveWorkspace, CurrentUser, DbSession, load_event
from app.faces.registry import DEFAULT_EMBEDDER
from app.models import (
    UPLOAD_ACTIVE_STATES,
    Event,
    ExportJob,
    FaceEmbedding,
    GuestMatch,
    MediaAsset,
    Membership,
    ProcessingJob,
    StorageObject,
    UploadSession,
)
from app.storage import get_storage
from app.storage.base import StorageAdapter, StorageError, export_key
from app.storage.registry import resolve

log = logging.getLogger("afm.events")

router = APIRouter(prefix="/api/events", tags=["events"])
Storage = Annotated[StorageAdapter, Depends(get_storage)]

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]


class EventIn(BaseModel):
    name: Name
    event_date: date | None = None
    org_id: uuid.UUID | None = None  # defaults to the caller's first organization


class EventPatch(BaseModel):
    name: Name | None = None
    event_date: date | None = None
    state: str | None = Field(default=None, pattern="^(active|archived)$")
    face_search_enabled: bool | None = None
    # text stamped over the photos guests see (never over originals); null or blank = no watermark
    watermark_text: str | None = None


class EventDelete(BaseModel):
    confirm_name: str


class EventOut(BaseModel):
    id: uuid.UUID
    org_id: uuid.UUID
    name: str
    event_date: date | None
    state: str
    face_search_enabled: bool
    watermark_text: str | None = None
    created_at: datetime
    asset_count: int = 0


def _out(event: Event, asset_count: int = 0) -> EventOut:
    return EventOut(
        id=event.id,
        org_id=event.org_id,
        name=event.name,
        event_date=event.event_date,
        state=event.state,
        face_search_enabled=event.face_search_enabled,
        watermark_text=event.watermark_text,
        created_at=event.created_at,
        asset_count=asset_count,
    )


def _asset_count(db, event_id: uuid.UUID, *, include_trashed: bool = False) -> int:
    """Photos in the event. The number shown to the photographer excludes photos in the trash (they have
    their own count); the record kept when an event is deleted counts everything that was erased."""
    q = select(func.count()).select_from(MediaAsset).where(MediaAsset.event_id == event_id)
    if not include_trashed:
        q = q.where(MediaAsset.deleted_at.is_(None))
    return db.scalar(q) or 0


@router.post("", response_model=EventOut, status_code=status.HTTP_201_CREATED)
def create_event(
    body: EventIn, user: CurrentUser, db: DbSession, active: ActiveWorkspace
) -> EventOut:
    q = select(Membership.org_id).where(
        Membership.user_id == user.id, Membership.role.in_(WRITE_ROLES)
    )
    if body.org_id or active:  # an explicit org wins; else the workspace the portal is showing
        q = q.where(Membership.org_id == (body.org_id or active))
    org_id = db.scalar(q.order_by(Membership.created_at).limit(1))
    if org_id is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Organization not found")
    event = Event(
        name=body.name.strip(), event_date=body.event_date, org_id=org_id, created_by=user.id
    )
    db.add(event)
    db.flush()
    audit(
        db,
        "event.create",
        org_id=org_id,
        event_id=event.id,
        actor=user.id,
        object_type="event",
        object_id=event.id,
    )
    db.commit()
    return _out(event)


@router.get("", response_model=list[EventOut])
def list_events(user: CurrentUser, db: DbSession, active: ActiveWorkspace) -> list[EventOut]:
    counts = (
        select(MediaAsset.event_id, func.count().label("n"))
        .where(MediaAsset.deleted_at.is_(None))
        .group_by(MediaAsset.event_id)
        .subquery()
    )
    rows = (
        select(Event, func.coalesce(counts.c.n, 0))
        .join(Membership, Membership.org_id == Event.org_id)
        .outerjoin(counts, counts.c.event_id == Event.id)
        .where(Membership.user_id == user.id, Membership.role.in_(WRITE_ROLES))
        .order_by(Event.created_at.desc())
    )
    if active:
        rows = rows.where(Event.org_id == active)
    rows = db.execute(rows).all()
    return [_out(e, n) for e, n in rows]


@router.get("/{event_id}", response_model=EventOut)
def get_event(event_id: uuid.UUID, user: CurrentUser, db: DbSession) -> EventOut:
    event = load_event(db, user, event_id)
    return _out(event, _asset_count(db, event.id))


@router.patch("/{event_id}", response_model=EventOut)
def update_event(
    event_id: uuid.UUID, body: EventPatch, user: CurrentUser, db: DbSession, storage: Storage
) -> EventOut:
    changes = body.model_dump(exclude_unset=True)
    # Biometric switch is an owner decision; everything else any writer can edit.
    needs_owner = "face_search_enabled" in changes
    event = load_event(db, user, event_id, OWNER_ONLY if needs_owner else WRITE_ROLES)
    for field in ("name", "event_date"):
        if field in changes and changes[field] is not None:
            setattr(event, field, changes[field].strip() if field == "name" else changes[field])
    if "watermark_text" in changes:
        _set_watermark(db, event, changes["watermark_text"], user.id)
    leftovers: list[uuid.UUID] = []
    if changes.get("state") is not None:
        leftovers = _set_state(db, event, changes["state"], user.id)
    if changes.get("face_search_enabled") is not None:
        _set_face_search(db, event, changes["face_search_enabled"], user.id)
    db.commit()
    tombstones.run_and_commit(db, storage, leftovers)
    return _out(event, _asset_count(db, event.id))


def _set_watermark(db, event: Event, raw: str | None, actor: uuid.UUID) -> None:
    text = None
    if raw is not None and raw.strip():
        try:
            text = watermark.validate_text(raw)
        except ValueError as exc:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc
    if text == event.watermark_text:
        return
    event.watermark_text = text
    audit(
        db,
        "event.watermark_set" if text else "event.watermark_cleared",
        org_id=event.org_id,
        event_id=event.id,
        actor=actor,
        object_type="event",
        object_id=event.id,
    )


def _set_state(db, event: Event, new_state: str, actor: uuid.UUID) -> list[uuid.UUID]:
    """Archive or reopen an event. Returns tombstone ids whose files should be removed after commit.

    Archiving closes the event to guests AND deletes its face vectors: nothing biometric is kept
    for an event nobody is using. Reopening re-indexes (if face search is on), so it costs only
    time. Download ZIPs are removed too."""
    if event.state == new_state:
        return []
    # this UPDATE takes the event row lock first, so an in-flight indexing job finishes before the
    # cleanup below, and any job that starts later sees the new state and stores nothing
    db.execute(update(Event).where(Event.id == event.id).values(state=new_state))
    event.state = new_state
    leftovers: list[uuid.UUID] = []
    if new_state == "archived":
        _purge_face_data(db, event.id)
        leftovers = exports.expire_for_event(db, event, actor)
        action = "event.archive"
    else:
        if event.face_search_enabled:
            _enqueue_indexing(db, event)
        action = "event.unarchive"
    audit(
        db,
        action,
        org_id=event.org_id,
        event_id=event.id,
        actor=actor,
        object_type="event",
        object_id=event.id,
    )
    return leftovers


def _purge_face_data(db, event_id: uuid.UUID) -> None:
    """Every face vector of the event, what was matched from them, and the pending indexing."""
    db.execute(delete(FaceEmbedding).where(FaceEmbedding.event_id == event_id))
    db.execute(delete(GuestMatch).where(GuestMatch.event_id == event_id))  # derived from it
    db.execute(
        update(MediaAsset)
        .where(MediaAsset.event_id == event_id)
        .values(faces_detected=None, faces_indexed=None, face_index_models=None)
    )
    db.execute(
        delete(ProcessingJob).where(
            ProcessingJob.event_id == event_id,
            ProcessingJob.kind == jobs.INDEX_FACES,
            ProcessingJob.state == "queued",
        )
    )


def _enqueue_indexing(db, event: Event) -> None:
    generation = time.time_ns()  # a new generation key, so older "already done" jobs don't block
    ready = db.scalars(
        select(MediaAsset).where(
            MediaAsset.event_id == event.id,
            MediaAsset.status == "ready",
            MediaAsset.deleted_at.is_(None),
            MediaAsset.faces_excluded_at.is_(None),
        )
    )
    for asset in ready:
        key = jobs.index_faces_key(asset.id, DEFAULT_EMBEDDER.key, generation)
        jobs.enqueue(db, jobs.INDEX_FACES, asset, key)


def _set_face_search(db, event: Event, enabled: bool, actor: uuid.UUID) -> None:
    if event.face_search_enabled == enabled:
        return
    # This UPDATE takes the event row lock, so it waits for any in-flight indexing transaction
    # (which holds a shared lock on this row) before the cleanup below runs.
    db.execute(update(Event).where(Event.id == event.id).values(face_search_enabled=enabled))
    event.face_search_enabled = enabled
    if enabled:
        if event.state == "active":  # an archived event is indexed when it is reopened
            _enqueue_indexing(db, event)
        action = "event.face_search_enabled"
    else:
        # Switching off removes every face vector of the event and cancels pending indexing.
        _purge_face_data(db, event.id)
        action = "event.face_search_disabled"
    audit(
        db,
        action,
        org_id=event.org_id,
        event_id=event.id,
        actor=actor,
        object_type="event",
        object_id=event.id,
    )


@router.get("/{event_id}/processing")
def processing_status(event_id: uuid.UUID, user: CurrentUser, db: DbSession) -> dict:
    """Counts for the photographer dashboard: how far along is processing?"""
    event = load_event(db, user, event_id)
    assets = dict(
        db.execute(
            select(MediaAsset.status, func.count())
            .where(MediaAsset.event_id == event.id)
            .group_by(MediaAsset.status)
        ).all()
    )
    job_states = dict(
        db.execute(
            select(ProcessingJob.state, func.count())
            .where(ProcessingJob.event_id == event.id)
            .group_by(ProcessingJob.state)
        ).all()
    )
    faces = (
        db.scalar(
            select(func.count())
            .select_from(FaceEmbedding)
            .where(FaceEmbedding.event_id == event.id)
        )
        or 0
    )
    return {
        "assets": assets,
        "jobs": job_states,
        "faces_indexed": faces,
        "face_search_enabled": event.face_search_enabled,
    }


@router.post("/{event_id}/delete", status_code=status.HTTP_204_NO_CONTENT)
def delete_event(
    event_id: uuid.UUID, body: EventDelete, user: CurrentUser, db: DbSession, storage: Storage
) -> None:
    """Delete an event for good: photos, face data, links, guest data, download ZIPs.

    Owner only, only after the event was archived (so it is closed to guests and holds no face
    vectors), and only when the exact event name is typed. A tombstone (ids, counts, who, when -
    no photos, no names) stays behind and its stored files are removed with retries."""
    event = load_event(db, user, event_id, OWNER_ONLY)
    if event.state != "archived":
        raise HTTPException(status.HTTP_409_CONFLICT, "Archive the event before deleting it.")
    if body.confirm_name.strip() != event.name:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, "The name you typed does not match this event."
        )
    keys = [
        tombstones.entry(b, k)
        for b, k in db.execute(
            select(StorageObject.backend, StorageObject.key)
            .join(MediaAsset, MediaAsset.id == StorageObject.asset_id)
            .where(MediaAsset.event_id == event.id)
        )
    ]
    # download ZIPs: the key follows from the export id, so even one still being built is covered
    # (one being built has no recorded provider yet: cover the provider new files go to as well)
    for e in db.scalars(
        select(ExportJob).where(ExportJob.event_id == event.id, ExportJob.state != "expired")
    ):
        zip_key = export_key(e.org_id, e.event_id, e.id)
        keys.append(tombstones.entry(e.storage_backend, zip_key))
        if e.storage_backend is None:
            keys.append(tombstones.entry(storage.name, zip_key))
    # uploads still in flight: their staging objects (and any half-sent multipart upload) go too
    in_flight = db.execute(
        select(
            UploadSession.provider,
            UploadSession.bucket,
            UploadSession.staging_key,
            UploadSession.upload_id,
        ).where(UploadSession.event_id == event.id, UploadSession.state.in_(UPLOAD_ACTIVE_STATES))
    ).all()
    keys += [tombstones.entry(provider, key) for provider, _bucket, key, _uid in in_flight]
    asset_count = _asset_count(db, event.id, include_trashed=True)
    tombstone = tombstones.record(
        db,
        org_id=event.org_id,
        event_id=event.id,
        kind="event",
        subject_id=event.id,
        keys=keys,
        asset_count=asset_count,
        actor=user.id,
    )
    tombstone_id = tombstone.id
    audit(
        db,
        "event.delete",
        org_id=event.org_id,
        event_id=event.id,
        actor=user.id,
        object_type="event",
        object_id=event.id,
        assets=asset_count,
    )
    db.delete(event)  # cascades to albums, assets, links, guest sessions, matches, exports, jobs
    db.commit()
    for provider, bucket, key, upload_id in in_flight:
        if upload_id:  # a half-sent multipart upload is invisible to delete(): abort it explicitly
            try:
                resolve(storage, provider, bucket).abort_multipart(key, upload_id)
            except StorageError:
                log.warning("could not abort an upload of a deleted event; the sweep will")
    tombstones.run_and_commit(db, storage, [tombstone_id])
