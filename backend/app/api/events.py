from __future__ import annotations

import time
import uuid
from datetime import date, datetime
from typing import Annotated

from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel, Field, StringConstraints
from sqlalchemy import delete, func, select, update

from app import jobs
from app.audit import audit
from app.deps import OWNER_ONLY, WRITE_ROLES, CurrentUser, DbSession, load_event
from app.faces.registry import DEFAULT_EMBEDDER
from app.models import Event, FaceEmbedding, GuestMatch, MediaAsset, Membership, ProcessingJob

router = APIRouter(prefix="/api/events", tags=["events"])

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


class EventOut(BaseModel):
    id: uuid.UUID
    org_id: uuid.UUID
    name: str
    event_date: date | None
    state: str
    face_search_enabled: bool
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
        created_at=event.created_at,
        asset_count=asset_count,
    )


def _asset_count(db, event_id: uuid.UUID) -> int:
    return (
        db.scalar(
            select(func.count()).select_from(MediaAsset).where(MediaAsset.event_id == event_id)
        )
        or 0
    )


@router.post("", response_model=EventOut, status_code=status.HTTP_201_CREATED)
def create_event(body: EventIn, user: CurrentUser, db: DbSession) -> EventOut:
    q = select(Membership.org_id).where(
        Membership.user_id == user.id, Membership.role.in_(WRITE_ROLES)
    )
    if body.org_id:
        q = q.where(Membership.org_id == body.org_id)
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
def list_events(user: CurrentUser, db: DbSession) -> list[EventOut]:
    counts = (
        select(MediaAsset.event_id, func.count().label("n"))
        .group_by(MediaAsset.event_id)
        .subquery()
    )
    rows = db.execute(
        select(Event, func.coalesce(counts.c.n, 0))
        .join(Membership, Membership.org_id == Event.org_id)
        .outerjoin(counts, counts.c.event_id == Event.id)
        .where(Membership.user_id == user.id)
        .order_by(Event.created_at.desc())
    ).all()
    return [_out(e, n) for e, n in rows]


@router.get("/{event_id}", response_model=EventOut)
def get_event(event_id: uuid.UUID, user: CurrentUser, db: DbSession) -> EventOut:
    event = load_event(db, user, event_id)
    return _out(event, _asset_count(db, event.id))


@router.patch("/{event_id}", response_model=EventOut)
def update_event(
    event_id: uuid.UUID, body: EventPatch, user: CurrentUser, db: DbSession
) -> EventOut:
    changes = body.model_dump(exclude_unset=True)
    # Biometric switch is an owner decision; everything else any writer can edit.
    needs_owner = "face_search_enabled" in changes
    event = load_event(db, user, event_id, OWNER_ONLY if needs_owner else WRITE_ROLES)
    for field in ("name", "event_date", "state"):
        if field in changes and changes[field] is not None:
            setattr(event, field, changes[field].strip() if field == "name" else changes[field])
    if changes.get("face_search_enabled") is not None:
        _set_face_search(db, event, changes["face_search_enabled"], user.id)
    db.commit()
    return _out(event, _asset_count(db, event.id))


def _set_face_search(db, event: Event, enabled: bool, actor: uuid.UUID) -> None:
    if event.face_search_enabled == enabled:
        return
    # This UPDATE takes the event row lock, so it waits for any in-flight indexing transaction
    # (which holds a shared lock on this row) before the cleanup below runs.
    db.execute(update(Event).where(Event.id == event.id).values(face_search_enabled=enabled))
    event.face_search_enabled = enabled
    if enabled:
        generation = int(time.time())
        ready = db.scalars(
            select(MediaAsset).where(MediaAsset.event_id == event.id, MediaAsset.status == "ready")
        )
        for asset in ready:
            key = jobs.index_faces_key(asset.id, DEFAULT_EMBEDDER.key, generation)
            jobs.enqueue(db, jobs.INDEX_FACES, asset, key)
        action = "event.face_search_enabled"
    else:
        # Switching off removes every face vector of the event and cancels pending indexing.
        db.execute(delete(FaceEmbedding).where(FaceEmbedding.event_id == event.id))
        db.execute(delete(GuestMatch).where(GuestMatch.event_id == event.id))  # derived from it
        db.execute(
            update(MediaAsset)
            .where(MediaAsset.event_id == event.id)
            .values(faces_detected=None, faces_indexed=None, face_index_models=None)
        )
        db.execute(
            delete(ProcessingJob).where(
                ProcessingJob.event_id == event.id,
                ProcessingJob.kind == jobs.INDEX_FACES,
                ProcessingJob.state == "queued",
            )
        )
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
