"""AI delivery health for one event (Phase 12): how many photos face matching has covered, which
ones need attention and what guests get out of it.

Everything here is derived from rows that already exist (photo face counters, the indexing jobs,
the audit log); nothing biometric is read or returned. A photo is in exactly ONE state, checked in
this order (the first that applies wins):

  excluded      the photographer opted the photo out of face matching
  waiting       an indexing job is queued or running for it
  failed        the last indexing job failed for good and the photo was never scanned
  unscanned     ready, never scanned, nothing queued (e.g. uploaded while matching was off)
  no_face       scanned, no face found
  no_usable     faces found, none good enough to match (too small, blurry, turned away)
  partial       some faces found but not all were good enough
  scanned       every detected face is searchable
"""

from __future__ import annotations

import time
import uuid
from collections.abc import Iterable

from sqlalchemy import Select, and_, case, exists, func, select
from sqlalchemy.orm import Session

from app import jobs
from app.config import get_settings
from app.faces.embedder import DEFAULT_MATCH_THRESHOLD
from app.faces.quality import QualityConfig
from app.faces.registry import DEFAULT_EMBEDDER
from app.models import AuditEvent, ConsentRecord, Event, FaceEmbedding, MediaAsset, ProcessingJob

STATES = (
    "excluded",
    "waiting",
    "failed",
    "unscanned",
    "no_face",
    "no_usable",
    "partial",
    "scanned",
)
ATTENTION = ("failed", "unscanned", "no_face", "no_usable", "partial", "excluded")
MAX_RESCAN = 2000

REASONS = {
    "excluded": "Excluded from face matching, so guests are never matched to it.",
    "waiting": "Waiting to be scanned.",
    "failed": "The scan failed.",
    "unscanned": "Not scanned yet.",
    "no_face": "No face was found in this photo.",
    "no_usable": "Faces were found but none was clear enough to match (too small, blurry or turned away).",
    "partial": "Some faces were too small, blurry or turned away to match.",
    "scanned": "Every detected face can be matched.",
}


def _job_exists(*states: str):
    return exists().where(
        ProcessingJob.asset_id == MediaAsset.id,
        ProcessingJob.kind == jobs.INDEX_FACES,
        ProcessingJob.state.in_(states),
    )


def state_expr():
    """The SQL CASE that classifies a ready photo (see the module docstring for the order)."""
    return case(
        (MediaAsset.faces_excluded_at.is_not(None), "excluded"),
        (_job_exists("queued", "leased"), "waiting"),
        (and_(MediaAsset.faces_detected.is_(None), _job_exists("failed")), "failed"),
        (MediaAsset.faces_detected.is_(None), "unscanned"),
        (MediaAsset.faces_detected == 0, "no_face"),
        (MediaAsset.faces_indexed == 0, "no_usable"),
        (MediaAsset.faces_indexed < MediaAsset.faces_detected, "partial"),
        else_="scanned",
    )


def ready_photos(event_id: uuid.UUID) -> list:
    """Photos that count: processed and not in the trash."""
    return [
        MediaAsset.event_id == event_id,
        MediaAsset.status == "ready",
        MediaAsset.deleted_at.is_(None),
    ]


def counts(db: Session, event_id: uuid.UUID) -> dict[str, int]:
    st = state_expr()
    rows = db.execute(select(st, func.count()).where(*ready_photos(event_id)).group_by(st)).all()
    out = dict.fromkeys(STATES, 0)
    for name, n in rows:
        out[name] = n
    return out


def not_processed(db: Session, event_id: uuid.UUID) -> int:
    """Uploaded but still being prepared: face matching cannot start before the photo is ready."""
    return (
        db.scalar(
            select(func.count()).where(
                MediaAsset.event_id == event_id,
                MediaAsset.status.in_(("uploaded", "processing")),
                MediaAsset.deleted_at.is_(None),
            )
        )
        or 0
    )


def readiness(
    enabled: bool, state: str, c: dict[str, int], pending: int, faces: int = 0
) -> dict[str, str | int]:
    """One plain verdict for the photographer. Counts, not percentages, so nothing is hidden."""
    if state != "active":
        return {
            "verdict": "archived",
            "text": "This event is archived and holds no face data.",
            "n": 0,
        }
    if not enabled:
        return {"verdict": "off", "text": "Face matching is off for this event.", "n": 0}
    total = sum(c.values()) + pending
    if total == 0:
        return {"verdict": "empty", "text": "No photos yet.", "n": 0}
    scanning = c["waiting"] + pending
    if scanning:
        return {
            "verdict": "scanning",
            "text": f"{scanning} photo{'s' if scanning != 1 else ''} still being prepared or scanned. "
            "Guests who search now may miss them.",
            "n": scanning,
        }
    attention = c["failed"] + c["unscanned"]
    if attention:
        return {
            "verdict": "attention",
            "text": f"{attention} photo{'s' if attention != 1 else ''} could not be scanned. Re-scan them.",
            "n": attention,
        }
    if faces == 0:
        n = sum(c.values())
        return {
            "verdict": "attention",
            "text": "No photo has a searchable face yet, so guests will not find anything. "
            "Open Needs attention to see why, or upload photos with clear faces.",
            "n": n,
        }
    return {
        "verdict": "ready",
        "text": "Every photo has been scanned. Guests can find their photos.",
        "n": 0,
    }


def thresholds() -> dict[str, float | int]:
    """What the search and the quality gate are using right now (read-only, untuned: see D1)."""
    s = get_settings()
    q = QualityConfig()
    return {
        "match_threshold": s.match_threshold
        if s.match_threshold is not None
        else DEFAULT_MATCH_THRESHOLD,
        "people_threshold": s.people_threshold,
        "min_face_px": q.min_face_px,
        "min_det_score": q.min_det_score,
        "max_yaw_ratio": q.max_yaw_ratio,
        "min_sharpness": q.min_sharpness,
    }


def face_count(db: Session, event_id: uuid.UUID) -> int:
    return (
        db.scalar(
            select(func.count())
            .select_from(FaceEmbedding)
            .join(
                MediaAsset,
                and_(MediaAsset.id == FaceEmbedding.asset_id, MediaAsset.event_id == event_id),
            )
            .where(FaceEmbedding.event_id == event_id, MediaAsset.deleted_at.is_(None))
        )
        or 0
    )


MIN_SEARCHES_FOR_RATE = 20  # below this a percentage of searches says nothing (Phase 18)


def guest_results(db: Session, event: Event) -> dict[str, int | bool]:
    """What guests got out of it, as counts only (no person, no selfie, no photo ids). A search
    that returned nothing is counted from the audit row written for every search. A staff preview is
    not a guest and is left out. For dates and links see the Analytics tab."""
    searches = func.count()
    empty = func.count().filter(AuditEvent.meta["result_count"].astext == "0")
    s, zero = db.execute(
        select(searches, empty).where(
            AuditEvent.event_id == event.id,
            AuditEvent.action == "guest.search",
            AuditEvent.meta["preview"].astext.is_(None),
        )
    ).one()
    given = db.scalar(
        select(func.count()).select_from(ConsentRecord).where(ConsentRecord.event_id == event.id)
    )
    withdrawn = db.scalar(
        select(func.count())
        .select_from(ConsentRecord)
        .where(ConsentRecord.event_id == event.id, ConsentRecord.withdrawn_at.is_not(None))
    )
    return {
        "searches": s,
        "searches_with_results": s - zero,
        "searches_without_results": zero,
        "consents_given": given or 0,
        "consents_withdrawn": withdrawn or 0,
        # Phase 18 (P12-7): the "many searches found nothing" note needs enough searches to mean anything
        "enough_data": s >= MIN_SEARCHES_FOR_RATE,
    }


def attention_filter(state: str | None):
    st = state_expr()
    return st.in_(ATTENTION) if state is None else st == state


def attention_query(event_id: uuid.UUID, state: str | None) -> Select:
    q = select(MediaAsset, state_expr().label("state")).where(
        *ready_photos(event_id), attention_filter(state)
    )
    return q.order_by(MediaAsset.created_at.desc(), MediaAsset.id)


def attention_count(db: Session, event_id: uuid.UUID, state: str | None) -> int:
    return (
        db.scalar(select(func.count()).where(*ready_photos(event_id), attention_filter(state))) or 0
    )


def last_errors(db: Session, asset_ids: Iterable[uuid.UUID]) -> dict[uuid.UUID, str]:
    """Why the last scan failed, for the photos shown. Error text is trimmed and never a path."""
    ids = list(asset_ids)
    if not ids:
        return {}
    rows = db.execute(
        select(ProcessingJob.asset_id, ProcessingJob.failure_code)
        .where(
            ProcessingJob.asset_id.in_(ids),
            ProcessingJob.kind == jobs.INDEX_FACES,
            ProcessingJob.state == "failed",
        )
        .order_by(ProcessingJob.id)
    ).all()
    return {a: (code or "processing_error") for a, code in rows}


def enqueue_scans(db: Session, assets: Iterable[MediaAsset], generation: int | None = None) -> int:
    """Queue a face scan for each photo under a NEW generation key (so an older finished job does
    not block it). Returns how many were newly queued."""
    gen = time.time_ns() if generation is None else generation
    n = 0
    for a in assets:
        if jobs.enqueue(
            db, jobs.INDEX_FACES, a, jobs.index_faces_key(a.id, DEFAULT_EMBEDDER.key, gen)
        ):
            n += 1
    return n
