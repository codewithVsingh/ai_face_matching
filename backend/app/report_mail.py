"""22.7 (P18-9): the summary of an event's guest activity, e-mailed on a schedule to team members the host
chose. Weekly = the last 7 days, monthly = the last 30; it is sent at most once per period, only while the
event is active and the workspace is open, and never by pretending: with no mail server nothing is marked
as sent. The numbers are the same engagement totals the read-only report shows (no names)."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app import analytics, mailer, mailtext, mailtokens, outbox
from app.closed import workspace_closed
from app.models import Event, EventReportLink, Membership, Organization, User

PERIOD = {"weekly": timedelta(days=7), "monthly": timedelta(days=30)}
MAX_RECIPIENTS = 5


def members_for(db: Session, org_id: uuid.UUID, ids: list) -> list[User]:
    """The chosen people who are still active members of the workspace (anyone who left is skipped)."""
    wanted = []
    for raw in ids:
        try:
            wanted.append(uuid.UUID(str(raw)))
        except ValueError:
            continue
    if not wanted:
        return []
    return list(
        db.scalars(
            select(User)
            .join(Membership, Membership.user_id == User.id)
            .where(Membership.org_id == org_id, User.id.in_(wanted), User.is_active.is_(True))
            .order_by(User.display_name)
        )
    )


def send_one(db: Session, link: EventReportLink, event: Event, *, now: datetime, link_path: str | None) -> int:
    """Queue the summary for each chosen member; returns how many were queued."""
    org = db.get(Organization, event.org_id)
    days = PERIOD[link.schedule or "weekly"].days
    zone = analytics.workspace_zone(db, event.org_id)
    from zoneinfo import ZoneInfo

    last = now.astimezone(ZoneInfo(analytics._RENAMED_ZONES.get(zone, zone))).date()  # the studio's own today
    w = analytics.make_window(None, last, None, "day", default_tz=zone, default_days=days)
    a = analytics.build(db, event, w)
    queued = 0
    for user in members_for(db, event.org_id, link.recipients or []):
        subject, body = mailtext.event_report(
            event.name, org.name if org else "", w.first.isoformat(), w.last.isoformat(), a.visits, a.unique_visitors,
            a.discovery.searches, a.downloads.single, a.downloads.zip_requests, link_path,
        )
        result = outbox.enqueue(
            db, kind="event_report", to_email=user.email, subject=subject, body=body, org_id=event.org_id, event_id=event.id,
            dedupe_key=f"event_report:{event.id}:{user.id}:{w.last.isoformat()}", min_gap_seconds=3600, now=now,
        )
        queued += result == "queued"
    return queued


def link_url(link: EventReportLink) -> str:
    return mailer.absolute_url(f"/r/{mailtokens.sign('report', link.event_id, str(link.link_version))}")


def sweep(db: Session, *, now: datetime | None = None, path_for=link_url) -> int:
    """Send every summary that is due. `path_for(link)` gives the address of the report page for the e-mail."""
    now = now or datetime.now(UTC)
    if not mailer.configured():
        return 0  # nothing is marked as sent when nothing could be sent
    sent = 0
    rows = db.execute(
        select(EventReportLink, Event)
        .join(Event, Event.id == EventReportLink.event_id)
        .where(EventReportLink.schedule.is_not(None), Event.state == "active")
    ).all()
    for link, event in rows:
        if workspace_closed(db, event.org_id) or not link.recipients:
            continue
        due = link.last_sent_at is None or now >= link.last_sent_at + PERIOD[link.schedule] - timedelta(hours=1)
        if not due:
            continue
        if send_one(db, link, event, now=now, link_path=path_for(link) if (path_for and link.enabled) else None):
            link.last_sent_at = now
            sent += 1
        db.commit()
    return sent
