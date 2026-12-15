"""The two AI helpers (Phase 9). Both return text for the photographer to review: nothing is saved or
created here. When the key is missing, the budget is used up or the provider fails, the same endpoint
returns a deterministic template instead, so the form always has something to offer."""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel, StringConstraints
from sqlalchemy import select

from app import ai
from app.deps import WRITE_ROLES, ActiveWorkspace, CurrentUser, DbSession
from app.models import Membership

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


class AlbumsIn(BaseModel):
    event_type: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=60)
    ]
    style: Short = ""


class DescriptionOut(BaseModel):
    description: str
    source: str  # "ai" or "template"
    notice: str | None = None


class AlbumsOut(BaseModel):
    albums: list[str]
    source: str
    notice: str | None = None


def _org(db, user, active: uuid.UUID | None) -> uuid.UUID:
    q = select(Membership.org_id).where(
        Membership.user_id == user.id, Membership.role.in_(WRITE_ROLES)
    )
    if active:
        q = q.where(Membership.org_id == active)
    org_id = db.scalar(q.order_by(Membership.created_at).limit(1))
    if org_id is None:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Your role does not allow this.")
    return org_id


def _safe(value: str, n: int, label: str) -> str:
    try:
        return ai.clean_input(value, n, label)
    except ai.UnsafeInput as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc


@router.get("/status")
def ai_status(user: CurrentUser, db: DbSession, active: ActiveWorkspace) -> dict:
    return ai.status_for(db, _org(db, user, active))


@router.post("/event-description", response_model=DescriptionOut)
def event_description(
    body: DescriptionIn, user: CurrentUser, db: DbSession, active: ActiveWorkspace
) -> DescriptionOut:
    org_id = _org(db, user, active)
    etype = _safe(body.event_type, 60, "The event type")
    text, source, reason = ai.describe_event(
        db,
        org_id,
        user.id,
        etype,
        place=_safe(body.place, 60, "The place"),
        style=_safe(body.style, 60, "The style"),
        keywords=_safe(body.keywords, 200, "The keywords"),
        tone=body.tone,
    )
    return DescriptionOut(
        description=text, source=source, notice=ai.REASON_TEXT.get(reason or "") if reason else None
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
