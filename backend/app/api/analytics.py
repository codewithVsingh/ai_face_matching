"""Phase 18: the studio's analytics, the read-only report link and the operations switch.

Numbers are aggregates (see `app.analytics`). `analytics.view` lets an assigned collaborator or
organizer see them; the report link, the live operations panel and "pause guest access" need
`analytics.manage` (owner, admin and photographer). The public report page (`/api/report/{token}`)
needs no login and shows engagement totals only - never a link, a photographer, a name or a file."""

from __future__ import annotations

import csv
import io
import re
import uuid
from datetime import UTC, date, datetime
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, Request, Response, status
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import select

from app import analytics, mailtokens
from app.audit import audit
from app.billing import entitlements
from app.closed import workspace_closed
from app.deps import CurrentUser, DbSession, load_event, load_membership
from app.models import Event, EventReportLink, Organization
from app.proofing_export import neutralise
from app.ratelimit import client_ip, enforce

router = APIRouter(prefix="/api", tags=["analytics"])
public_router = APIRouter(prefix="/api/report", tags=["report-public"])

FromQ = Annotated[date | None, Query(alias="from")]
ToQ = Annotated[date | None, Query(alias="to")]


def _window(db, event: Event, first, last, tz, grain) -> analytics.Window:
    return analytics.make_window(
        first, last, tz, grain, default_tz=analytics.workspace_zone(db, event.org_id)
    )


def _audit(db, event: Event, user, action: str, **meta) -> None:
    audit(
        db,
        action,
        org_id=event.org_id,
        event_id=event.id,
        actor=user.id,
        object_type="event",
        object_id=event.id,
        **meta,
    )


# ---- the numbers -------------------------------------------------------------------------------------
@router.get("/events/{event_id}/analytics", response_model=analytics.Analytics)
def get_analytics(
    event_id: uuid.UUID,
    user: CurrentUser,
    db: DbSession,
    first: FromQ = None,
    last: ToQ = None,
    tz: str | None = None,
    grain: str | None = None,
) -> analytics.Analytics:
    event = load_event(db, user, event_id, need="analytics.view")
    entitlements.require_feature(db, db.get(Organization, event.org_id), "analytics_basic")
    enforce(db, "analytics.read", f"user:{user.id}")
    return analytics.build(db, event, _window(db, event, first, last, tz, grain))


@router.get("/events/{event_id}/analytics/export.csv")
def export_analytics(
    event_id: uuid.UUID,
    user: CurrentUser,
    db: DbSession,
    first: FromQ = None,
    last: ToQ = None,
    tz: str | None = None,
    grain: str | None = None,
) -> Response:
    """The same numbers as a file, built now and never stored. Every text cell is made safe to open in
    a spreadsheet (a link label that starts with '=' is shown as text, not run)."""
    event = load_event(db, user, event_id, need="analytics.view")
    entitlements.require_feature(db, db.get(Organization, event.org_id), "analytics_full")
    enforce(db, "analytics.read", f"user:{user.id}")
    data = analytics.build(db, event, _window(db, event, first, last, tz, grain))
    out = io.StringIO(newline="")
    w = csv.writer(out, lineterminator="\r\n")
    w.writerow(["section", "period", "metric", "value"])
    rows = analytics.csv_rows(event, data)
    for row in rows:
        w.writerow([neutralise(c) for c in row])
    slug = re.sub(r"[^a-z0-9]+", "-", event.name.lower()).strip("-")[:40] or "event"
    _audit(db, event, user, "analytics.export", rows=len(rows))
    db.commit()
    return Response(
        content=b"\xef\xbb\xbf" + out.getvalue().encode("utf-8"),
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="{slug}-analytics.csv"',
            "Cache-Control": "no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.get("/workspaces/{org_id}/analytics", response_model=analytics.WorkspaceAnalytics)
def get_workspace_analytics(
    org_id: uuid.UUID,
    user: CurrentUser,
    db: DbSession,
    first: FromQ = None,
    last: ToQ = None,
    tz: str | None = None,
) -> analytics.WorkspaceAnalytics:
    """All events of the workspace together."""
    load_membership(db, user, org_id, perm="analytics.manage")
    entitlements.require_feature(db, db.get(Organization, org_id), "analytics_full")
    enforce(db, "analytics.read", f"user:{user.id}")
    w = analytics.make_window(
        first, last, tz, "day", default_tz=analytics.workspace_zone(db, org_id)
    )
    return analytics.workspace(db, org_id, w)


# ---- operations ---------------------------------------------------------------------------------------
class PauseIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    note: str | None = Field(default=None, max_length=200)

    @field_validator("note")
    @classmethod
    def _plain(cls, v: str | None) -> str | None:
        v = " ".join((v or "").split())  # one line of plain text: it is shown to guests as text
        return v or None


@router.get("/events/{event_id}/operations", response_model=analytics.Operations)
def get_operations(event_id: uuid.UUID, user: CurrentUser, db: DbSession) -> analytics.Operations:
    event = load_event(db, user, event_id, need="analytics.manage")
    enforce(db, "analytics.live", f"user:{user.id}")
    return analytics.operations(db, event)


@router.post("/events/{event_id}/operations/pause", response_model=analytics.Operations)
def pause_guests(
    event_id: uuid.UUID, body: PauseIn, user: CurrentUser, db: DbSession
) -> analytics.Operations:
    """Stop guests getting in or browsing, reversibly. Staff previews keep working."""
    event = load_event(db, user, event_id, need="analytics.manage")
    if event.guest_paused_at is None:
        event.guest_paused_at = datetime.now(UTC)
    event.guest_pause_note = body.note
    _audit(db, event, user, "event.guest_pause", has_note=body.note is not None)
    db.commit()
    return analytics.operations(db, event)


@router.post("/events/{event_id}/operations/resume", response_model=analytics.Operations)
def resume_guests(event_id: uuid.UUID, user: CurrentUser, db: DbSession) -> analytics.Operations:
    event = load_event(db, user, event_id, need="analytics.manage")
    if event.guest_paused_at is not None:
        event.guest_paused_at = None
        event.guest_pause_note = None
        _audit(db, event, user, "event.guest_resume")
        db.commit()
    return analytics.operations(db, event)


# ---- the report link -------------------------------------------------------------------------------------
class ReportLinkOut(BaseModel):
    enabled: bool
    path: str | None


def link_path(link: EventReportLink) -> str:
    return f"/r/{mailtokens.sign('report', link.event_id, str(link.link_version))}"


def _link_out(link: EventReportLink | None) -> ReportLinkOut:
    if link is None or not link.enabled:
        return ReportLinkOut(enabled=False, path=None)
    return ReportLinkOut(enabled=True, path=link_path(link))


@router.get("/events/{event_id}/report-link", response_model=ReportLinkOut)
def get_report_link(event_id: uuid.UUID, user: CurrentUser, db: DbSession) -> ReportLinkOut:
    event = load_event(db, user, event_id, need="analytics.manage")
    return _link_out(db.get(EventReportLink, event.id))


@router.post("/events/{event_id}/report-link", response_model=ReportLinkOut)
def make_report_link(
    event_id: uuid.UUID, user: CurrentUser, db: DbSession, replace: bool = False
) -> ReportLinkOut:
    """Turn the read-only report link on, or (`replace=true`) make a new one: the old address stops
    working at once."""
    event = load_event(db, user, event_id, need="analytics.manage")
    entitlements.require_feature(db, db.get(Organization, event.org_id), "analytics_full")
    link = db.get(EventReportLink, event.id)
    if link is None:
        link = EventReportLink(event_id=event.id, org_id=event.org_id, enabled=True, link_version=1)
        db.add(link)
        action = "report_link.enable"
    elif replace:
        link.link_version += 1
        link.enabled = True
        action = "report_link.replace"
    elif not link.enabled:
        link.enabled = True
        action = "report_link.enable"
    else:
        return _link_out(link)
    _audit(db, event, user, action)
    db.commit()
    return _link_out(link)


@router.delete("/events/{event_id}/report-link", status_code=status.HTTP_204_NO_CONTENT)
def stop_report_link(event_id: uuid.UUID, user: CurrentUser, db: DbSession) -> None:
    event = load_event(db, user, event_id, need="analytics.manage")
    link = db.get(EventReportLink, event.id)
    if link is not None and link.enabled:
        link.enabled = False
        _audit(db, event, user, "report_link.disable")
        db.commit()


# ---- the public report -------------------------------------------------------------------------------------
def _resolve(db, token: str) -> tuple[EventReportLink, Event] | None:
    """The report this link opens, or None for anything unknown, forged, replaced, switched off or
    belonging to an archived event (all the same 404)."""
    event_id = mailtokens.peek(token)
    link = db.get(EventReportLink, event_id) if event_id else None
    if link is None or not link.enabled:
        return None
    if mailtokens.verify("report", token, str(link.link_version)) != link.event_id:
        return None
    event = db.scalar(select(Event).where(Event.id == link.event_id, Event.state == "active"))
    if event is None or workspace_closed(db, event.org_id):
        return None
    return link, event


@public_router.get("/{token}", response_model=analytics.Report)
def public_report(
    token: str,
    request: Request,
    response: Response,
    db: DbSession,
    first: FromQ = None,
    last: ToQ = None,
    tz: str | None = None,
    grain: str | None = None,
) -> analytics.Report:
    enforce(db, "report.view", f"ip:{client_ip(request)}")
    found = _resolve(db, token)
    if found is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "This report is not available")
    _link, event = found
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Robots-Tag"] = "noindex, nofollow"
    data = analytics.build(db, event, _window(db, event, first, last, tz, grain))
    return analytics.report_of(event, data)
