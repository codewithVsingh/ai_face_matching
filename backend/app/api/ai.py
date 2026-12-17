"""The two AI helpers (Phase 9). Both return text for the photographer to review: nothing is saved or
created here. When the key is missing, the budget is used up or the provider fails, the same endpoint
returns a deterministic template instead, so the form always has something to offer."""

from __future__ import annotations

import uuid
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel, StringConstraints
from sqlalchemy import select

from app import ai, permissions
from app.audit import audit
from app.deps import ActiveWorkspace, CurrentUser, DbSession
from app.models import Event, Membership

router = APIRouter(prefix="/api/ai", tags=["ai"])

Short = Annotated[str, StringConstraints(max_length=400)]


class DescriptionIn(BaseModel):
    event_type: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=60)
    ]
    place: Short = ""
    style: Short = ""
    keywords: Short = ""
    tone: str = "warm"
    event_id: uuid.UUID | None = None
    draft_text: Annotated[str, StringConstraints(max_length=1500)] = ""
    mode: Literal["generate", "refine"] = "generate"


class AlbumsIn(BaseModel):
    event_type: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=60)
    ]
    style: Short = ""


class DescriptionOut(BaseModel):
    description: str
    source: str  # "ai" or "template"
    notice: str | None = None
    used_today: int | None = None
    limit_today: int | None = None
    remaining_today: int | None = None


class AlbumsOut(BaseModel):
    albums: list[str]
    source: str
    notice: str | None = None


def _org(db, user, active: uuid.UUID | None) -> uuid.UUID:
    q = select(Membership.org_id, Membership.role, Membership.permissions).where(
        Membership.user_id == user.id
    )
    if active:
        q = q.where(Membership.org_id == active)
    for oid, role, perms in db.execute(q.order_by(Membership.created_at)).all():
        if any(
            permissions.has_perm(role, perms, p)
            for p in ("events.create", "galleries.create", "event.edit", "albums.write")
        ):
            return oid
    raise HTTPException(status.HTTP_403_FORBIDDEN, "Your role does not allow this.")


def _event_in_org(db, event_id: uuid.UUID, org_id: uuid.UUID) -> Event:
    ev = db.scalar(select(Event).where(Event.id == event_id, Event.org_id == org_id))
    if ev is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Event not found.")
    return ev


def _safe(value: str, n: int, label: str) -> str:
    try:
        return ai.clean_input(value, n, label)
    except ai.UnsafeInput as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc


@router.get("/status")
def ai_status(
    user: CurrentUser,
    db: DbSession,
    active: ActiveWorkspace,
    event_id: uuid.UUID | None = None,
) -> dict:
    org_id = _org(db, user, active)
    out = ai.status_for(db, org_id)
    if event_id is not None:
        _event_in_org(db, event_id, org_id)
        used = ai.event_description_used_today(db, event_id)
        limit = ai.EVENT_DESC_DAILY_LIMIT
        out["event_desc_used_today"] = used
        out["event_desc_limit_today"] = limit
        out["event_desc_remaining_today"] = max(0, limit - used)
    return out


@router.post("/event-description", response_model=DescriptionOut)
def event_description(
    body: DescriptionIn, user: CurrentUser, db: DbSession, active: ActiveWorkspace
) -> DescriptionOut:
    org_id = _org(db, user, active)
    event = _event_in_org(db, body.event_id, org_id) if body.event_id is not None else None
    used_before = 0
    if event is not None:
        used_before = ai.event_description_used_today(db, event.id)
        if used_before >= ai.EVENT_DESC_DAILY_LIMIT:
            raise HTTPException(
                status.HTTP_429_TOO_MANY_REQUESTS,
                f"You have used all {ai.EVENT_DESC_DAILY_LIMIT} free description rewrites for this event today. Try again tomorrow.",
            )
    etype = _safe(body.event_type, 60, "The event type")
    draft = _safe(body.draft_text, 1500, "The description") if body.draft_text.strip() else ""
    text, source, reason = ai.describe_event(
        db,
        org_id,
        user.id,
        etype,
        place=_safe(body.place, 60, "The place"),
        style=_safe(body.style, 60, "The style"),
        keywords=_safe(body.keywords, 200, "The keywords"),
        tone=body.tone,
        draft_text=draft,
        mode=body.mode,
    )
    used_after: int | None = None
    limit_today: int | None = None
    remaining_today: int | None = None
    if event is not None:
        audit(
            db,
            "ai.event_description",
            org_id=org_id,
            event_id=event.id,
            actor=user.id,
            object_type="event",
            object_id=event.id,
            mode=body.mode,
        )
        db.commit()
        limit_today = ai.EVENT_DESC_DAILY_LIMIT
        used_after = used_before + 1
        remaining_today = max(0, limit_today - used_after)
    return DescriptionOut(
        description=text,
        source=source,
        notice=ai.REASON_TEXT.get(reason or "") if reason else None,
        used_today=used_after,
        limit_today=limit_today,
        remaining_today=remaining_today,
    )


@router.post("/album-suggestions", response_model=AlbumsOut)
def album_suggestions(
    body: AlbumsIn, user: CurrentUser, db: DbSession, active: ActiveWorkspace
) -> AlbumsOut:
    org_id = _org(db, user, active)
    albums, source, reason = ai.suggest_albums(
        db,
        org_id,
        user.id,
        _safe(body.event_type, 60, "The event type"),
        style=_safe(body.style, 60, "The style"),
    )
    return AlbumsOut(
        albums=albums, source=source, notice=ai.REASON_TEXT.get(reason or "") if reason else None
    )
