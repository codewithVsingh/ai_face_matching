"""Phase 22 (P12-5): photos scanned with earlier face settings are scanned again, automatically.

A photo records the model pair and a fingerprint of the quality gate it was indexed with. When either
no longer matches what the platform uses now (a new model, or a changed gate), the worker queues a few
photos per event per pass until all are current, so the photographer no longer has to press "Re-scan
everything". Photos indexed before this phase have no gate fingerprint; they are NOT treated as stale
(there is nothing to compare), and get a fingerprint the next time they are scanned. Nothing biometric
is read here: only the model keys and gate numbers stored next to each photo."""

from __future__ import annotations

import hashlib
import json
import uuid
from dataclasses import asdict

from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session

from app import delivery
from app.audit import audit
from app.faces.quality import QualityConfig
from app.faces.registry import DEFAULT_DETECTOR, DEFAULT_EMBEDDER
from app.models import Event, MediaAsset

BATCH_PER_EVENT = 100
EVENTS_PER_PASS = 50


def current_models() -> str:
    return f"{DEFAULT_DETECTOR.key}+{DEFAULT_EMBEDDER.key}"


def current_gate() -> str:
    """A short fingerprint of the quality gate (the numbers that decide which faces are kept)."""
    raw = json.dumps(asdict(QualityConfig()), sort_keys=True).encode()
    return "g1:" + hashlib.sha256(raw).hexdigest()[:12]


def stale_clause():
    """Photos indexed with other models, or with a gate we can tell is different."""
    return and_(
        MediaAsset.face_index_models.is_not(None),
        or_(
            MediaAsset.face_index_models != current_models(),
            and_(
                MediaAsset.face_index_gate.is_not(None),
                MediaAsset.face_index_gate != current_gate(),
            ),
        ),
    )


def stale_count(db: Session, event_id: uuid.UUID) -> int:
    return (
        db.scalar(
            select(func.count()).where(
                *delivery.ready_photos(event_id),
                MediaAsset.faces_excluded_at.is_(None),
                stale_clause(),
            )
        )
        or 0
    )


def sweep(db: Session) -> dict[str, int]:
    """One bounded pass. Photos already waiting for a scan are skipped, so passes never pile up."""
    queued = events_touched = 0
    st = delivery.state_expr()
    event_ids = db.scalars(
        select(Event.id)
        .where(Event.state == "active", Event.face_search_enabled.is_(True))
        .order_by(Event.id)
        .limit(EVENTS_PER_PASS * 10)
    ).all()
    for event_id in event_ids:
        if events_touched >= EVENTS_PER_PASS:
            break
        rows = db.scalars(
            select(MediaAsset)
            .where(
                *delivery.ready_photos(event_id),
                MediaAsset.faces_excluded_at.is_(None),
                stale_clause(),
                st != "waiting",
            )
            .limit(BATCH_PER_EVENT)
        ).all()
        if not rows:
            continue
        n = delivery.enqueue_scans(db, rows)
        if n:
            events_touched += 1
            queued += n
            ev = db.get(Event, event_id)
            audit(
                db, "event.ai.auto_rescan", org_id=ev.org_id, event_id=event_id, actor=None,
                object_type="event", object_id=event_id, queued=n, reason="settings_changed",
            )  # fmt: skip
    db.commit()
    return {"events": events_touched, "queued": queued}
