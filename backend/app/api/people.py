"""The photographer's "People" tools: see who appears, and honour a request to remove someone.

Photographer-mediated on purpose: a guest cannot (and need not) identify themselves to the system;
they ask the photographer, who finds the person here and removes their face data in one step.
Groups are computed on the fly from the event's face vectors (nothing stored) and are suggestions.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Annotated

import numpy as np
from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from pydantic import BaseModel, Field
from sqlalchemy import delete, func, select, update

from app import people
from app.audit import audit
from app.config import get_settings
from app.deps import CurrentUser, DbSession, load_event
from app.models import (
    FaceEmbedding,
    FaceSuppression,
    GuestMatch,
    MediaAsset,
    StorageObject,
)
from app.storage import get_storage
from app.storage.base import StorageAdapter
from app.storage.registry import resolve_obj

router = APIRouter(prefix="/api/events/{event_id}", tags=["people"])
Storage = Annotated[StorageAdapter, Depends(get_storage)]

MAX_FACES_PER_REQUEST = 2000
MAX_FACES_LISTED_PER_PERSON = 2000


class FaceRef(BaseModel):
    id: int
    asset_id: uuid.UUID


class PersonOut(BaseModel):
    face_count: int
    photo_count: int
    faces: list[FaceRef]  # best-detected first; capped (see `truncated`)
    truncated: bool = False


class PeopleOut(BaseModel):
    threshold: float
    faces: int  # faces grouped
    people: int  # groups, including those seen once
    seen_once: int  # faces whose group has only that one face
    offset: int
    limit: int
    items: list[PersonOut]


class FaceIds(BaseModel):
    face_ids: list[int] = Field(min_length=1, max_length=MAX_FACES_PER_REQUEST)


@router.get("/people", response_model=PeopleOut)
def list_people(
    event_id: uuid.UUID,
    user: CurrentUser,
    db: DbSession,
    min_faces: Annotated[int, Query(ge=1, le=100)] = 2,
    limit: Annotated[int, Query(ge=1, le=50)] = 24,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> PeopleOut:
    event = load_event(db, user, event_id, need="ai.rescan")
    threshold = get_settings().people_threshold
    # one model at a time: after a model change an event can briefly hold two kinds of vectors
    embedder = db.scalar(
        select(FaceEmbedding.embedder_key)
        .where(FaceEmbedding.event_id == event.id)
        .group_by(FaceEmbedding.embedder_key)
        .order_by(func.count().desc())
        .limit(1)
    )
    rows = (
        db.execute(
            select(
                FaceEmbedding.id,
                FaceEmbedding.asset_id,
                FaceEmbedding.det_score,
                FaceEmbedding.embedding,
            )
            .where(FaceEmbedding.event_id == event.id, FaceEmbedding.embedder_key == embedder)
            .order_by(FaceEmbedding.id)
        ).all()
        if embedder
        else []
    )
    if not rows:
        return PeopleOut(
            threshold=threshold,
            faces=0,
            people=0,
            seen_once=0,
            offset=offset,
            limit=limit,
            items=[],
        )
    vectors = np.asarray([r.embedding for r in rows], dtype=np.float32)
    score = np.asarray([r.det_score for r in rows], dtype=np.float32)
    labels = people.cluster_faces(vectors, threshold, score)
    sizes = np.bincount(labels)
    groups = [i for i in range(len(sizes)) if sizes[i] >= min_faces]  # already biggest first
    members: dict[int, list[int]] = {g: [] for g in groups[offset : offset + limit]}
    for idx in np.argsort(-score, kind="stable"):
        g = int(labels[idx])
        if g in members:
            members[g].append(int(idx))
    items = []
    for g, idxs in members.items():
        refs = [FaceRef(id=rows[i].id, asset_id=rows[i].asset_id) for i in idxs]
        items.append(
            PersonOut(
                face_count=len(idxs),
                photo_count=len({rows[i].asset_id for i in idxs}),
                faces=refs[:MAX_FACES_LISTED_PER_PERSON],
                truncated=len(refs) > MAX_FACES_LISTED_PER_PERSON,
            )
        )
    return PeopleOut(
        threshold=threshold,
        faces=len(rows),
        people=len(sizes),
        seen_once=int((sizes == 1).sum()),
        offset=offset,
        limit=limit,
        items=items,
    )


@router.get("/faces/{face_id}/crop")
def face_crop(
    event_id: uuid.UUID,
    face_id: int,
    user: CurrentUser,
    db: DbSession,
    storage: Storage,
    size: Annotated[int, Query(ge=32, le=256)] = 128,
) -> Response:
    """A small picture of one detected face, so the photographer can tell people apart."""
    event = load_event(db, user, event_id, need="ai.rescan")
    face = db.scalar(
        select(FaceEmbedding).where(FaceEmbedding.id == face_id, FaceEmbedding.event_id == event.id)
    )
    asset = db.get(MediaAsset, face.asset_id) if face else None
    preview = (
        db.scalar(
            select(StorageObject).where(
                StorageObject.asset_id == asset.id, StorageObject.kind == "preview"
            )
        )
        if asset
        else None
    )
    if face is None or asset is None or preview is None or not asset.width:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Face not found")
    store = resolve_obj(storage, preview)
    if not store.exists(preview.key):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Face not found")
    data = people.face_crop(
        store.read_bytes(preview.key),
        asset.width,
        (face.box_x, face.box_y, face.box_w, face.box_h),
        size,
    )
    return Response(
        content=data,
        media_type="image/jpeg",
        headers={"Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"},
    )


def _lock_and_load(db, event_id: uuid.UUID, face_ids: list[int]) -> list[FaceEmbedding]:
    """The event's faces among `face_ids`, read AFTER taking their photos' row locks.

    Locking first waits for an indexing job already working on one of these photos, so the removal
    below sees (and removes) whatever that job writes."""
    asset_ids = list(
        db.scalars(
            select(FaceEmbedding.asset_id)
            .where(FaceEmbedding.event_id == event_id, FaceEmbedding.id.in_(face_ids))
            .distinct()
        )
    )
    if not asset_ids:
        return []
    db.execute(
        select(MediaAsset.id)
        .where(MediaAsset.id.in_(sorted(asset_ids)))
        .order_by(MediaAsset.id)
        .with_for_update()
    ).all()
    return list(
        db.scalars(
            select(FaceEmbedding).where(
                FaceEmbedding.event_id == event_id, FaceEmbedding.id.in_(face_ids)
            )
        )
    )


@router.post("/people/remove")
def remove_faces(event_id: uuid.UUID, body: FaceIds, user: CurrentUser, db: DbSession) -> dict:
    """Delete these faces' vectors for good, and remember WHERE they were (a plain rectangle on a
    photo - no vector, nothing that could identify anyone) so a later re-index skips them. The
    photos stay visible: this is about face data, not about hiding photos."""
    event = load_event(db, user, event_id, need="ai.rescan")
    faces = _lock_and_load(db, event.id, body.face_ids)
    asset_ids = {f.asset_id for f in faces}
    for f in faces:
        db.add(
            FaceSuppression(
                org_id=event.org_id,
                event_id=event.id,
                asset_id=f.asset_id,
                box_x=f.box_x,
                box_y=f.box_y,
                box_w=f.box_w,
                box_h=f.box_h,
                created_by=user.id,
            )
        )
    db.execute(delete(FaceEmbedding).where(FaceEmbedding.id.in_([f.id for f in faces])))
    if asset_ids:
        left = (
            select(func.count())
            .select_from(FaceEmbedding)
            .where(FaceEmbedding.asset_id == MediaAsset.id)
            .scalar_subquery()
        )
        db.execute(
            update(MediaAsset).where(MediaAsset.id.in_(asset_ids)).values(faces_indexed=left)
        )
        # what guests were matched to is derived from those vectors
        db.execute(
            delete(GuestMatch).where(
                GuestMatch.event_id == event.id, GuestMatch.asset_id.in_(asset_ids)
            )
        )
    audit(
        db,
        "people.remove",
        org_id=event.org_id,
        event_id=event.id,
        actor=user.id,
        object_type="event",
        object_id=event.id,
        faces=len(faces),
        photos=len(asset_ids),
    )
    db.commit()
    return {"faces_removed": len(faces), "photos_affected": len(asset_ids)}


@router.post("/people/hide")
def hide_photos_of(event_id: uuid.UUID, body: FaceIds, user: CurrentUser, db: DbSession) -> dict:
    """Hide every photo these faces appear in from guests (they stay in the photographer's
    library). Face data is left alone: use `remove` for that."""
    event = load_event(db, user, event_id, need="ai.rescan")
    asset_ids = set(
        db.scalars(
            select(FaceEmbedding.asset_id).where(
                FaceEmbedding.event_id == event.id, FaceEmbedding.id.in_(body.face_ids)
            )
        )
    )
    hidden = 0
    if asset_ids:
        hidden = db.execute(
            update(MediaAsset)
            .where(
                MediaAsset.id.in_(asset_ids),
                MediaAsset.event_id == event.id,
                MediaAsset.hidden_at.is_(None),
            )
            .values(hidden_at=datetime.now(UTC))
        ).rowcount
        db.execute(
            delete(GuestMatch).where(
                GuestMatch.event_id == event.id, GuestMatch.asset_id.in_(asset_ids)
            )
        )
    audit(
        db,
        "people.hide",
        org_id=event.org_id,
        event_id=event.id,
        actor=user.id,
        object_type="event",
        object_id=event.id,
        photos=hidden,
    )
    db.commit()
    return {"photos_hidden": hidden}
