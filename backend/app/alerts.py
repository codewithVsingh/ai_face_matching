"""Event-local e-mail alerts for guests (Phase 14): "tell me when more photos are added".

Privacy shape (the owner's decision): no account, no biometrics, no selfie, no face template. A guest
may leave an e-mail address for ONE event, through ONE link. It is used for that event only and is
deleted when the guest unsubscribes, when the link is revoked, replaced or expires, when the event
is archived and with the event itself. Nothing outside this module reads the address.

How an alert is decided: every sweep counts the photos the subscriber's link can see. A change in the
count restarts a quiet period (an upload batch is still arriving); once the count has been stable for
the quiet period and is higher than at the last alert, ONE digest mail goes out - at most one per six
hours and ten per subscription. A count (not a timestamp) is used because a photo becomes visible when
its processing ends, not when it was uploaded.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app import mailer, mailtext, mailtokens, outbox
from app.config import get_settings
from app.guest_deps import visible_filter
from app.models import AccessGrant, Event, GuestSubscription, MediaAsset, Organization

QUIET = timedelta(minutes=10)
MIN_INTERVAL = timedelta(hours=6)
MAX_ALERTS = 10
PENDING_TTL = timedelta(hours=48)
CONFIRM_MIN_GAP_SECONDS = 15 * 60


def visible_count(
    db: Session,
    event_id: uuid.UUID,
    album_id: uuid.UUID | None,
    collection_id: uuid.UUID | None = None,
    asset_id: uuid.UUID | None = None,
) -> int:
    return int(
        db.scalar(
            select(func.count())
            .select_from(MediaAsset)
            .where(*visible_filter(event_id, album_id, collection_id, asset_id))
        )
        or 0
    )


def alive(grant: AccessGrant, event: Event, now: datetime) -> bool:
    return (
        grant.revoked_at is None
        and (grant.expires_at is None or grant.expires_at > now)
        and not grant.preview
        and event.state == "active"
    )


def _studio_name(db: Session, org_id: uuid.UUID) -> str:
    org = db.get(Organization, org_id)
    return org.name if org else ""


def unsubscribe_page_url(sub_id: uuid.UUID) -> str:
    return mailer.absolute_url(f"/g/alerts/unsubscribe?t={mailtokens.sign('unsub', sub_id)}")


def unsubscribe_post_url(sub_id: uuid.UUID) -> str:
    return mailer.absolute_url(f"/api/guest/alerts/one-click?t={mailtokens.sign('unsub', sub_id)}")


def return_url(sub_id: uuid.UUID) -> str:
    return mailer.absolute_url(f"/g/r/{mailtokens.sign('return', sub_id)}")


def subscribe(
    db: Session,
    grant: AccessGrant,
    event: Event,
    email: str,
    *,
    now: datetime | None = None,
) -> str:
    """Start (or repeat) the double opt-in. Returns `queued` or a reason code; the HTTP answer to the
    guest is the same whatever happens, so addresses cannot be probed. The caller commits."""
    now = now or datetime.now(UTC)
    address = mailer.valid_address(email)
    if address is None:
        return "invalid_address"
    cap = get_settings().guest_alert_max_per_event
    existing = db.scalar(
        select(GuestSubscription).where(
            GuestSubscription.event_id == event.id,
            func.lower(GuestSubscription.email) == address,
        )
    )
    if existing is not None:
        if existing.state == "active":
            return "already_active"
        sub = existing
    else:
        total = db.scalar(
            select(func.count())
            .select_from(GuestSubscription)
            .where(GuestSubscription.event_id == event.id)
        )
        if (total or 0) >= cap:
            return "event_full"
        sub = GuestSubscription(
            org_id=event.org_id,
            event_id=event.id,
            grant_id=grant.id,
            email=address,
            created_at=now,
        )
        db.add(sub)
        db.flush()
    link = mailer.absolute_url(f"/g/alerts/confirm?t={mailtokens.sign('confirm', sub.id)}")
    subject, body = mailtext.guest_confirm(event.name, _studio_name(db, event.org_id), link)
    return outbox.enqueue(
        db,
        kind="guest.confirm",
        to_email=address,
        subject=subject,
        body=body,
        org_id=event.org_id,
        event_id=event.id,
        min_gap_seconds=CONFIRM_MIN_GAP_SECONDS,
        now=now,
    )


def subscribe_push(
    db: Session, grant: AccessGrant, event: Event, endpoint: str, p256dh: str, auth: str,
    *, now: datetime | None = None,
) -> str:
    """Alerts to this browser. Allowing notifications in the browser is the consent, so there is no
    confirmation mail. Returns `active` or `event_full`. The caller commits."""
    now = now or datetime.now(UTC)
    sub = db.scalar(
        select(GuestSubscription).where(
            GuestSubscription.event_id == event.id, GuestSubscription.push_endpoint == endpoint
        )
    )
    if sub is None:
        total = db.scalar(
            select(func.count()).select_from(GuestSubscription).where(GuestSubscription.event_id == event.id)
        )
        if (total or 0) >= get_settings().guest_alert_max_per_event:
            return "event_full"
        sub = GuestSubscription(
            org_id=event.org_id, event_id=event.id, grant_id=grant.id, push_endpoint=endpoint,
            state="active", created_at=now, confirmed_at=now,
        )
        db.add(sub)
    sub.grant_id, sub.push_p256dh, sub.push_auth = grant.id, p256dh, auth
    count = visible_count(db, event.id, grant.album_id, grant.collection_id, grant.asset_id)
    sub.notified_count = sub.seen_count = count
    sub.seen_at = now
    db.flush()
    return "active"


def unsubscribe_push(db: Session, event_id: uuid.UUID, endpoint: str) -> bool:
    return bool(
        db.execute(
            delete(GuestSubscription).where(
                GuestSubscription.event_id == event_id, GuestSubscription.push_endpoint == endpoint
            )
        ).rowcount
    )


def confirm(db: Session, sub_id: uuid.UUID, *, now: datetime | None = None):
    """Switch the alerts on. None = the link is no good (unknown, expired, link or event gone)."""
    now = now or datetime.now(UTC)
    row = db.execute(
        select(GuestSubscription, AccessGrant, Event)
        .join(AccessGrant, AccessGrant.id == GuestSubscription.grant_id)
        .join(Event, Event.id == GuestSubscription.event_id)
        .where(GuestSubscription.id == sub_id)
        .with_for_update(of=GuestSubscription)
    ).first()
    if row is None:
        return None
    sub, grant, event = row
    if not alive(grant, event, now) or (
        sub.state == "pending" and sub.created_at < now - PENDING_TTL
    ):
        db.delete(sub)
        return None
    if sub.state == "pending":
        sub.state, sub.confirmed_at = "active", now
        sub.notified_count = sub.seen_count = visible_count(
            db, event.id, grant.album_id, grant.collection_id, grant.asset_id
        )
        sub.seen_at = now
    return sub, event


def unsubscribe(db: Session, sub_id: uuid.UUID) -> bool:
    return bool(
        db.execute(delete(GuestSubscription).where(GuestSubscription.id == sub_id)).rowcount
    )


def delete_for_grants(db: Session, grant_ids: list[uuid.UUID]) -> int:
    if not grant_ids:
        return 0
    return db.execute(
        delete(GuestSubscription).where(GuestSubscription.grant_id.in_(grant_ids))
    ).rowcount


def delete_for_event(db: Session, event_id: uuid.UUID) -> int:
    return db.execute(
        delete(GuestSubscription).where(GuestSubscription.event_id == event_id)
    ).rowcount


def sweep(db: Session, *, now: datetime | None = None) -> dict[str, int]:
    """Worker pass: drop stale sign-ups and dead links, and send due digests."""
    now = now or datetime.now(UTC)
    dropped = db.execute(
        delete(GuestSubscription).where(
            GuestSubscription.state == "pending", GuestSubscription.created_at < now - PENDING_TTL
        )
    ).rowcount
    sent = 0
    counts: dict[tuple[uuid.UUID, uuid.UUID | None, uuid.UUID | None], int] = {}
    rows = db.execute(
        select(GuestSubscription, AccessGrant, Event)
        .join(AccessGrant, AccessGrant.id == GuestSubscription.grant_id)
        .join(Event, Event.id == GuestSubscription.event_id)
        .where(GuestSubscription.state == "active")
    ).all()
    for sub, grant, event in rows:
        if not alive(grant, event, now):
            db.delete(sub)
            dropped += 1
            continue
        key = (event.id, grant.album_id, grant.collection_id, grant.asset_id)
        if key not in counts:
            counts[key] = visible_count(
                db, event.id, grant.album_id, grant.collection_id, grant.asset_id
            )
        count = counts[key]
        if count != sub.seen_count:  # photos are still arriving (or leaving): wait for quiet
            sub.seen_count, sub.seen_at = count, now
            sub.notified_count = min(sub.notified_count, count)
            continue
        if count <= sub.notified_count or sub.alerts_sent >= MAX_ALERTS:
            continue
        if sub.seen_at is not None and now - sub.seen_at < QUIET:
            continue
        if sub.last_notified_at is not None and now - sub.last_notified_at < MIN_INTERVAL:
            continue
        if sub.push_endpoint:  # 22.3: this subscriber asked in the browser instead of by e-mail
            result = outbox.enqueue_push(
                db, kind="guest.alert", title=f"New photos: {event.name}"[:100],
                body=f"{count - sub.notified_count} more since you last looked.", url=return_url(sub.id),
                guest_subscription_id=sub.id, org_id=event.org_id, event_id=event.id, now=now,
            )
            if result == "queued":
                sub.notified_count, sub.last_notified_at = count, now
                sub.alerts_sent += 1
                sent += 1
            continue
        subject, body = mailtext.guest_alert(
            event.name,
            _studio_name(db, event.org_id),
            count - sub.notified_count,
            return_url(sub.id),
            unsubscribe_page_url(sub.id),
        )
        result = outbox.enqueue(
            db,
            kind="guest.alert",
            to_email=sub.email,
            subject=subject,
            body=body,
            org_id=event.org_id,
            event_id=event.id,
            unsubscribe_url=unsubscribe_post_url(sub.id),
            dedupe_key=f"alert:{sub.id}:{count}",
            now=now,
        )
        if result in ("queued", "duplicate"):
            sub.notified_count, sub.last_notified_at = count, now
            sub.alerts_sent += 1
            sent += 1
    db.commit()
    return {"dropped": dropped, "queued": sent}
