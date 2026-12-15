"""The photographer dashboard (Phase 9): real numbers for the active workspace, nothing invented.
Counts follow the same visibility rule as the events list, so an assigned collaborator only ever sees
their own events. Metrics that belong to later phases (views, downloads, revenue) are not offered."""

from __future__ import annotations

import uuid
from datetime import date, datetime

from fastapi import APIRouter
from pydantic import BaseModel
from sqlalchemy import func, select

from app.api.events import EventOut, _enrich, visible_events
from app.deps import ActiveWorkspace, CurrentUser, DbSession
from app.models import (
    UPLOAD_ACTIVE_STATES,
    MediaAsset,
    UploadSession,
)

router = APIRouter(prefix="/api/dashboard", tags=["dashboard"])


class FailedAsset(BaseModel):
    id: uuid.UUID
    event_id: uuid.UUID
    event_name: str
    filename: str
    reason: str | None
    created_at: datetime


class Dashboard(BaseModel):
    events_total: int
    galleries_total: int = 0
    events_active: int
    events_archived: int
    events_published: int
    events_unpublished: int  # active, but no live guest link yet
    photos_total: int
    photos_ready: int
    photos_processing: int
    photos_failed: int
    photos_quarantined: int
    uploads_in_progress: int
    recent_events: list[EventOut]
    upcoming_events: list[EventOut]
    failed_assets: list[FailedAsset]


@router.get("", response_model=Dashboard)
def dashboard(user: CurrentUser, db: DbSession, active: ActiveWorkspace) -> Dashboard:
    rows = db.execute(visible_events(user, active)).all()
    everything = _enrich(db, [(e, r) for e, r in rows])
    events = [e for e in everything if e.kind == "event"]  # standalone galleries are counted apart
    galleries = [e for e in everything if e.kind == "gallery"]
    ids = [e.id for e in everything]
    by_status: dict[str, int] = {}
    uploading = 0
    failed: list[FailedAsset] = []
    if ids:
        by_status = dict(
            db.execute(
                select(MediaAsset.status, func.count())
                .where(MediaAsset.event_id.in_(ids), MediaAsset.deleted_at.is_(None))
                .group_by(MediaAsset.status)
            ).all()
        )
        uploading = (
            db.scalar(
                select(func.count())
                .select_from(UploadSession)
                .where(
                    UploadSession.event_id.in_(ids), UploadSession.state.in_(UPLOAD_ACTIVE_STATES)
                )
            )
            or 0
        )
        names = {e.id: e.name for e in everything}
        for a in db.scalars(
            select(MediaAsset)
            .where(
                MediaAsset.event_id.in_(ids),
                MediaAsset.status.in_(("failed", "quarantined")),
                MediaAsset.deleted_at.is_(None),
            )
            .order_by(MediaAsset.created_at.desc())
            .limit(5)
        ):
            failed.append(
                FailedAsset(
                    id=a.id,
                    event_id=a.event_id,
                    event_name=names.get(a.event_id, ""),
                    filename=a.original_filename or "photo",
                    reason=a.failure_reason,
                    created_at=a.created_at,
                )
            )
    today = date.today()
    live_active = [e for e in events if e.state == "active"]
    recent = sorted(everything, key=lambda e: e.last_activity_at or e.created_at, reverse=True)[:5]
    upcoming = sorted(
        (e for e in live_active if e.event_date and e.event_date >= today),
        key=lambda e: e.event_date,
    )[:5]
    return Dashboard(
        galleries_total=len(galleries),
        events_total=len(events),
        events_active=len(live_active),
        events_archived=len(events) - len(live_active),
        events_published=sum(1 for e in events if e.published),
        events_unpublished=sum(1 for e in live_active if not e.published),
        photos_total=sum(by_status.values()),
        photos_ready=by_status.get("ready", 0),
        photos_processing=by_status.get("uploaded", 0) + by_status.get("processing", 0),
        photos_failed=by_status.get("failed", 0),
        photos_quarantined=by_status.get("quarantined", 0),
        uploads_in_progress=uploading,
        recent_events=recent,
        upcoming_events=upcoming,
        failed_assets=failed,
    )
