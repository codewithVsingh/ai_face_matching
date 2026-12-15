"""Deletion tombstones: prove that something was deleted and make sure its files really go.

Deleting rows and deleting stored files cannot be one atomic step. The order used here keeps the
failure mode safe:

1. In ONE database transaction: write the tombstone (with the list of stored files) and delete
   the rows. If anything fails, neither happens.
2. After the commit: try to delete the files (`run`). Whatever could not be deleted stays in the
   tombstone and the worker's periodic `sweep` retries it with backoff, forever, until it is gone.

So a crash or a storage outage can delay removal but can never leave files that nothing remembers,
and the tombstone is the evidence that the deletion was asked for, by whom, and when it completed.
A tombstone holds ids, counts and times only.
"""

from __future__ import annotations

import logging
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app import register
from app.models import DeletionTombstone
from app.storage.base import StorageAdapter
from app.storage.registry import resolve

log = logging.getLogger("afm.tombstones")

_BACKOFF_FIRST = timedelta(minutes=1)
_BACKOFF_MAX = timedelta(hours=6)


def entry(backend: str | None, key: str) -> str:
    """One manifest line. Legacy local files stay a bare key; anything else is `backend|key`, so
    the file is deleted from the provider it was written to (never from the current default)."""
    return key if backend in (None, "local") else f"{backend}|{key}"


def parse(item: str) -> tuple[str, str]:
    backend, sep, key = item.partition("|")
    return (backend, key) if sep else ("local", item)


def record(
    db: Session,
    *,
    org_id: uuid.UUID,
    event_id: uuid.UUID,
    kind: str,
    subject_id: uuid.UUID,
    keys: list[str],
    asset_count: int = 0,
    actor: uuid.UUID | None = None,
) -> DeletionTombstone:
    """Add a tombstone to the caller's transaction (the caller commits).

    Phase 7 (D8): the deletion is ALSO written to the external register, BEFORE the caller's
    transaction commits, so an older backup restored later cannot resurrect it. If the register
    cannot be written, this raises `RegisterError` and nothing is deleted (fail closed)."""
    if kind in ("asset", "event"):
        register.note(
            db,
            f"{kind}_deleted",
            str(subject_id),
            org_id=org_id,
            event_id=event_id,
            data={"keys": sorted(set(keys))},
        )
    tombstone = DeletionTombstone(
        org_id=org_id,
        event_id=event_id,
        kind=kind,
        subject_id=subject_id,
        deleted_by=actor,
        asset_count=asset_count,
        storage_keys=sorted(set(keys)),
        completed_at=None if keys else datetime.now(UTC),  # nothing stored: already complete
    )
    db.add(tombstone)
    db.flush()
    return tombstone


def run(db: Session, storage: StorageAdapter, tombstone: DeletionTombstone) -> bool:
    """Delete the tombstone's files. True when everything is gone (and the tombstone is closed)."""
    if tombstone.completed_at is not None:
        return True
    remaining: list[str] = []
    last_error: str | None = None
    for item in list(tombstone.storage_keys):
        backend, key = parse(item)
        try:
            # deleting a file that is already gone is not an error; an unknown/disabled provider
            # raises ProviderUnavailable and the entry simply stays until it is available again
            resolve(storage, backend).delete(key)
        except Exception as exc:  # noqa: BLE001 - any storage failure means "try again later"
            remaining.append(item)
            last_error = type(exc).__name__
            log.warning("could not delete a stored file (%s); will retry", last_error)
    now = datetime.now(UTC)
    if not remaining:
        tombstone.storage_keys = []
        tombstone.completed_at = now
        tombstone.last_error = None
        return True
    tombstone.attempts += 1
    tombstone.storage_keys = remaining
    tombstone.last_error = f"{len(remaining)} file(s) not deleted yet ({last_error})"
    delay = min(_BACKOFF_FIRST * 4 ** (tombstone.attempts - 1), _BACKOFF_MAX)
    tombstone.next_attempt_at = now + delay
    return False


def run_and_commit(db: Session, storage: StorageAdapter, tombstone_ids: list[uuid.UUID]) -> None:
    """The step right after a deleting request commits. Never raises: a failure here only means
    the sweep will do the job."""
    try:
        for tid in tombstone_ids:
            tombstone = db.get(DeletionTombstone, tid)
            if tombstone is not None:
                run(db, storage, tombstone)
        db.commit()
    except Exception:
        log.exception("could not finish file deletion right away; the sweep will retry")
        db.rollback()


def sweep(db: Session, storage: StorageAdapter, limit: int = 50) -> dict[str, int]:
    """Retry every tombstone whose files are not all gone yet. Safe to run from several workers."""
    due = db.scalars(
        select(DeletionTombstone)
        .where(
            DeletionTombstone.completed_at.is_(None),
            DeletionTombstone.next_attempt_at <= datetime.now(UTC),
        )
        .order_by(DeletionTombstone.next_attempt_at)
        .limit(limit)
        .with_for_update(skip_locked=True)
    ).all()
    done = sum(1 for t in due if run(db, storage, t))
    db.commit()
    return {"tombstones_completed": done, "tombstones_retry": len(due) - done}
