"""PostgreSQL job queue.

* enqueue() is idempotent (unique dedupe_key) and is called inside the caller's transaction, so a
  job exists if and only if the state change that needs it was committed (outbox pattern).
* lease_next() takes one runnable job with FOR UPDATE SKIP LOCKED, so any number of workers can
  run concurrently without double-processing. A worker that dies simply lets its lease expire.
* Delivery is at-least-once: handlers must be idempotent (they are: derivatives are overwritten,
  embeddings are replaced).
"""

from __future__ import annotations

import uuid

from sqlalchemy import text, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import MediaAsset, ProcessingJob

PROCESS_ASSET = "process_asset"
INDEX_FACES = "index_faces"


def enqueue(db: Session, kind: str, asset: MediaAsset, dedupe_key: str) -> bool:
    """Insert a job unless an identical one already exists. Returns True if newly queued."""
    stmt = (
        insert(ProcessingJob)
        .values(
            kind=kind,
            dedupe_key=dedupe_key,
            org_id=asset.org_id,
            event_id=asset.event_id,
            asset_id=asset.id,
            max_attempts=get_settings().job_max_attempts,
        )
        .on_conflict_do_nothing(index_elements=["dedupe_key"])
        .returning(ProcessingJob.id)
    )
    return db.execute(stmt).scalar() is not None


def process_asset_key(asset_id: uuid.UUID) -> str:
    return f"{PROCESS_ASSET}:{asset_id}:v{get_settings().pipeline_version}"


def index_faces_key(asset_id: uuid.UUID, embedder_key: str, generation: int = 0) -> str:
    return f"{INDEX_FACES}:{asset_id}:{embedder_key}:g{generation}"


_REAP_SQL = text(
    """
    UPDATE processing_job
       SET state = 'failed', last_error = coalesce(last_error, 'lease expired too many times'),
           updated_at = now()
     WHERE state = 'leased' AND lease_expires_at < now() AND attempts >= max_attempts
    """
)

_LEASE_SQL = text(
    """
    UPDATE processing_job
       SET state = 'leased', leased_by = :worker,
           lease_expires_at = now() + make_interval(secs => :lease),
           attempts = attempts + 1, updated_at = now()
     WHERE id = (
            SELECT id FROM processing_job
             WHERE (state = 'queued' AND run_at <= now())
                OR (state = 'leased' AND lease_expires_at < now() AND attempts < max_attempts)
             ORDER BY run_at, id
             FOR UPDATE SKIP LOCKED
             LIMIT 1)
    RETURNING id
    """
)


def lease_next(db: Session, worker_id: str) -> ProcessingJob | None:
    """Claim the next runnable job (commits the claim). None if nothing is due."""
    db.execute(_REAP_SQL)
    job_id = db.execute(
        _LEASE_SQL, {"worker": worker_id, "lease": get_settings().job_lease_seconds}
    ).scalar()
    db.commit()
    return db.get(ProcessingJob, job_id, populate_existing=True) if job_id is not None else None


def succeed(db: Session, job: ProcessingJob) -> None:
    db.execute(
        update(ProcessingJob)
        .where(ProcessingJob.id == job.id)
        .values(state="succeeded", lease_expires_at=None, last_error=None, updated_at=text("now()"))
    )


def fail(db: Session, job: ProcessingJob, error: str, *, retryable: bool) -> bool:
    """Record a failure. Returns True if the job will be retried, False if it is now terminal."""
    error = error[:2000]
    if retryable and job.attempts < job.max_attempts:
        # exponential backoff: 10 s, 40 s, 160 s ...
        db.execute(
            text(
                """UPDATE processing_job SET state = 'queued', leased_by = NULL,
                   lease_expires_at = NULL, last_error = :err, updated_at = now(),
                   run_at = now() + make_interval(secs => :delay) WHERE id = :id"""
            ),
            {"err": error, "delay": 10 * 4 ** (job.attempts - 1), "id": job.id},
        )
        return True
    db.execute(
        update(ProcessingJob)
        .where(ProcessingJob.id == job.id)
        .values(state="failed", lease_expires_at=None, last_error=error, updated_at=text("now()"))
    )
    return False
