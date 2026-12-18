"""What a workspace may hold right now: its plan, the platform administrator's overrides, add-ons and
Event Passes, turned into three limits (Frames, live events, team seats) and checked where something
is ADDED. Nothing here ever deletes or hides anything: a workspace over its limit, expired, or
suspended can still view and download everything; it just cannot add more.

* Frame = one live photo (not trashed, not failed) in an ACTIVE event. Archiving an event returns its
  Frames. Photos of an event under an active Event Pass count against the pass, not the plan.
* A workspace with no subscription row is a founding workspace: no limits.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.billing import catalog
from app.models import (
    UPLOAD_ACTIVE_STATES,
    Event,
    EventPass,
    MediaAsset,
    Membership,
    Organization,
    Subscription,
    UploadSession,
    WorkspaceInvitation,
)

COUNTED_STATUSES = ("uploaded", "processing", "ready")


class PlanLimit(Exception):
    """A refusal because of the plan or the workspace's state. `code` is stable for the portal."""

    def __init__(self, code: str, message: str, **extra) -> None:
        super().__init__(code)
        self.code, self.message, self.extra = code, message, extra

    def detail(self) -> dict:
        return {"code": self.code, "message": self.message, **self.extra}

    def http(self) -> HTTPException:
        """402 for a plan limit, 423 for a suspended workspace; the body is `detail()`."""
        code = 423 if self.code == "workspace_suspended" else 402
        return HTTPException(code, self.detail())


@dataclass
class Entitlements:
    plan_key: str
    plan_name: str
    state: str  # founders | active | past_due | expired | canceled
    cycle: str | None
    period_end: datetime | None
    grace_until: datetime | None
    cancel_at_period_end: bool
    complimentary: bool
    suspended: bool
    frame_limit: int | None
    event_limit: int | None
    seat_limit: int | None
    extra_frames: int
    extra_seats: int
    degraded: bool  # expired/canceled: the free plan's limits apply
    message_allowance: int | None = None  # SMS + WhatsApp a month (22.3)
    features: frozenset[str] = frozenset(catalog.FEATURES)  # 22.5
    cull_allowance: int | None = None


def _now() -> datetime:
    return datetime.now(UTC)


def _features(plan) -> frozenset[str]:
    return frozenset(catalog.FEATURES if plan.features is None else plan.features)


def require_feature(db: Session, org: Organization, key: str) -> None:
    """22.5: before something of a plan feature is made or changed. Reading what already exists,
    removing it and switching it off are never refused: losing a feature makes it read-only."""
    ent = effective(db, org)
    if key in ent.features:
        return
    cheapest = next(
        (p for p in catalog.list_plans(db) if p.kind == "paid" and key in _features(p)), None
    )
    raise PlanLimit(
        "plan_feature",
        f"{catalog.FEATURES[key]} is not part of your {ent.plan_name} plan. "
        + (f"It comes with {cheapest.name} and larger plans. " if cheapest else "")
        + "See Subscription. Nothing you already made is removed.",
        what=key, from_plan=cheapest.key if cheapest else None,
    )


def effective(db: Session, org: Organization) -> Entitlements:
    sub = db.get(Subscription, org.id)
    suspended = org.suspended_at is not None
    if sub is None:
        return Entitlements(
            plan_key=catalog.FOUNDERS, plan_name="Founders", state="founders", cycle=None,
            period_end=None, grace_until=None, cancel_at_period_end=False, complimentary=False,
            suspended=suspended, frame_limit=None, event_limit=None, seat_limit=None,
            extra_frames=0, extra_seats=0, degraded=False,
        )
    degraded = sub.state in ("expired", "canceled")
    plan = catalog.get_plan(db, catalog.FREE_PLAN if degraded else sub.plan_key)
    assert plan is not None
    ov = sub.overrides or {}
    frames = ov.get("frames", plan.frame_limit)
    events = ov.get("events", plan.live_event_limit)
    seats = ov.get("seats", plan.seat_limit)
    extra_frames = 0 if degraded else sub.extra_frames * catalog.FRAMES_PER_UNIT
    extra_seats = 0 if degraded else sub.extra_seats
    if "frames" in ov:
        extra_frames = 0  # an override is the whole limit: add-ons are not part of it, so they are not reported
    elif frames is not None:
        frames += extra_frames
    if "seats" in ov:
        extra_seats = 0
    elif seats is not None:
        seats += extra_seats
    return Entitlements(
        plan_key=sub.plan_key, plan_name=plan.name if not degraded else f"{plan.name} (limits)",
        state=sub.state, cycle=sub.cycle, period_end=sub.period_end, grace_until=sub.grace_until,
        cancel_at_period_end=sub.cancel_at_period_end, complimentary=sub.complimentary,
        suspended=suspended, frame_limit=frames, event_limit=events, seat_limit=seats,
        extra_frames=extra_frames, extra_seats=extra_seats,
        degraded=degraded,
        message_allowance=ov.get("messages", plan.message_allowance),
        features=_features(plan),
        cull_allowance=plan.cull_allowance,
    )


# ---- counting -------------------------------------------------------------------------------


def active_pass(db: Session, event_id: uuid.UUID, now: datetime | None = None) -> EventPass | None:
    now = now or _now()
    return db.scalar(
        select(EventPass)
        .where(EventPass.event_id == event_id, EventPass.expires_at > now)
        .order_by(EventPass.expires_at.desc())
        .limit(1)
    )


def _passed_events(db: Session, org_id: uuid.UUID, now: datetime) -> list[uuid.UUID]:
    return list(
        db.scalars(
            select(EventPass.event_id).where(
                EventPass.org_id == org_id,
                EventPass.event_id.is_not(None),
                EventPass.expires_at > now,
            )
        )
    )


def event_frames(db: Session, event_id: uuid.UUID) -> int:
    """Live photos of one event plus uploads that are on their way in."""
    photos = db.scalar(
        select(func.count()).where(
            MediaAsset.event_id == event_id,
            MediaAsset.deleted_at.is_(None),
            MediaAsset.status.in_(COUNTED_STATUSES),
        )
    )
    inflight = db.scalar(
        select(func.count()).where(
            UploadSession.event_id == event_id, UploadSession.state.in_(UPLOAD_ACTIVE_STATES)
        )
    )
    return (photos or 0) + (inflight or 0)


def frames_used(db: Session, org_id: uuid.UUID, now: datetime | None = None) -> int:
    """Frames that count against the PLAN: live photos (and uploads in flight) of active events that
    are not under an active Event Pass."""
    now = now or _now()
    passed = _passed_events(db, org_id, now)
    photos = select(func.count()).select_from(MediaAsset).join(Event, Event.id == MediaAsset.event_id)
    photos = photos.where(
        MediaAsset.org_id == org_id,
        Event.state == "active",
        MediaAsset.deleted_at.is_(None),
        MediaAsset.status.in_(COUNTED_STATUSES),
    )
    inflight = select(func.count()).select_from(UploadSession).join(
        Event, Event.id == UploadSession.event_id
    )
    inflight = inflight.where(
        UploadSession.org_id == org_id,
        Event.state == "active",
        UploadSession.state.in_(UPLOAD_ACTIVE_STATES),
    )
    if passed:
        photos = photos.where(MediaAsset.event_id.not_in(passed))
        inflight = inflight.where(UploadSession.event_id.not_in(passed))
    return (db.scalar(photos) or 0) + (db.scalar(inflight) or 0)


def events_used(db: Session, org_id: uuid.UUID) -> int:
    return (
        db.scalar(select(func.count()).where(Event.org_id == org_id, Event.state == "active")) or 0
    )


def seats_used(db: Session, org_id: uuid.UUID) -> int:
    members = db.scalar(select(func.count()).where(Membership.org_id == org_id)) or 0
    pending = (
        db.scalar(
            select(func.count()).where(
                WorkspaceInvitation.org_id == org_id,
                WorkspaceInvitation.accepted_at.is_(None),
                WorkspaceInvitation.revoked_at.is_(None),
                WorkspaceInvitation.expires_at > _now(),
            )
        )
        or 0
    )
    return members + pending


# ---- checks ---------------------------------------------------------------------------------

_UPGRADE = "Choose a plan under Subscription to add more."


def require_not_suspended(org: Organization) -> None:
    if org.deletion_due_at is not None or org.deleted_at is not None:
        raise PlanLimit(
            "workspace_closing",
            "This workspace is due to be deleted, so nothing can be added. An owner can stop the "
            "deletion under Settings.",
        )
    if org.suspended_at is not None:
        raise PlanLimit(
            "workspace_suspended",
            "This workspace is suspended, so nothing can be added right now. You can still view and "
            "download everything. Contact support to have it restored.",
        )


def check_upload(db: Session, org: Organization, event: Event) -> None:
    """Before a photo is accepted. The caller holds the workspace lock (usage.lock_org)."""
    require_not_suspended(org)
    ent = effective(db, org)
    now = _now()
    p = active_pass(db, event.id, now)
    if p is not None:
        if event_frames(db, event.id) + 1 > p.frames:
            raise PlanLimit(
                "plan_limit",
                f"This event's pass allows {p.frames:,} photos and it is full. Buy another pass or "
                f"upgrade your plan.",
                what="frames", limit=p.frames,
            )
        return
    if ent.frame_limit is None or event.state != "active":
        return
    used = frames_used(db, org.id, now)
    if used + 1 > ent.frame_limit:
        raise PlanLimit(
            "plan_limit",
            f"Your {ent.plan_name} plan holds {ent.frame_limit:,} photos and they are all in use. "
            + _UPGRADE,
            what="frames", limit=ent.frame_limit, used=used,
        )


def check_new_event(db: Session, org: Organization, *, restoring: bool = False) -> None:
    require_not_suspended(org)
    ent = effective(db, org)
    if ent.event_limit is None:
        return
    used = events_used(db, org.id)
    if used + 1 > ent.event_limit:
        verb = "restored" if restoring else "created"
        raise PlanLimit(
            "plan_limit",
            f"Your {ent.plan_name} plan allows {ent.event_limit} live events or galleries at a time. "
            f"Archive one, or choose a plan under Subscription, to have another {verb}.",
            what="events", limit=ent.event_limit, used=used,
        )


def check_new_seat(db: Session, org: Organization) -> None:
    require_not_suspended(org)
    ent = effective(db, org)
    if ent.seat_limit is None:
        return
    used = seats_used(db, org.id)
    if used + 1 > ent.seat_limit:
        raise PlanLimit(
            "plan_limit",
            f"Your {ent.plan_name} plan includes {ent.seat_limit} team "
            f"{'seat' if ent.seat_limit == 1 else 'seats'}, all in use. Add a Studio seat or choose "
            f"a larger plan under Subscription.",
            what="seats", limit=ent.seat_limit, used=used,
        )


def usage_summary(db: Session, org: Organization) -> dict:
    """The numbers the Subscription page shows (counts only)."""
    ent = effective(db, org)
    return {
        "frames_used": frames_used(db, org.id),
        "events_used": events_used(db, org.id),
        "seats_used": seats_used(db, org.id),
        "frame_limit": ent.frame_limit,
        "event_limit": ent.event_limit,
        "seat_limit": ent.seat_limit,
    }
