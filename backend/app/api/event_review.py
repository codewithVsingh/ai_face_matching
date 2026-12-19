"""Phase 22: the approval queue for new uploads (P11-8) and the saved QR poster design (P13-2).

Approval: with an event's `review_new_uploads` on, photos uploaded by collaborators and organisers wait
hidden. A member with `uploads.review` approves them (they show as normal) or rejects them (the trash,
where they can be restored). Guests never see a waiting photo: it is hidden like any hidden photo.

Poster design: the design the studio last used for the event's QR poster, saved so it is the same next
time. Strict values only; the background can only be one of the event's own photos."""

from __future__ import annotations

import re
import uuid
from datetime import UTC, datetime
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator
from sqlalchemy import func, select

from app import delivery, review
from app.api.assets import trash_one
from app.audit import audit
from app.deps import CurrentUser, DbSession, load_event
from app.models import AccessGrant, MediaAsset, User
from app.ratelimit import enforce

router = APIRouter(prefix="/api/events/{event_id}", tags=["review"])

MAX_PAGE = 60
MAX_ACT = 500
_COLOR = re.compile(r"^#[0-9a-fA-F]{6}$")


class ReviewItem(BaseModel):
    id: uuid.UUID
    filename: str
    thumb_url: str
    uploaded_by: str | None
    uploaded_at: datetime
    status: str


class ReviewState(BaseModel):
    enabled: bool
    pending: int
    items: list[ReviewItem]


def _who(name: str | None, label: str | None, grant_id: uuid.UUID | None) -> str | None:
    """A team member's name, or for a photo a guest added: the link it came through (never a person)."""
    if name is not None:
        return name
    if grant_id is None:
        return None
    return f"Guest upload ({label})" if label else "Guest upload"


@router.get("/review", response_model=ReviewState)
def review_state(event_id: uuid.UUID, user: CurrentUser, db: DbSession) -> ReviewState:
    event = load_event(db, user, event_id, need="uploads.review")
    rows = db.execute(
        select(MediaAsset, User.display_name, AccessGrant.label, AccessGrant.id)
        .outerjoin(User, User.id == MediaAsset.uploaded_by)
        .outerjoin(AccessGrant, AccessGrant.id == MediaAsset.source_grant_id)
        .where(
            MediaAsset.event_id == event.id,
            MediaAsset.review_state == "pending",
            MediaAsset.deleted_at.is_(None),
        )
        .order_by(MediaAsset.created_at, MediaAsset.id)
        .limit(MAX_PAGE)
    ).all()
    return ReviewState(
        enabled=event.review_new_uploads,
        pending=review.pending_count(db, event.id),
        items=[
            ReviewItem(
                id=a.id, filename=a.original_filename, thumb_url=f"/api/assets/{a.id}/thumb",
                uploaded_by=_who(name, label, grant_id), uploaded_at=a.created_at, status=a.status,
            )
            for a, name, label, grant_id in rows
        ],
    )


class ReviewAct(BaseModel):
    model_config = ConfigDict(extra="forbid")
    ids: list[uuid.UUID] | None = Field(default=None, max_length=MAX_ACT)
    all: bool = False


def _pending(db, event_id: uuid.UUID, body: ReviewAct) -> list[MediaAsset]:
    if not body.all and not body.ids:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Choose photos, or approve all.")
    q = select(MediaAsset).where(
        MediaAsset.event_id == event_id,
        MediaAsset.review_state == "pending",
        MediaAsset.deleted_at.is_(None),
    )
    if not body.all:
        q = q.where(MediaAsset.id.in_(body.ids or []))
    return list(db.scalars(q.order_by(MediaAsset.created_at).limit(MAX_ACT).with_for_update()))


@router.post("/review/approve")
def approve(event_id: uuid.UUID, body: ReviewAct, user: CurrentUser, db: DbSession) -> dict:
    event = load_event(db, user, event_id, need="uploads.review")
    enforce(db, "review.act", f"user:{user.id}")
    now = datetime.now(UTC)
    rows = _pending(db, event.id, body)
    scan: list[MediaAsset] = []
    for a in rows:
        a.review_state, a.reviewed_by, a.reviewed_at, a.hidden_at = "approved", user.id, now, None
        if review.needs_face_scan_after_approval(a) and a.status == "ready" and a.faces_indexed is None:
            scan.append(a)  # a guest's photo was not face-scanned while it waited
    if scan and event.face_search_enabled and event.state == "active":
        delivery.enqueue_scans(db, scan)
    if rows:
        audit(db, "asset.review_approved", org_id=event.org_id, event_id=event.id, actor=user.id,
              object_type="event", object_id=event.id, count=len(rows))
    db.commit()
    return {"approved": len(rows), "pending": review.pending_count(db, event.id)}


@router.post("/review/reject")
def reject(event_id: uuid.UUID, body: ReviewAct, user: CurrentUser, db: DbSession) -> dict:
    event = load_event(db, user, event_id, need="uploads.review")
    enforce(db, "review.act", f"user:{user.id}")
    now = datetime.now(UTC)
    rows = _pending(db, event.id, body)
    for a in rows:
        a.review_state, a.reviewed_by, a.reviewed_at = "rejected", user.id, now
        trash_one(db, a, user.id)  # it stays hidden if restored: a rejected photo never shows
    if rows:
        audit(db, "asset.review_rejected", org_id=event.org_id, event_id=event.id, actor=user.id,
              object_type="event", object_id=event.id, count=len(rows))
    db.commit()
    return {"rejected": len(rows), "pending": review.pending_count(db, event.id)}


# =========================================================================================
# QR poster design
# =========================================================================================
Template = Literal["photo", "focus", "color", "frame", "stripe", "minimal"]
Size = Literal["a4", "a5", "a6", "sticker", "story"]
PosterFont = Literal["system", "playfair", "cormorant", "oswald", "source_serif", "inter"]


class PosterDesign(BaseModel):
    model_config = ConfigDict(extra="forbid")
    template: Template = "photo"
    size: Size = "a4"
    headline: Annotated[str, StringConstraints(strip_whitespace=True, max_length=60)] = ""
    subline: Annotated[str, StringConstraints(strip_whitespace=True, max_length=100)] = ""
    accent: str | None = None
    font: PosterFont = "system"
    show_photo: bool = True
    show_studio: bool = True
    show_date: bool = True
    show_place: bool = True
    background_asset_id: uuid.UUID | None = None

    @field_validator("accent")
    @classmethod
    def _accent(cls, v: str | None) -> str | None:
        if v in (None, ""):
            return None
        if not _COLOR.match(v):
            raise ValueError("The colour must look like #1a2b3c")
        return v.lower()


@router.get("/poster-design")
def get_poster(event_id: uuid.UUID, user: CurrentUser, db: DbSession) -> dict:
    event = load_event(db, user, event_id, need="links.qr")
    return {"design": event.poster_design}


@router.put("/poster-design")
def put_poster(event_id: uuid.UUID, body: PosterDesign, user: CurrentUser, db: DbSession) -> dict:
    event = load_event(db, user, event_id, need="links.qr")
    enforce(db, "review.act", f"user:{user.id}")
    if body.background_asset_id is not None:
        ok = db.scalar(
            select(func.count()).where(
                MediaAsset.id == body.background_asset_id,
                MediaAsset.event_id == event.id,
                MediaAsset.status == "ready",
                MediaAsset.deleted_at.is_(None),
            )
        )
        if not ok:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT, "That photo is not one of this event's photos."
            )
    event.poster_design = body.model_dump(mode="json")
    audit(db, "event.poster_saved", org_id=event.org_id, event_id=event.id, actor=user.id,
          object_type="event", object_id=event.id, template=body.template, size=body.size)
    db.commit()
    return {"design": event.poster_design}
