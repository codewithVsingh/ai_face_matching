"""The photographer dashboard (Phase 9): real numbers for the active workspace, nothing invented.
Counts follow the same visibility rule as the events list, so an assigned collaborator only ever sees
their own events. Guest activity (Phase 18) is aggregate counts only; revenue is not offered."""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime, timedelta

from fastapi import APIRouter
from pydantic import BaseModel
from sqlalchemy import and_, func, or_, select

from app.api.events import EventOut, _enrich, visible_events
from app.deps import ActiveWorkspace, CurrentUser, DbSession
from app.models import (
    UPLOAD_ACTIVE_STATES,
    AuditEvent,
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


class GuestActivity(BaseModel):
    """What guests did in the last 30 days across the events the caller can see: totals only."""

    days: int
    visits: int
    searches: int
    downloads: int
    shares: int


class Dashboard(BaseModel):
    guest_activity: GuestActivity | None = None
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


ACTIVITY_DAYS = 30


def _guest_activity(db, event_ids: list[uuid.UUID]) -> GuestActivity:
    since = datetime.now(UTC) - timedelta(days=ACTIVITY_DAYS)
    rows = dict(
        db.execute(
            select(AuditEvent.action, func.count())
            .where(
                AuditEvent.event_id.in_(event_ids),
                AuditEvent.created_at >= since,
                AuditEvent.meta["preview"].astext.is_(None),
                or_(
                    and_(AuditEvent.action == "guest.enter", AuditEvent.decision == "allow"),
                    AuditEvent.action.in_(
                        ("guest.search", "guest.download", "guest.export.download", "guest.share")
                    ),
                ),
            )
            .group_by(AuditEvent.action)
        ).all()
    )
    return GuestActivity(
        days=ACTIVITY_DAYS,
        visits=int(rows.get("guest.enter", 0)),
        searches=int(rows.get("guest.search", 0)),
        downloads=int(rows.get("guest.download", 0)) + int(rows.get("guest.export.download", 0)),
        shares=int(rows.get("guest.share", 0)),
    )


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
    activity = _guest_activity(db, ids) if ids else None
    today = date.today()
    live_active = [e for e in events if e.state == "active"]
    recent = sorted(everything, key=lambda e: e.last_activity_at or e.created_at, reverse=True)[:5]
    upcoming = sorted(
        (e for e in live_active if e.event_date and e.event_date >= today),
        key=lambda e: e.event_date,
    )[:5]
    return Dashboard(
        guest_activity=activity,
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
