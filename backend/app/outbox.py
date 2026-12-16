"""The e-mail outbox (Phase 14): requests enqueue, the worker delivers.

A message is a row. The worker claims due rows (`FOR UPDATE SKIP LOCKED`, so two workers never send
the same mail), sends them OUTSIDE any open transaction, and records only the outcome. Failures back
off (1 min, 5 min, 30 min, 2 h) and give up after five attempts. A message whose server is
unreachable never blocks photo processing for long: after a connection failure delivery pauses for a
minute. The body - which can carry a one-time link - is wiped when the message is sent or given up."""

from __future__ import annotations

import logging
import time
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session, object_session

from app import mailer, metrics
from app.models import OutboundMessage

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
    to_email: str,
    subject: str,
    body: str,
    org_id: uuid.UUID | None = None,
    event_id: uuid.UUID | None = None,
    unsubscribe_url: str | None = None,
    dedupe_key: str | None = None,
    min_gap_seconds: int | None = None,
    now: datetime | None = None,
) -> str:
    """Queue one mail. Returns what happened, so callers can tell the user the truth:
    `queued`, `not_configured`, `invalid_address`, `duplicate` (the same mail is already waiting) or
    `too_soon` (the same kind of mail went to that address a moment ago). The caller commits."""
    if not mailer.configured():
        return "not_configured"
    address = mailer.valid_address(to_email)
    if address is None:
        return "invalid_address"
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
            OutboundMessage.to_email == address,
            OutboundMessage.created_at > now - timedelta(seconds=min_gap_seconds),
        )
        q = q.where(OutboundMessage.event_id == event_id) if event_id else q
        q = q.where(OutboundMessage.org_id == org_id) if org_id else q
        if db.scalar(q.limit(1)):
            return "too_soon"
    db.add(
        OutboundMessage(
            org_id=org_id,
            event_id=event_id,
            kind=kind,
            to_email=address,
            subject=mailer.clean_header(subject, mailer.MAX_SUBJECT_CHARS),
            body=body[: mailer.MAX_BODY_CHARS],
            unsubscribe_url=unsubscribe_url,
            dedupe_key=dedupe_key,
            next_attempt_at=now,
            created_at=now,
        )
    )
    db.flush()
    return "queued"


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
    if session is not None and row.event_id is not None:
        # Phase 18: the row is deleted after two weeks; the outcome is kept as a daily number
        metrics.bump(
            session, row.event_id, now.astimezone(UTC).date(), metrics.mail_metric(row.kind, state, code)
        )
    row.body = row.unsubscribe_url = None  # a one-time link must not outlive the message
    row.leased_at = None
    if state == "sent":
        row.sent_at = now


def deliver_due(db: Session, *, now: datetime | None = None, send=None, limit: int = BATCH) -> int:
    """Send what is due. Returns the number of messages that were sent. `send` is replaceable so tests
    can fake the server."""
    global _paused_until
    send = send or mailer.send
    if not mailer.configured() or time.monotonic() < _paused_until:
        return 0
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
            .where(OutboundMessage.state == "queued", OutboundMessage.next_attempt_at <= now)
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
            msg = mailer.build_message(
                to=row.to_email,
                subject=row.subject,
                body=row.body or "",
                unsubscribe_url=row.unsubscribe_url,
            )
            send(msg)
        except mailer.MailError as e:
            giving_up = e.permanent or row.attempts >= MAX_ATTEMPTS
            if giving_up:
                _finish(row, "failed", now, e.code)
            else:
                row.state, row.failure_code, row.leased_at = "queued", e.code, None
                row.next_attempt_at = now + timedelta(
                    seconds=BACKOFF_SECONDS[min(row.attempts, len(BACKOFF_SECONDS)) - 1]
                )
            log.info("mail %s failed (%s)%s", row.kind, e.code, " - gave up" if giving_up else "")
            if e.code in ("smtp_connect", "smtp_timeout", "smtp_tls"):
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
