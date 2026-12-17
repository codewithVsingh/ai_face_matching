"""Event highlights (Phase 11): the photographer's deliberate, ordered selection for the guest portal.

Choosing and ordering highlights is a publication decision, so it is for workspace writers (owner,
admin, photographer) only. Nothing is added automatically (not favourites, not recent uploads), and
the guest side re-checks every photo against the normal visibility rule, so a highlight that is
hidden, trashed or out of a link's scope simply is not shown."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import delete, func, select

from app.audit import audit
from app.deps import CurrentUser, DbSession, load_event
from app.guest_view import MAX_HIGHLIGHTS
from app.models import EventHighlight, MediaAsset

router = APIRouter(prefix="/api/events/{event_id}/highlights", tags=["highlights"])


class HighlightItem(BaseModel):
    asset_id: uuid.UUID
    position: int
    thumb_url: str
    original_filename: str  # the photographer's own view; guests never get file names
    visible_to_guests: bool
    reason: str | None  # why guests cannot see it right now


class HighlightList(BaseModel):
    items: list[HighlightItem]
    max: int = MAX_HIGHLIGHTS


class IdsIn(BaseModel):
    asset_ids: list[uuid.UUID] = Field(min_length=1, max_length=MAX_HIGHLIGHTS)


class AddOut(BaseModel):
    added: int
    skipped: list[dict]
    total: int


def _reason(a: MediaAsset) -> str | None:
    if a.deleted_at is not None:
        return "In the trash"
    if a.hidden_at is not None:
        return "Hidden from guests"
    if a.status != "ready":
        return "Not processed yet" if a.status in ("uploaded", "processing") else "Not available"
    return None


def _listing(db, event_id: uuid.UUID) -> HighlightList:
    rows = db.execute(
        select(EventHighlight, MediaAsset)
        .join(MediaAsset, MediaAsset.id == EventHighlight.asset_id)
        .where(EventHighlight.event_id == event_id)
        .order_by(EventHighlight.position, EventHighlight.created_at)
    ).all()
    items = []
    for h, a in rows:
        why = _reason(a)
        items.append(
            HighlightItem(
                asset_id=a.id,
                position=h.position,
                thumb_url=f"/api/assets/{a.id}/thumb",
                original_filename=a.original_filename,
                visible_to_guests=why is None,
                reason=why,
            )
        )
    return HighlightList(items=items)


@router.get("", response_model=HighlightList)
def list_highlights(event_id: uuid.UUID, user: CurrentUser, db: DbSession) -> HighlightList:
    event = load_event(db, user, event_id, need="assets.read")
    return _listing(db, event.id)


@router.post("", response_model=AddOut)
def add_highlights(event_id: uuid.UUID, body: IdsIn, user: CurrentUser, db: DbSession) -> AddOut:
    """Append photos to the end of the highlights. Only ready, visible photos of this event."""
    event = load_event(db, user, event_id, need="assets.visibility")
    existing = set(
        db.scalars(select(EventHighlight.asset_id).where(EventHighlight.event_id == event.id))
    )
    wanted = list(dict.fromkeys(body.asset_ids))
    found = {
        a.id: a
        for a in db.scalars(
            select(MediaAsset).where(MediaAsset.event_id == event.id, MediaAsset.id.in_(wanted))
        )
    }
    nxt = (
        db.scalar(
            select(func.max(EventHighlight.position)).where(EventHighlight.event_id == event.id)
        )
        or 0
    ) + 1
    added, skipped = 0, []
    for aid in wanted:
        a = found.get(aid)
        if a is None:
            skipped.append({"id": str(aid), "reason": "Photo not found"})
        elif aid in existing:
            skipped.append({"id": str(aid), "reason": "Already a highlight"})
        elif _reason(a) is not None:
            skipped.append({"id": str(aid), "reason": _reason(a)})
        elif len(existing) + added >= MAX_HIGHLIGHTS:
            skipped.append({"id": str(aid), "reason": f"At most {MAX_HIGHLIGHTS} highlights"})
        else:
            db.add(
                EventHighlight(
                    org_id=event.org_id,
                    event_id=event.id,
                    asset_id=aid,
                    position=nxt,
                    created_by=user.id,
                )
            )
            nxt += 1
            added += 1
    if added:
        audit(
            db,
            "event.highlights.add",
            org_id=event.org_id,
            event_id=event.id,
            actor=user.id,
            count=added,
        )
    db.commit()
    return AddOut(added=added, skipped=skipped, total=len(existing) + added)


@router.post("/remove", response_model=HighlightList)
def remove_highlights(
    event_id: uuid.UUID, body: IdsIn, user: CurrentUser, db: DbSession
) -> HighlightList:
    event = load_event(db, user, event_id, need="assets.visibility")
    res = db.execute(
        delete(EventHighlight).where(
            EventHighlight.event_id == event.id, EventHighlight.asset_id.in_(set(body.asset_ids))
        )
    )
    if res.rowcount:
        audit(
            db,
            "event.highlights.remove",
            org_id=event.org_id,
            event_id=event.id,
            actor=user.id,
            count=res.rowcount,
        )
    db.commit()
    return _listing(db, event.id)


@router.put("/order", response_model=HighlightList)
def reorder_highlights(
    event_id: uuid.UUID, body: IdsIn, user: CurrentUser, db: DbSession
) -> HighlightList:
    """Set the order: `asset_ids` must be exactly the current highlights, in the new order."""
    event = load_event(db, user, event_id, need="assets.visibility")
    rows = {
        h.asset_id: h
        for h in db.scalars(select(EventHighlight).where(EventHighlight.event_id == event.id))
    }
    ids = list(dict.fromkeys(body.asset_ids))
    if set(ids) != set(rows):
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "The list changed in the meantime. Reload and try again.",
        )
    for i, aid in enumerate(ids, start=1):
        rows[aid].position = i
    db.commit()
    return _listing(db, event.id)
