"""The message outbox (Phase 14; SMS, WhatsApp and push since 22.3): requests enqueue, the worker delivers.

A message is a row. The worker claims due rows (`FOR UPDATE SKIP LOCKED`, so two workers never send
the same mail), sends them OUTSIDE any open transaction, and records only the outcome. Failures back
off (1 min, 5 min, 30 min, 2 h) and give up after five attempts. A message whose server is
unreachable never blocks photo processing for long: after a connection failure delivery pauses for a
minute. The body - which can carry a one-time link - is wiped when the message is sent or given up."""

from __future__ import annotations

import json
import logging
import time
import uuid
from datetime import UTC, date, datetime, timedelta

from sqlalchemy import delete, func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session, object_session

from app import mailer, metrics
from app.config import get_settings
from app.messaging import addresses, providers, push, suppression
from app.models import (
    GuestSubscription,
    MessageUsage,
    Organization,
    OutboundMessage,
    PushSubscription,
)

log = logging.getLogger("afm.outbox")

MAX_ATTEMPTS = 5
BACKOFF_SECONDS = (60, 300, 1800, 7200)
LEASE_SECONDS = 600  # a message "sending" for longer than this was lost with its worker
BATCH = 5
STALE_QUEUED = timedelta(days=3)  # a message still waiting after this is no longer worth sending
KEEP_FINISHED = timedelta(days=14)
CONNECTION_PAUSE_SECONDS = 60
_paused_until = 0.0  # monotonic; set when the server could not be reached


def enqueue(
    db: Session,
    *,
    kind: str,
    to_email: str | None = None,
    subject: str = "",
    body: str,
    org_id: uuid.UUID | None = None,
    event_id: uuid.UUID | None = None,
    unsubscribe_url: str | None = None,
    dedupe_key: str | None = None,
    min_gap_seconds: int | None = None,
    now: datetime | None = None,
    channel: str = "email",
    to_phone: str | None = None,
    purpose: str | None = None,
    params: dict | None = None,
    metered: bool = True,
    urgent: bool = False,
) -> str:
    """Queue one message. Returns what happened, so callers can tell the user the truth: `queued`,
    `not_configured`, `invalid_address`, `duplicate` (the same one is already waiting), `too_soon`
    (the same kind went to that address a moment ago), `suppressed` (it bounced, complained or said
    stop) or `over_allowance` (the plan's SMS/WhatsApp number for this month is used up).
    `metered` counts an SMS or WhatsApp against the workspace's plan; `urgent` (a code somebody is
    waiting for) ignores quiet hours. The caller commits."""
    if channel == "email":
        if not mailer.configured():
            return "not_configured"
        address = mailer.valid_address(to_email)
        column = OutboundMessage.to_email
    else:
        if not providers.configured(channel, purpose if channel == "whatsapp" else None):
            return "not_configured"
        address = addresses.normalize_phone(to_phone)
        column = OutboundMessage.to_phone
    if address is None:
        return "invalid_address"
    if suppression.blocks(db, channel, address, kind):
        return "suppressed"
    now = now or datetime.now(UTC)
    if dedupe_key and db.scalar(
        select(OutboundMessage.id).where(
            OutboundMessage.dedupe_key == dedupe_key,
            OutboundMessage.state.in_(("queued", "sending")),
        )
    ):
        return "duplicate"
    if min_gap_seconds:
        q = select(OutboundMessage.id).where(
            OutboundMessage.kind == kind,
            OutboundMessage.channel == channel,
            column == address,
            OutboundMessage.created_at > now - timedelta(seconds=min_gap_seconds),
        )
        q = q.where(OutboundMessage.event_id == event_id) if event_id else q
        q = q.where(OutboundMessage.org_id == org_id) if org_id else q
        if db.scalar(q.limit(1)):
            return "too_soon"
    charged = channel != "email" and metered and org_id is not None
    if charged and not _take_allowance(db, org_id, channel, now):
        return "over_allowance"
    db.add(
        OutboundMessage(
            org_id=org_id,
            event_id=event_id,
            kind=kind,
            channel=channel,
            to_email=address if channel == "email" else None,
            to_phone=None if channel == "email" else address,
            purpose=purpose,
            params=params if channel == "whatsapp" else None,
            subject=mailer.clean_header(subject, mailer.MAX_SUBJECT_CHARS),
            body=body[: mailer.MAX_BODY_CHARS],
            unsubscribe_url=unsubscribe_url,
            dedupe_key=dedupe_key,
            next_attempt_at=now if channel == "email" or urgent else after_quiet_hours(now),
            created_at=now,
        )
    )
    db.flush()
    return "queued"


def enqueue_push(
    db: Session,
    *,
    kind: str,
    title: str,
    body: str,
    url: str,
    push_subscription_id: uuid.UUID | None = None,
    guest_subscription_id: uuid.UUID | None = None,
    org_id: uuid.UUID | None = None,
    event_id: uuid.UUID | None = None,
    now: datetime | None = None,
) -> str:
    """Queue one browser notification. The caller commits."""
    if push.private_key() is None:
        return "not_configured"
    now = now or datetime.now(UTC)
    db.add(
        OutboundMessage(
            org_id=org_id,
            event_id=event_id,
            kind=kind,
            channel="push",
            push_subscription_id=push_subscription_id,
            guest_subscription_id=guest_subscription_id,
            subject=mailer.clean_header(title, mailer.MAX_SUBJECT_CHARS),
            body=json.dumps({"title": title[:100], "body": body[:300], "url": url}),
            next_attempt_at=now,
            created_at=now,
        )
    )
    db.flush()
    return "queued"


def after_quiet_hours(now: datetime) -> datetime:
    """`now`, or the end of the quiet window it falls in."""
    s = get_settings()
    start, end = s.quiet_hours_start, s.quiet_hours_end
    if start == end:
        return now
    local = now.astimezone(UTC) + timedelta(minutes=s.messaging_utc_offset_minutes)
    hour = local.hour
    quiet = start <= hour or hour < end if start > end else start <= hour < end
    if not quiet:
        return now
    wake = local.replace(hour=end, minute=0, second=0, microsecond=0)
    if wake <= local:
        wake += timedelta(days=1)
    return now + (wake - local)


def month_of(now: datetime) -> date:
    return now.astimezone(UTC).date().replace(day=1)


def used_this_month(db: Session, org_id: uuid.UUID, now: datetime | None = None) -> dict[str, int]:
    rows = db.execute(
        select(MessageUsage.channel, MessageUsage.count).where(
            MessageUsage.org_id == org_id, MessageUsage.month == month_of(now or datetime.now(UTC)),
            MessageUsage.channel.in_(("sms", "whatsapp")),  # the table also counts culled photos (22.5)
        )
    )
    return {"sms": 0, "whatsapp": 0, **dict(rows.all())}


def _take_allowance(db: Session, org_id: uuid.UUID, channel: str, now: datetime) -> bool:
    from app.billing import entitlements  # billing notifies through this module

    org = db.get(Organization, org_id, with_for_update=True)  # two senders cannot both take the last one
    if org is None:
        return False
    limit = entitlements.effective(db, org).message_allowance
    if limit is not None and sum(used_this_month(db, org_id, now).values()) >= limit:
        return False
    statement = insert(MessageUsage).values(org_id=org_id, month=month_of(now), channel=channel, count=1)
    db.execute(
        statement.on_conflict_do_update(
            index_elements=["org_id", "month", "channel"], set_={"count": MessageUsage.count + 1}
        )
    )
    return True


def count_recent(db: Session, org_id: uuid.UUID, kind: str, hours: int = 24) -> int:
    since = datetime.now(UTC) - timedelta(hours=hours)
    return int(
        db.scalar(
            select(func.count())
            .select_from(OutboundMessage)
            .where(
                OutboundMessage.org_id == org_id,
                OutboundMessage.kind == kind,
                OutboundMessage.created_at > since,
            )
        )
        or 0
    )


def _finish(row: OutboundMessage, state: str, now: datetime, code: str | None) -> None:
    row.state, row.finished_at, row.failure_code = state, now, code
    session = object_session(row)
    if session is not None and row.event_id is not None and row.channel == "email":
        # Phase 18: the row is deleted after two weeks; the outcome is kept as a daily number
        metrics.bump(
            session, row.event_id, now.astimezone(UTC).date(), metrics.mail_metric(row.kind, state, code)
        )
    row.body = row.unsubscribe_url = row.params = None  # a one-time link must not outlive the message
    row.leased_at = None
    if state == "sent":
        row.sent_at = now


def deliver_due(db: Session, *, now: datetime | None = None, send=None, limit: int = BATCH) -> int:
    """Send what is due. Returns the number of messages that were sent. `send` is replaceable so tests
    can fake the server."""
    global _paused_until
    send = send or mailer.send
    mail_up = mailer.configured() and time.monotonic() >= _paused_until
    channels = ["sms", "whatsapp", "push"] + (["email"] if mail_up else [])
    now = now or datetime.now(UTC)
    db.execute(  # reclaim messages whose worker disappeared mid-send
        update(OutboundMessage)
        .where(
            OutboundMessage.state == "sending",
            OutboundMessage.leased_at < now - timedelta(seconds=LEASE_SECONDS),
        )
        .values(state="queued", leased_at=None)
    )
    ids = list(
        db.scalars(
            select(OutboundMessage.id)
            .where(
                OutboundMessage.state == "queued",
                OutboundMessage.next_attempt_at <= now,
                OutboundMessage.channel.in_(channels),
            )
            .order_by(OutboundMessage.next_attempt_at)
            .limit(limit)
            .with_for_update(skip_locked=True)
        )
    )
    if not ids:
        db.commit()
        return 0
    db.execute(
        update(OutboundMessage)
        .where(OutboundMessage.id.in_(ids))
        .values(
            state="sending",
            leased_at=now,
            attempts=OutboundMessage.attempts + 1,
        )
    )
    db.commit()
    sent = 0
    for n, mid in enumerate(ids):
        row = db.get(OutboundMessage, mid, populate_existing=True)
        if row is None or row.state != "sending":
            continue
        try:
            row.provider_message_id = _deliver(db, row, send)
        except mailer.MailError as e:
            if e.code == "gone":
                _forget_browser(db, row)
                db.commit()
                continue
            giving_up = e.permanent or row.attempts >= MAX_ATTEMPTS
            if giving_up:
                _finish(row, "failed", now, e.code)
            else:
                row.state, row.failure_code, row.leased_at = "queued", e.code, None
                row.next_attempt_at = now + timedelta(
                    seconds=BACKOFF_SECONDS[min(row.attempts, len(BACKOFF_SECONDS)) - 1]
                )
            log.info("mail %s failed (%s)%s", row.kind, e.code, " - gave up" if giving_up else "")
            if row.channel == "email" and e.code in ("smtp_connect", "smtp_timeout", "smtp_tls"):
                _paused_until = time.monotonic() + CONNECTION_PAUSE_SECONDS
                for other in ids[n + 1 :]:  # the rest simply wait for the next try
                    db.execute(
                        update(OutboundMessage)
                        .where(OutboundMessage.id == other, OutboundMessage.state == "sending")
                        .values(
                            state="queued",
                            leased_at=None,
                            attempts=OutboundMessage.attempts - 1,
                        )
                    )
                db.commit()
                return sent
        else:
            _finish(row, "sent", datetime.now(UTC), None)
            sent += 1
        db.commit()
    return sent


def _deliver(db: Session, row: OutboundMessage, send) -> str | None:
    """Hand one claimed message to whoever carries its channel. Returns the provider's id."""
    if row.channel == "email":
        msg = mailer.build_message(
            to=row.to_email, subject=row.subject, body=row.body or "", unsubscribe_url=row.unsubscribe_url
        )
        given = send(msg)
        return (given if isinstance(given, str) and given else str(msg["Message-ID"] or "")) or None
    if row.channel == "sms":
        return providers.send_sms(row.to_phone, row.body or "") or None
    if row.channel == "whatsapp":
        return providers.send_whatsapp(row.to_phone, row.purpose or "", row.params or {}) or None
    if row.push_subscription_id is not None:
        sub = db.get(PushSubscription, row.push_subscription_id)
        keys = (sub.endpoint, sub.p256dh, sub.auth) if sub else None
    else:
        guest = db.get(GuestSubscription, row.guest_subscription_id)
        keys = (guest.push_endpoint, guest.push_p256dh, guest.push_auth) if guest and guest.push_endpoint else None
    if keys is None:
        raise mailer.MailError("gone", permanent=True)
    push.send(*keys, row.body or "{}")
    return None


def _forget_browser(db: Session, row: OutboundMessage) -> None:
    """The push service says the subscription no longer exists; its queued messages go with it."""
    if row.push_subscription_id is not None:
        db.execute(delete(PushSubscription).where(PushSubscription.id == row.push_subscription_id))
    elif row.guest_subscription_id is not None:
        db.execute(delete(GuestSubscription).where(GuestSubscription.id == row.guest_subscription_id))
    db.expunge_all()


def sweep(db: Session, *, now: datetime | None = None) -> dict[str, int]:
    """Housekeeping: give up on mail that has waited far too long and forget finished rows."""
    now = now or datetime.now(UTC)
    stale = db.scalars(
        select(OutboundMessage).where(
            OutboundMessage.state == "queued", OutboundMessage.created_at < now - STALE_QUEUED
        )
    ).all()
    for row in stale:
        _finish(row, "failed", now, "expired")
    gone = db.execute(
        delete(OutboundMessage).where(
            OutboundMessage.state.in_(("sent", "failed")),
            OutboundMessage.finished_at < now - KEEP_FINISHED,
        )
    ).rowcount
    db.commit()
    return {"expired": len(stale), "deleted": gone}


def reset_pause() -> None:
    """Tests: forget a connection pause."""
    global _paused_until
    _paused_until = 0.0
