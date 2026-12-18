"""22.5: how long a gallery made on the free plan or an Event Pass stays open to guests.

Only events made after 22.5 have a window (`keepsake_from`); older ones never close. Closing means
guests are told the gallery has closed: the studio keeps every photo, and can open it again by
extending it or choosing a plan."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import notifications
from app.billing import catalog, entitlements
from app.models import Event, EventPass, Organization, Subscription

AFTER_PLAN_DAYS = 30  # a paid plan's galleries stay open this long after it ends
WARN_DAYS = 7
EXTENSION_DAYS = 365


def start(db: Session, org: Organization, event: Event) -> None:
    """A new event: it has a window from today, which only matters while the plan says so."""
    if db.get(Subscription, org.id) is not None:
        event.keepsake_from = datetime.now(UTC)


def closes_at(db: Session, event: Event) -> datetime | None:
    """When guests stop being let in; None = not at all."""
    if event.keepsake_from is None:
        return None
    sub = db.get(Subscription, event.org_id)
    if sub is None:  # founders
        return None
    degraded = sub.state in ("expired", "canceled")
    plan = catalog.get_plan(db, catalog.FREE_PLAN if degraded else sub.plan_key)
    if plan is None or plan.gallery_days is None:
        return None
    until = event.keepsake_from + timedelta(days=plan.gallery_days)
    if degraded and sub.period_end:
        until = max(until, sub.period_end + timedelta(days=AFTER_PLAN_DAYS))
    passed = db.scalar(
        select(EventPass.expires_at).where(EventPass.event_id == event.id)
        .order_by(EventPass.expires_at.desc()).limit(1)
    )
    for other in (passed, event.keepsake_extended_until):
        if other is not None:
            until = max(until, other)
    return until


def ensure_open(db: Session, event: Event, *, preview: bool = False) -> None:
    """For guests only: a studio's own preview always works."""
    if preview:
        return
    until = closes_at(db, event)
    if until is not None and until <= datetime.now(UTC):
        raise HTTPException(
            status.HTTP_410_GONE,
            {"code": "gallery_closed",
             "message": "This gallery has closed. Ask the photographer to open it again."},
        )


def warn(db: Session, *, now: datetime | None = None) -> int:
    """Worker step: tell the owners a week before a gallery closes. Once for each closing date."""
    now = now or datetime.now(UTC)
    events = db.scalars(
        select(Event).join(Subscription, Subscription.org_id == Event.org_id)
        .where(Event.keepsake_from.is_not(None), Event.state == "active").limit(2000)
    ).all()
    sent = 0
    for event in events:
        until = closes_at(db, event)
        if until is None or not now < until <= now + timedelta(days=WARN_DAYS):
            continue
        if event.keepsake_warned_at and event.keepsake_warned_at > until - timedelta(days=WARN_DAYS + 1):
            continue
        event.keepsake_warned_at = now
        notifications.notify(
            db, event.org_id, notifications.admins_of(db, event.org_id), "billing.gallery_closing",
            f"A gallery closes on {until:%d %b %Y}",
            body=f"Guests of “{event.name}” will not be able to open it after that. Your photos stay. "
            "Extend it or choose a plan to keep it open.",
            link=f"/app/events/{event.id}",
        )
        sent += 1
    db.commit()
    return sent


def state(db: Session, event: Event) -> dict:
    """What the studio's event page shows."""
    until = closes_at(db, event)
    return {
        "closes_at": until, "closed": bool(until and until <= datetime.now(UTC)),
        "sponsor_strip": sponsors_allowed(db, event),
    }


def sponsors_allowed(db: Session, event: Event) -> bool:
    org = db.get(Organization, event.org_id)
    return event.sponsor_strip or entitlements.effective(db, org).state == "founders"
