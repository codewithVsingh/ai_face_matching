"""The photographer's AI Delivery control center (Phase 12): is face matching working for this event,
which photos need attention, and re-scan. Counts and photo ids only: no face vector, selfie or
guest identity is ever returned. Workspace writers only (the same rule as People)."""

from __future__ import annotations

import uuid
from typing import Annotated, Literal

from fastapi import APIRouter, Query, status
from fastapi.exceptions import HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select

from app import delivery
from app import rescan as auto_rescan
from app.audit import audit
from app.deps import CurrentUser, DbSession, load_event
from app.models import MediaAsset

router = APIRouter(prefix="/api/events/{event_id}/ai-delivery", tags=["ai-delivery"])

State = Literal["failed", "unscanned", "no_face", "no_usable", "partial", "excluded"]


class Readiness(BaseModel):
    verdict: Literal["archived", "off", "empty", "scanning", "attention", "ready"]
    text: str
    n: int


class GuestResults(BaseModel):
    searches: int
    searches_with_results: int
    searches_without_results: int
    consents_given: int
    consents_withdrawn: int
    enough_data: bool = False  # enough searches for a percentage to mean anything


class SummaryOut(BaseModel):
    enabled: bool
    event_state: str
    readiness: Readiness
    photos: int
    not_processed: int
    states: dict[str, int]
    faces: int
    models: str
    updating: int = 0  # photos scanned with earlier settings that are being scanned again (Phase 22)
    thresholds: dict[str, float | int]
    guests: GuestResults


class AttentionItem(BaseModel):
    asset_id: uuid.UUID
    original_filename: str
    thumb_url: str
    state: str
    reason: str
    faces_detected: int | None
    faces_indexed: int | None
    failure_code: str | None = None
    can_rescan: bool
    can_exclude: bool


class AttentionOut(BaseModel):
    total: int
    items: list[AttentionItem]


class RescanBody(BaseModel):
    scope: Literal["failed", "unscanned", "needs_attention", "all"] = "needs_attention"
    asset_ids: list[uuid.UUID] | None = Field(default=None, max_length=delivery.MAX_RESCAN)


class RescanOut(BaseModel):
    queued: int
    skipped_waiting: int
    skipped_excluded: int


def _models(db, event_id: uuid.UUID) -> str:
    row = db.scalar(
        select(MediaAsset.face_index_models)
        .where(MediaAsset.event_id == event_id, MediaAsset.face_index_models.is_not(None))
        .limit(1)
    )
    return row or ""


@router.get("", response_model=SummaryOut)
def summary(event_id: uuid.UUID, user: CurrentUser, db: DbSession) -> SummaryOut:
    event = load_event(db, user, event_id, need="ai.rescan")
    enabled = event.face_search_enabled and event.state == "active"
    c = delivery.counts(db, event.id) if enabled else dict.fromkeys(delivery.STATES, 0)
    pending = delivery.not_processed(db, event.id)
    faces = delivery.face_count(db, event.id) if enabled else 0
    return SummaryOut(
        enabled=enabled,
        event_state=event.state,
        readiness=Readiness(
            **delivery.readiness(event.face_search_enabled, event.state, c, pending, faces)
        ),
        photos=sum(c.values()),
        not_processed=pending,
        states=c,
        faces=faces,
        models=_models(db, event.id) if enabled else "",
        updating=auto_rescan.stale_count(db, event.id) if enabled else 0,
        thresholds=delivery.thresholds(),
        guests=GuestResults(**delivery.guest_results(db, event)),
    )


@router.get("/attention", response_model=AttentionOut)
def attention(
    event_id: uuid.UUID,
    user: CurrentUser,
    db: DbSession,
    state: Annotated[State | None, Query()] = None,
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=100)] = 48,
) -> AttentionOut:
    event = load_event(db, user, event_id, need="ai.rescan")
    if not (event.face_search_enabled and event.state == "active"):
        return AttentionOut(total=0, items=[])
    total = delivery.attention_count(db, event.id, state)
    rows = db.execute(delivery.attention_query(event.id, state).offset(offset).limit(limit)).all()
    errors = delivery.last_errors(db, [a.id for a, _ in rows])
    items = [
        AttentionItem(
            asset_id=a.id,
            original_filename=a.original_filename,
            thumb_url=f"/api/assets/{a.id}/thumb",
            state=st,
            reason=delivery.REASONS[st],
            faces_detected=a.faces_detected,
            faces_indexed=a.faces_indexed,
            failure_code=errors.get(a.id) if st == "failed" else None,
            can_rescan=st != "excluded",
            can_exclude=st != "excluded",
        )
        for a, st in rows
    ]
    return AttentionOut(total=total, items=items)


@router.post("/rescan", response_model=RescanOut, status_code=status.HTTP_202_ACCEPTED)
def rescan(event_id: uuid.UUID, body: RescanBody, user: CurrentUser, db: DbSession) -> RescanOut:
    event = load_event(db, user, event_id, need="ai.rescan")
    if event.state != "active":
        raise HTTPException(status.HTTP_409_CONFLICT, "This event is archived. Restore it first.")
    if not event.face_search_enabled:
        raise HTTPException(
            status.HTTP_409_CONFLICT, "Face matching is off for this event. Turn it on in Settings."
        )
    st = delivery.state_expr()
    q = select(MediaAsset, st).where(*delivery.ready_photos(event.id))
    if body.asset_ids is not None:
        q = q.where(MediaAsset.id.in_(body.asset_ids))
    elif body.scope == "failed":
        q = q.where(st == "failed")
    elif body.scope == "unscanned":
        q = q.where(st.in_(("unscanned", "failed")))
    elif body.scope == "needs_attention":
        q = q.where(st.in_(("failed", "unscanned", "no_usable", "partial")))
    rows = db.execute(q.limit(delivery.MAX_RESCAN + 1)).all()
    if len(rows) > delivery.MAX_RESCAN:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            {
                "code": "too_many",
                "message": f"That is more than {delivery.MAX_RESCAN} photos. Re-scan failed or unscanned photos first.",
            },
        )
    eligible = [a for a, s in rows if s not in ("excluded", "waiting")]
    n = delivery.enqueue_scans(db, eligible)
    out = RescanOut(
        queued=n,
        skipped_waiting=sum(1 for _, s in rows if s == "waiting"),
        skipped_excluded=sum(1 for _, s in rows if s == "excluded"),
    )
    audit(
        db,
        "event.ai.rescan",
        org_id=event.org_id,
        event_id=event.id,
        actor=user.id,
        object_type="event",
        object_id=event.id,
        scope=body.scope if body.asset_ids is None else "selected",
        queued=n,
    )
    db.commit()
    return out
