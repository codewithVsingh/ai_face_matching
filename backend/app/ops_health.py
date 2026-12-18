"""Is the background worker alive? (22.7, P10-5)

The worker writes a heartbeat every few seconds. If the newest one is older than `STALE_SECONDS` the
platform administrators are e-mailed once ("down"); when a heartbeat returns they are told once ("back").
A server whose worker never ran is not reported here (the go-live checklist covers a first start), only one
that ran and stopped. The check is run by the API process, because the worker cannot report its own death.
"""

from __future__ import annotations

import logging
import threading
import time
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app import outbox
from app.billing import invoices
from app.models import User, WorkerHeartbeat

log = logging.getLogger("afm.health")
STALE_SECONDS = 300
EVERY_SECONDS = 60


def _admins(db: Session) -> list[str]:
    return [e for e in db.scalars(select(User.email).where(User.is_platform_admin.is_(True), User.is_active.is_(True))) if e]


def check(db: Session, now: datetime | None = None) -> str:
    """Compare the newest heartbeat with now and tell the administrators about a change. Returns the
    outcome: `ok`, `down` (just went down), `still_down`, `back` (just recovered) or `unknown` (no worker ever seen)."""
    now = now or datetime.now(UTC)
    seen = db.scalar(select(func.max(WorkerHeartbeat.seen_at)))
    if seen is None:
        return "unknown"
    setting = invoices.platform_settings(db)
    silent = now - seen > timedelta(seconds=STALE_SECONDS)
    if silent and setting.worker_alert_state != "down":
        for email in _admins(db):
            outbox.enqueue(
                db, kind="ops.worker_down", to_email=email, subject="The EventLens worker has stopped",
                body=f"No heartbeat from the background worker since {seen:%Y-%m-%d %H:%M} UTC. Photos are not being processed and queued mail is not being sent until it runs again.",
                dedupe_key=f"ops.worker_down.{seen:%Y%m%d%H%M}", metered=False, urgent=True, now=now,
            )
        setting.worker_alert_state, setting.worker_alert_at = "down", now
        db.commit()
        return "down"
    if silent:
        return "still_down"
    if setting.worker_alert_state == "down":
        for email in _admins(db):
            outbox.enqueue(
                db, kind="ops.worker_back", to_email=email, subject="The EventLens worker is running again",
                body="The background worker is sending heartbeats again.", dedupe_key=f"ops.worker_back.{seen:%Y%m%d%H%M}",
                metered=False, urgent=True, now=now,
            )
        setting.worker_alert_state, setting.worker_alert_at = "ok", now
        db.commit()
        return "back"
    return "ok"


def watch(stop: threading.Event) -> None:  # pragma: no cover - a loop around check()
    """Run `check` every minute in the API process; only one API process acts at a time."""
    from app.db import SessionLocal

    while not stop.wait(EVERY_SECONDS):
        try:
            with SessionLocal() as db:
                if db.scalar(text("SELECT pg_try_advisory_lock(7001)")):
                    try:
                        check(db)
                    finally:
                        db.execute(text("SELECT pg_advisory_unlock(7001)"))
                        db.commit()
        except Exception:
            log.exception("worker health check failed")
            time.sleep(1)
