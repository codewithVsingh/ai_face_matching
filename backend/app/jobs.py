"""PostgreSQL job queue.

* enqueue() is idempotent (unique dedupe_key) and is called inside the caller's transaction, so a
  job exists if and only if the state change that needs it was committed (outbox pattern).
* lease_next() takes one runnable job with FOR UPDATE SKIP LOCKED, so any number of workers can
  run concurrently without double-processing. A worker that dies simply lets its lease expire.
* Delivery is at-least-once: handlers must be idempotent (they are: derivatives are overwritten,
  embeddings are replaced).
* Every lease carries a fresh `lease_token`. A worker whose lease expired and was taken over by
  another can neither commit its work nor record a result: `succeed`/`fail` are guarded by the token
  and `holds_lease` is checked right before the worker commits (fencing).
* Per-tenant fairness (opt-in, default off): with `job_max_running_per_org` = N a workspace never
  holds more than N live leases, so one tenant's backlog cannot occupy every worker.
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
           failure_code = coalesce(failure_code, 'lease_expired'), finished_at = now(),
           lease_token = NULL, updated_at = now()
     WHERE state = 'leased' AND lease_expires_at < now() AND attempts >= max_attempts
    """
)

_LEASE_SQL = text(
    """
    UPDATE processing_job
       SET state = 'leased', leased_by = :worker, lease_token = gen_random_uuid(),
           lease_expires_at = now() + make_interval(secs => :lease),
           attempts = attempts + 1, started_at = now(), updated_at = now()
     WHERE id = (
            SELECT j.id FROM processing_job j
             WHERE ((j.state = 'queued' AND j.run_at <= now())
                OR (j.state = 'leased' AND j.lease_expires_at < now() AND j.attempts < j.max_attempts))
               AND (:per_org = 0 OR (SELECT count(*) FROM processing_job r
                     WHERE r.org_id = j.org_id AND r.state = 'leased'
                       AND r.lease_expires_at > now()) < :per_org)
             ORDER BY j.run_at, j.id
             FOR UPDATE OF j SKIP LOCKED
             LIMIT 1)
    RETURNING id
    """
)


def lease_next(db: Session, worker_id: str) -> ProcessingJob | None:
    """Claim the next runnable job (commits the claim). None if nothing is due."""
    db.execute(_REAP_SQL)
    settings = get_settings()
    job_id = db.execute(
        _LEASE_SQL,
        {
            "worker": worker_id,
            "lease": settings.job_lease_seconds,
            "per_org": settings.job_max_running_per_org,
        },
    ).scalar()
    db.commit()
    if job_id is None:
        return None
    job = db.get(ProcessingJob, job_id, populate_existing=True)
    if job is not None:
        # The fence is remembered on the Python object, NOT read back from the row: a rollback or a
        # refresh would otherwise reload whatever token the row holds NOW (the replacement worker's)
        # and make a stale worker look like the current holder.
        job._fence = job.lease_token  # type: ignore[attr-defined]
    return job


def _tok(job: ProcessingJob):
    """The lease token this worker was given when it leased `job` (see lease_next)."""
    return getattr(job, "_fence", None) or job.lease_token


def holds_lease(db: Session, job: ProcessingJob) -> bool:
    """Still the current lease holder? Locks the row, so a takeover waits for this transaction."""
    return (
        db.execute(
            text(
                "SELECT 1 FROM processing_job WHERE id = :id AND state = 'leased' "
                "AND lease_token = :tok FOR UPDATE"
            ),
            {"id": job.id, "tok": _tok(job)},
        ).first()
        is not None
    )


def heartbeat(db: Session, job: ProcessingJob) -> bool:
    """Extend the lease from a separate short transaction (the handler's own one stays open).
    False when the lease was already taken over: the caller must stop."""
    with db.get_bind().begin() as conn:
        res = conn.execute(
            text(
                "UPDATE processing_job SET lease_expires_at = now() + make_interval(secs => :lease) "
                "WHERE id = :id AND state = 'leased' AND lease_token = :tok"
            ),
            {"lease": get_settings().job_lease_seconds, "id": job.id, "tok": _tok(job)},
        )
    return res.rowcount == 1


def succeed(db: Session, job: ProcessingJob) -> bool:
    res = db.execute(
        update(ProcessingJob)
        .where(ProcessingJob.id == job.id, ProcessingJob.lease_token == _tok(job))
        .values(
            state="succeeded",
            lease_expires_at=None,
            lease_token=None,
            last_error=None,
            failure_code=None,
            finished_at=text("now()"),
            updated_at=text("now()"),
        )
    )
    return res.rowcount == 1


def fail(
    db: Session, job: ProcessingJob, error: str, *, retryable: bool, code: str = "processing_error"
) -> bool:
    """Record a failure. Returns True if the job will be retried, False if it is now terminal.
    Only the current lease holder may record a failure."""
    error = error[:2000]
    if retryable and job.attempts < job.max_attempts:
        # exponential backoff: 10 s, 40 s, 160 s ...
        db.execute(
            text(
                """UPDATE processing_job SET state = 'queued', leased_by = NULL, lease_token = NULL,
                   lease_expires_at = NULL, last_error = :err, failure_code = :code, updated_at = now(),
                   run_at = now() + make_interval(secs => :delay)
                   WHERE id = :id AND lease_token = :tok"""
            ),
            {
                "err": error,
                "code": code,
                "delay": 10 * 4 ** (job.attempts - 1),
                "id": job.id,
                "tok": _tok(job),
            },
        )
        return True
    db.execute(
        update(ProcessingJob)
        .where(ProcessingJob.id == job.id, ProcessingJob.lease_token == _tok(job))
        .values(
            state="failed",
            lease_expires_at=None,
            lease_token=None,
            last_error=error,
            failure_code=code,
            finished_at=text("now()"),
            updated_at=text("now()"),
        )
    )
    return False
