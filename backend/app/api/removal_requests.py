"""The photographer's inbox of guest photo-removal requests (Phase 14, P11-1).

Guests are anonymous here: the inbox shows the photo, how many guests asked, and the (optional,
short) reasons they typed. Acting uses the same hide / trash code as everywhere else, with the same
permission, and every decision is audited."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Literal

from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel, ConfigDict
from sqlalchemy import func, select, update

from app.api import assets as asset_api
from app.audit import audit
from app.deps import CurrentUser, DbSession, load_event
from app.models import MediaAsset, PhotoRemovalRequest

router = APIRouter(prefix="/api/events/{event_id}/removal-requests", tags=["removal-requests"])


class RemovalGroupOut(BaseModel):
    asset_id: uuid.UUID
    filename: str
    thumb_url: str
    preview_url: str
    photo: Literal["visible", "hidden", "trashed"]  # what the photo is like right now
    state: str  # open | hidden | trashed | dismissed
    requests: int
    reasons: list[str]  # distinct, newest first, at most five
    first_at: datetime
    last_at: datetime


class RemovalPage(BaseModel):
    open: int  # open requests (photos), whatever the filter
    items: list[RemovalGroupOut]


class ResolveIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action: Literal["hide", "trash", "dismiss"]


def _photo_state(a: MediaAsset) -> str:
    if a.deleted_at is not None:
        return "trashed"
    return "hidden" if a.hidden_at is not None else "visible"


@router.get("", response_model=RemovalPage)
def list_requests(
    event_id: uuid.UUID,
    user: CurrentUser,
    db: DbSession,
    state: Literal["open", "resolved"] = "open",
) -> RemovalPage:
    event = load_event(db, user, event_id, need="assets.read")
    open_n = db.scalar(
        select(func.count(func.distinct(PhotoRemovalRequest.asset_id))).where(
            PhotoRemovalRequest.event_id == event.id, PhotoRemovalRequest.state == "open"
        )
    )
    cond = (
        PhotoRemovalRequest.state == "open"
        if state == "open"
        else PhotoRemovalRequest.state != "open"
    )
    rows = db.execute(
        select(PhotoRemovalRequest, MediaAsset)
        .join(
            MediaAsset,
            (MediaAsset.id == PhotoRemovalRequest.asset_id)
            & (MediaAsset.event_id == PhotoRemovalRequest.event_id),
        )
        .where(PhotoRemovalRequest.event_id == event.id, cond)
        .order_by(PhotoRemovalRequest.created_at.desc())
        .limit(500)
    ).all()
    groups: dict[tuple[uuid.UUID, str], RemovalGroupOut] = {}
    for req, asset in rows:  # newest first
        key = (asset.id, req.state)
        g = groups.get(key)
        if g is None:
            g = groups[key] = RemovalGroupOut(
                asset_id=asset.id,
                filename=asset.original_filename,
                thumb_url=f"/api/assets/{asset.id}/thumb",
                preview_url=f"/api/assets/{asset.id}/preview",
                photo=_photo_state(asset),  # type: ignore[arg-type]
                state=req.state,
                requests=0,
                reasons=[],
                first_at=req.created_at,
                last_at=req.created_at,
            )
        g.requests += 1
        g.first_at = min(g.first_at, req.created_at)
        if req.reason and req.reason not in g.reasons and len(g.reasons) < 5:
            g.reasons.append(req.reason)
    return RemovalPage(open=int(open_n or 0), items=list(groups.values()))


@router.post("/{asset_id}/resolve", response_model=RemovalPage)
def resolve(
    event_id: uuid.UUID, asset_id: uuid.UUID, body: ResolveIn, user: CurrentUser, db: DbSession
) -> RemovalPage:
    event = load_event(db, user, event_id, need="assets.visibility")
    asset = db.execute(
        select(MediaAsset)
        .where(MediaAsset.id == asset_id, MediaAsset.event_id == event.id)
        .with_for_update()
    ).scalar_one_or_none()
    open_ids = list(
        db.scalars(
            select(PhotoRemovalRequest.id).where(
                PhotoRemovalRequest.event_id == event.id,
                PhotoRemovalRequest.asset_id == asset_id,
                PhotoRemovalRequest.state == "open",
            )
        )
    )
    if asset is None or not open_ids:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No open request for this photo")
    if body.action == "hide":
        asset_api.set_hidden(db, asset, True, user.id)
        new_state = "hidden"
    elif body.action == "trash":
        asset_api.trash_one(db, asset, user.id)
        new_state = "trashed"
    else:
        new_state = "dismissed"
    db.execute(
        update(PhotoRemovalRequest)
        .where(PhotoRemovalRequest.id.in_(open_ids))
        .values(state=new_state, resolved_at=datetime.now(UTC), resolved_by=user.id)
    )
    audit(
        db,
        "guest.removal_resolved",
        org_id=event.org_id,
        event_id=event.id,
        actor=user.id,
        object_type="asset",
        object_id=asset_id,
        outcome=body.action,
        requests=len(open_ids),
    )
    db.commit()
    return list_requests(event_id, user, db, "open")
