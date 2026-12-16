"""Durable daily counters (Phase 18): numbers for things that are not otherwise kept long enough
to be measured. Today that is only e-mail delivery (the outbox deletes finished rows after two
weeks). A counter is a whole number for one event and one UTC day - never a person or an address."""

from __future__ import annotations

import uuid
from datetime import date

from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.models import EventMetricDay


def bump(db: Session, event_id: uuid.UUID, day: date, metric: str, n: int = 1) -> None:
    """Add `n` to a counter (created on first use). Safe under concurrent workers; the caller commits."""
    stmt = insert(EventMetricDay).values(event_id=event_id, day=day, metric=metric, value=n)
    db.execute(
        stmt.on_conflict_do_update(
            index_elements=[EventMetricDay.event_id, EventMetricDay.day, EventMetricDay.metric],
            set_={"value": EventMetricDay.value + n},
        )
    )


def mail_metric(kind: str, state: str, code: str | None) -> str:
    """`mail.<sent|failed|expired>.<family>`: the family is the part of the mail kind before the
    first dot (`guest`, `invitation`, ...), so the numbers stay meaningful without listing every kind."""
    outcome = "sent" if state == "sent" else ("expired" if code == "expired" else "failed")
    return f"mail.{outcome}.{kind.split('.', 1)[0]}"
