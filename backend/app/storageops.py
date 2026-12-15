"""Storage operations (Phase 6.4): cleanup of orphans, provider-to-provider migration with
checkpoints, and queue statistics. Everything here is a plain function over a session and a
registry so it is unit-tested against real local-disk and S3-compatible stores; `afm storage ...`
(app/cli.py) is a thin wrapper.

Safety rules that hold for every function in this module:

* DRY RUN IS THE DEFAULT. Nothing is deleted or switched unless the caller passes ``apply=True``.
* Deletion is limited to the managed prefix (``v1/``): objects this application named itself. A key
  outside it (a foreign file in a shared bucket, a legacy local file) is counted, never touched.
* An object younger than the grace period is never an orphan: it may be an upload or a derivative
  that has not been recorded yet.
* Before each deletion the references are checked AGAIN (a second, independent query), because a
  listing can be minutes old by the time its last page is processed.
* A migration never deletes its source. Switching the database to the new provider is a separate,
  explicit step (``cutover``) and can be undone (``rollback``) as long as the source is kept.
* No signed URL, credential or file name is ever returned or logged: only provider ids, opaque keys
  (ids and random tokens), counts and sizes.
"""

from __future__ import annotations

import hashlib
import logging
import os
import tempfile
import time
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select, text, update
from sqlalchemy.orm import Session

from app import jobs, tombstones
from app.audit import audit
from app.models import (
    UPLOAD_ACTIVE_STATES,
    DeletionTombstone,
    ExportJob,
    MediaAsset,
    Organization,
    ProcessingJob,
    StorageMigration,
    StorageMigrationItem,
    StorageObject,
    UploadSession,
)
from app.storage.base import (
    AlreadyExists,
    ObjectNotFound,
    StorageError,
)
from app.storage.registry import StorageRegistry

log = logging.getLogger("afm.storageops")

MANAGED_PREFIX = "v1/"
STAGING_PREFIX = "v1/staging/"
SAMPLE = 10  # keys shown per category (the full list would be noise, and a larger leak surface)


# ---- orphan cleanup -----------------------------------------------------------------------------
@dataclass
class CleanupReport:
    provider: str
    dry_run: bool
    examined: int = 0
    unmanaged: int = 0  # outside the managed prefix: never touched
    too_young: int = 0
    referenced: int = 0
    orphan_objects: int = 0
    orphan_staging: int = 0
    orphan_bytes: int = 0
    deleted: int = 0
    skipped_on_recheck: int = 0
    stale_multipart: int = 0
    multipart_aborted: int = 0
    errors: int = 0
    legacy_unreferenced: int = 0  # report only (legacy local layout)
    samples: dict[str, list[str]] = field(default_factory=dict)

    def sample(self, category: str, key: str) -> None:
        bucket = self.samples.setdefault(category, [])
        if len(bucket) < SAMPLE:
            bucket.append(key)

    def as_dict(self) -> dict:
        return {k: v for k, v in self.__dict__.items()}


def _pending_tombstone_entries(db: Session) -> set[tuple[str, str]]:
    """Keys a deletion manifest is still going to remove: not orphans, just not deleted yet."""
    pending: set[tuple[str, str]] = set()
    rows = db.scalars(
        select(DeletionTombstone.storage_keys).where(DeletionTombstone.completed_at.is_(None))
    )
    for keys in rows:
        for item in keys or []:
            pending.add(tombstones.parse(item))
    return pending


def _referenced(db: Session, backend: str, keys: list[str]) -> set[str]:
    """Which of these keys does the database still point at (in any role)?"""
    if not keys:
        return set()
    found = set(
        db.scalars(
            select(StorageObject.key).where(
                StorageObject.backend == backend, StorageObject.key.in_(keys)
            )
        )
    )
    found |= set(
        db.scalars(
            select(UploadSession.staging_key).where(
                UploadSession.provider == backend,
                UploadSession.staging_key.in_(keys),
                UploadSession.state.in_(UPLOAD_ACTIVE_STATES),
            )
        )
    )
    found |= set(
        db.scalars(
            select(ExportJob.storage_key).where(
                func.coalesce(ExportJob.storage_backend, "local") == backend,
                ExportJob.storage_key.in_(keys),
                ExportJob.state.in_(("queued", "running", "ready")),
            )
        )
    )
    return found


def cleanup(
    db: Session,
    registry: StorageRegistry,
    *,
    provider: str,
    grace: timedelta = timedelta(hours=24),
    apply: bool = False,
    include_multipart: bool = True,
    legacy_report: bool = False,
    limit: int | None = None,
    now: datetime | None = None,
    org_id: uuid.UUID | None = None,
) -> CleanupReport:
    """Find (and with ``apply=True`` remove) objects the database no longer knows about.

    ``org_id`` limits the sweep to one workspace's keys (canonical and staging).

    ``legacy_report`` additionally counts unreferenced files in the legacy local layout. That layout
    is report-only: its keys are not random, so a mistaken reference check could not be re-created."""
    now = now or datetime.now(UTC)
    store = registry.for_backend(provider)
    report = CleanupReport(provider=provider, dry_run=not apply)
    pending = _pending_tombstone_entries(db)
    cutoff = now - grace

    prefixes = (
        [f"{MANAGED_PREFIX}{org_id}/", f"{STAGING_PREFIX}{org_id}/"] if org_id else [MANAGED_PREFIX]
    )
    token: str | None = None
    for prefix in prefixes:
        token = None
        while True:
            page = store.list_objects(prefix, limit=500, token=token)
            keys = [m.key for m in page.keys]
            refs = _referenced(db, provider, keys)
            for meta in page.keys:
                report.examined += 1
                if limit is not None and report.examined > limit:
                    break
                key = meta.key
                if not key.startswith(MANAGED_PREFIX):
                    report.unmanaged += 1
                    continue
                if meta.last_modified is None or meta.last_modified > cutoff:
                    report.too_young += 1
                    continue
                if key in refs or (provider, key) in pending:
                    report.referenced += 1
                    continue
                staging = key.startswith(STAGING_PREFIX)
                report.orphan_staging += staging
                report.orphan_objects += not staging
                report.orphan_bytes += meta.size
                report.sample("staging" if staging else "object", key)
                if not apply:
                    continue
                if _referenced(db, provider, [key]) or (
                    provider,
                    key,
                ) in _pending_tombstone_entries(db):
                    report.skipped_on_recheck += 1  # became referenced since the listing
                    continue
                try:
                    store.delete_all_versions(key)
                    report.deleted += 1
                except StorageError:
                    report.errors += 1
                    log.warning("cleanup could not delete an orphan (%s)", key, exc_info=True)
            token = page.next_token
            if token is None or (limit is not None and report.examined >= limit):
                break

    if legacy_report and provider == "local":
        report.legacy_unreferenced = _legacy_unreferenced(db, store, report, cutoff)

    if include_multipart and store.capabilities.multipart:
        active = set(
            db.scalars(
                select(UploadSession.staging_key).where(
                    UploadSession.provider == provider,
                    UploadSession.state.in_(UPLOAD_ACTIVE_STATES),
                )
            )
        )
        for up in store.list_multipart_uploads(
            f"{STAGING_PREFIX}{org_id}/" if org_id else STAGING_PREFIX
        ):
            if up.key in active or up.initiated is None or up.initiated > cutoff:
                continue
            report.stale_multipart += 1
            report.sample("multipart", up.key)
            if apply:
                try:
                    store.abort_multipart(up.key, up.upload_id)
                    report.multipart_aborted += 1
                except StorageError:
                    report.errors += 1
    if apply:
        audit(
            db,
            "storage.cleanup",
            object_type="storage",
            object_id=provider,
            deleted=report.deleted,
            multipart_aborted=report.multipart_aborted,
        )
        db.commit()
    return report


def _legacy_unreferenced(db: Session, store, report: CleanupReport, cutoff: datetime) -> int:
    count, token = 0, None
    while True:
        page = store.list_objects("", limit=500, token=token)
        legacy = [m for m in page.keys if not m.key.startswith(MANAGED_PREFIX)]
        refs = _referenced(db, store.name, [m.key for m in legacy])
        for m in legacy:
            if m.key not in refs and m.last_modified and m.last_modified <= cutoff:
                count += 1
                report.sample("legacy_unreferenced", m.key)
        token = page.next_token
        if token is None:
            return count


# ---- re-adopting orphans after a database restore (Phase 6.5, P6-B21) ----------------------------
@dataclass
class AdoptReport:
    provider: str
    dry_run: bool
    examined: int = 0
    not_original: int = 0  # derivatives and the like: never adopted (they are regenerated)
    unmanaged: int = 0
    too_young: int = 0
    known: int = 0  # the database already has this photo
    unknown_event: int = 0  # the event itself is not in the restored database
    pending_deletion: int = 0  # a deletion manifest still lists it: must not come back
    candidates: int = 0  # (dry run) look adoptable; their bytes are read only with --apply
    adopted: int = 0
    adopted_bytes: int = 0
    unreadable: int = 0  # not a photo we accept
    duplicate: int = 0  # the same bytes already exist in that event
    errors: int = 0
    samples: dict[str, list[str]] = field(default_factory=dict)

    def sample(self, category: str, key: str) -> None:
        bucket = self.samples.setdefault(category, [])
        if len(bucket) < SAMPLE:
            bucket.append(key)

    def as_dict(self) -> dict:
        return {k: v for k, v in self.__dict__.items()}


def adopt_orphans(
    db: Session,
    registry: StorageRegistry,
    *,
    provider: str,
    grace: timedelta = timedelta(hours=24),
    apply: bool = False,
    org_id: uuid.UUID | None = None,
    event_id: uuid.UUID | None = None,
    limit: int | None = None,
    now: datetime | None = None,
) -> AdoptReport:
    """Bring photos back that exist in object storage but not in the (restored, older) database.

    Typical case: the database was restored from a dump taken before some uploads; the uploaded
    originals are still in the bucket under their managed keys. The key says which workspace, event
    and photo it belongs to; the bytes say everything else (hash, size, type, size in pixels, camera
    time). What is NOT recoverable is the file name, album and folder: the photo is named
    ``recovered-<id>.<ext>`` and sits unfiled.

    Safety:
    * DRY RUN is the default; ``apply=True`` is needed to change anything.
    * Adopted photos arrive **in the trash and hidden**. A deliberately deleted photo whose files
      were not removed yet could otherwise reappear for guests; nothing is visible until the owner
      restores it (the Trash tab, or ``POST /api/assets/{id}/restore``).
    * Only ORIGINALS of events that exist in the database are adopted; derivatives are regenerated
      by the worker after a restore; keys listed by a pending deletion manifest are skipped; the
      grace period protects an upload that is being finalized right now.
    * The bytes are re-hashed and validated like any upload; a duplicate of an existing photo of
      the same event, or a non-photo, is left alone and counted.
    """
    from app.config import get_settings
    from app.models import Event
    from app.storage.base import V1_KEY_RE

    now = now or datetime.now(UTC)
    store = registry.for_backend(provider)
    report = AdoptReport(provider=provider, dry_run=not apply)
    pending = _pending_tombstone_entries(db)
    from app import register

    registered_deleted = {r.id for r in register.load()[0] if r.kind.endswith("_deleted")}
    cutoff = now - grace
    settings = get_settings()
    prefix = f"{MANAGED_PREFIX}{org_id}/" if org_id else MANAGED_PREFIX
    if org_id and event_id:
        prefix = f"{MANAGED_PREFIX}{org_id}/{event_id}/"
    token: str | None = None
    while True:
        page = store.list_objects(prefix, limit=500, token=token)
        for meta in page.keys:
            report.examined += 1
            if limit is not None and report.examined > limit:
                return report
            key = meta.key
            if key.startswith(STAGING_PREFIX) or not V1_KEY_RE.match(key):
                report.unmanaged += 1
                continue
            _, org_s, event_s, asset_s, kind, _tok = key.split("/")
            if kind != "original":
                report.not_original += 1
                continue
            if event_id is not None and uuid.UUID(event_s) != event_id:
                continue
            if meta.last_modified is None or meta.last_modified > cutoff:
                report.too_young += 1
                continue
            if (provider, key) in pending:
                report.pending_deletion += 1
                continue
            asset_uuid = uuid.UUID(asset_s)
            if f"asset_deleted__{asset_uuid}" in registered_deleted or (
                f"event_deleted__{event_s}" in registered_deleted
            ):
                # D8: the external register says this photo/event was deleted on purpose; a file
                # that came back with an old object backup is not an orphan to rescue
                report.pending_deletion += 1
                continue
            if db.get(MediaAsset, asset_uuid) is not None or _referenced(db, provider, [key]):
                report.known += 1
                continue
            event = db.get(Event, uuid.UUID(event_s))
            if event is None or event.org_id != uuid.UUID(org_s):
                report.unknown_event += 1
                report.sample("unknown_event", key)
                continue
            if not apply:
                report.candidates += 1
                report.sample("candidate", key)
                continue
            try:
                outcome = _adopt_one(db, store, provider, key, meta, event, asset_uuid, settings)
            except StorageError:
                report.errors += 1
                log.warning("could not read an object while adopting (%s)", key, exc_info=True)
                continue
            if outcome == "adopted":
                report.adopted += 1
                report.adopted_bytes += meta.size
            elif outcome == "duplicate":
                report.duplicate += 1
            else:
                report.unreadable += 1
                report.sample("unreadable", key)
        token = page.next_token
        if token is None:
            break
    if apply and report.adopted:
        audit(
            db,
            "storage.adopt",
            object_type="storage",
            object_id=provider,
            adopted=report.adopted,
        )
        db.commit()
    return report


def _adopt_one(db, store, provider, key, meta, event, asset_id, settings) -> str:
    """Verify one stored original and register it as a trashed, hidden photo. Returns
    'adopted' | 'duplicate' | 'unreadable'."""
    from pathlib import Path

    from sqlalchemy.exc import IntegrityError

    from app import imagepolicy

    fd, name = tempfile.mkstemp(prefix="afm-adopt-", suffix=".bin")
    scratch = Path(name)
    try:
        sha, size = hashlib.sha256(), 0
        with os.fdopen(fd, "wb") as out:
            for chunk in store.iter_chunks(key):
                size += len(chunk)
                sha.update(chunk)
                out.write(chunk)
        try:
            facts = imagepolicy.inspect_file(
                scratch, settings.max_decoded_pixels, settings.max_image_frames
            )
        except imagepolicy.Rejected:
            return "unreadable"
        digest = sha.hexdigest()
        if db.scalar(
            select(MediaAsset.id).where(
                MediaAsset.event_id == event.id, MediaAsset.sha256 == digest
            )
        ):
            return "duplicate"
        ext = {"image/jpeg": "jpg", "image/png": "png", "image/webp": "webp"}[facts.content_type]
        stamp = datetime.now(UTC)
        asset = MediaAsset(
            id=asset_id,
            org_id=event.org_id,
            event_id=event.id,
            original_filename=f"recovered-{str(asset_id)[:8]}.{ext}",
            content_type=facts.content_type,
            byte_size=size,
            sha256=digest,
            status="uploaded",
            width=facts.width,
            height=facts.height,
            captured_at=facts.captured_at,
            camera_make=facts.camera_make,
            camera_model=facts.camera_model,
            exif_orientation=facts.exif_orientation,
            image_format=facts.format,
            hidden_at=stamp,
            hidden_by_trash=True,
            deleted_at=stamp,
        )
        try:
            db.add(asset)
            db.flush()
            db.add(
                StorageObject(
                    org_id=event.org_id,
                    asset_id=asset_id,
                    kind="original",
                    backend=provider,
                    bucket=getattr(store, "bucket", None),
                    key=key,
                    content_type=facts.content_type,
                    byte_size=size,
                    sha256=digest,
                    etag=getattr(meta, "etag", None),
                    checksum_source="adopt_stream_sha256",
                )
            )
            audit(
                db,
                "asset.adopt",
                org_id=event.org_id,
                event_id=event.id,
                object_type="asset",
                object_id=asset_id,
                bytes=size,
            )
            db.commit()
        except IntegrityError:
            db.rollback()
            return "duplicate"
        return "adopted"
    finally:
        scratch.unlink(missing_ok=True)


# ---- provider migration -------------------------------------------------------------------------
class MigrationError(Exception):
    pass


def plan_migration(
    db: Session,
    registry: StorageRegistry,
    *,
    org_id: uuid.UUID,
    source: str,
    dest: str,
    event_id: uuid.UUID | None = None,
) -> StorageMigration:
    """List what would move. Creates the plan only; nothing is copied."""
    registry.for_backend(source)
    registry.for_backend(dest)
    if source == dest:
        raise MigrationError("source and destination are the same provider")
    if db.get(Organization, org_id) is None:
        raise MigrationError("unknown workspace")
    q = select(StorageObject).where(StorageObject.org_id == org_id, StorageObject.backend == source)
    if event_id is not None:
        q = q.join(MediaAsset, MediaAsset.id == StorageObject.asset_id).where(
            MediaAsset.event_id == event_id
        )
    rows = db.scalars(q.order_by(StorageObject.created_at, StorageObject.id)).all()
    already = set(
        db.scalars(
            select(StorageMigrationItem.storage_object_id)
            .join(StorageMigration)
            .where(StorageMigration.state.in_(("planned", "running", "verified")))
        )
    )
    mig = StorageMigration(
        org_id=org_id, event_id=event_id, source_backend=source, dest_backend=dest, state="planned"
    )
    db.add(mig)
    db.flush()
    total = 0
    for obj in rows:
        if obj.id in already:
            continue
        db.add(
            StorageMigrationItem(
                migration_id=mig.id,
                storage_object_id=obj.id,
                src_backend=obj.backend,
                src_key=obj.key,
                src_bucket=obj.bucket,
                dst_key=obj.key,  # keys are provider-independent
                expected_sha256=obj.sha256,
                expected_bytes=obj.byte_size,
            )
        )
        total += obj.byte_size
    db.flush()
    mig.object_count = int(
        db.scalar(
            select(func.count())
            .select_from(StorageMigrationItem)
            .where(StorageMigrationItem.migration_id == mig.id)
        )
        or 0
    )
    mig.byte_count = total
    audit(
        db,
        "storage.migration.plan",
        org_id=org_id,
        object_type="storage_migration",
        object_id=mig.id,
        source=source,
        dest=dest,
        objects=mig.object_count,
    )
    db.commit()
    return mig


def _digest_stream(store, key: str) -> tuple[str, int]:
    h, n = hashlib.sha256(), 0
    for chunk in store.iter_chunks(key):
        h.update(chunk)
        n += len(chunk)
    return h.hexdigest(), n


def _copy_item(src, dst, item: StorageMigrationItem, content_type: str) -> None:
    """Copy one object through this process, verifying the digest at BOTH ends.

    The source bytes are hashed while they are read (and must equal the recorded digest, so a
    silently corrupted source is never propagated); the destination is then READ BACK and hashed
    (so we trust what it stores, not what it said it stored)."""
    h, size = hashlib.sha256(), 0
    with tempfile.SpooledTemporaryFile(max_size=32 << 20) as spool:
        for chunk in src.iter_chunks(item.src_key):
            h.update(chunk)
            size += len(chunk)
            spool.write(chunk)
        digest = h.hexdigest()
        if digest != item.expected_sha256 or size != item.expected_bytes:
            raise MigrationError("source_digest_mismatch")
        spool.seek(0)
        try:
            dst.put_stream(item.dst_key, spool, size, content_type, sha256_hex=digest)
        except AlreadyExists:
            pass  # an earlier, interrupted run wrote it: the read-back below decides
    back, back_size = _digest_stream(dst, item.dst_key)
    if back != digest or back_size != size:
        raise MigrationError("destination_digest_mismatch")


def run_migration(
    db: Session,
    registry: StorageRegistry,
    migration_id: uuid.UUID,
    *,
    batch: int = 100,
    max_attempts: int = 3,
) -> dict:
    """Copy and verify pending items, committing after every object (so a stop resumes cleanly)."""
    mig = db.get(StorageMigration, migration_id)
    if mig is None:
        raise MigrationError("unknown migration")
    if mig.state == "verified":  # nothing left to copy: running again is harmless
        return {"copied": 0, "failed": 0, "remaining": 0}
    if mig.state not in ("planned", "running", "failed"):
        raise MigrationError(f"migration is {mig.state}")
    src = registry.for_backend(mig.source_backend)
    dst = registry.for_backend(mig.dest_backend)
    mig.state = "running"
    db.commit()
    stats = {"copied": 0, "failed": 0, "remaining": 0}
    items = db.scalars(
        select(StorageMigrationItem)
        .where(
            StorageMigrationItem.migration_id == mig.id,
            StorageMigrationItem.state.in_(("pending", "failed")),
            StorageMigrationItem.attempts < max_attempts,
        )
        .order_by(StorageMigrationItem.id)
        .limit(batch)
    ).all()
    for item in items:
        obj = db.get(StorageObject, item.storage_object_id) if item.storage_object_id else None
        if obj is None or (obj.backend, obj.key) != (item.src_backend, item.src_key):
            item.state, item.error = "skipped", "object_changed_or_deleted"
            db.commit()
            continue
        item.attempts += 1
        try:
            _copy_item(src, dst, item, obj.content_type)
            item.state, item.error = "verified", None
            stats["copied"] += 1
        except (MigrationError, StorageError, ObjectNotFound) as exc:
            item.state = "failed"
            item.error = getattr(exc, "code", None) or str(exc)[:200] or type(exc).__name__
            stats["failed"] += 1
        db.commit()
    pending = int(
        db.scalar(
            select(func.count())
            .select_from(StorageMigrationItem)
            .where(
                StorageMigrationItem.migration_id == mig.id,
                StorageMigrationItem.state.in_(("pending", "failed")),
            )
        )
        or 0
    )
    stats["remaining"] = pending
    if pending == 0:
        mig.state = "verified"
    elif not db.scalar(
        select(func.count())
        .select_from(StorageMigrationItem)
        .where(
            StorageMigrationItem.migration_id == mig.id,
            StorageMigrationItem.state.in_(("pending", "failed")),
            StorageMigrationItem.attempts < max_attempts,
        )
    ):
        mig.state = "failed"  # nothing left that a retry could still move: needs an operator
    mig.updated_at = datetime.now(UTC)
    db.commit()
    return stats


def cutover(db: Session, registry: StorageRegistry, migration_id: uuid.UUID) -> int:
    """Point the database at the new provider for every verified object. The source is NOT touched.

    Compare-and-set per row: an object that changed since planning (a regenerated derivative has a
    new key) is left alone. Reads switch atomically with the commit."""
    mig = db.get(StorageMigration, migration_id)
    if mig is None or mig.state != "verified":
        raise MigrationError("a migration can be cut over only when every object is verified")
    dst = registry.for_backend(mig.dest_backend)
    switched = 0
    items = db.scalars(
        select(StorageMigrationItem).where(
            StorageMigrationItem.migration_id == mig.id, StorageMigrationItem.state == "verified"
        )
    ).all()
    for item in items:
        res = db.execute(
            update(StorageObject)
            .where(
                StorageObject.id == item.storage_object_id,
                StorageObject.backend == item.src_backend,
                StorageObject.key == item.src_key,
            )
            .values(backend=mig.dest_backend, bucket=dst.bucket, key=item.dst_key)
        )
        if res.rowcount == 1:
            item.state = "switched"
            switched += 1
        else:
            item.state, item.error = "skipped", "changed_before_cutover"
    mig.state = "cutover"
    audit(
        db,
        "storage.migration.cutover",
        org_id=mig.org_id,
        object_type="storage_migration",
        object_id=mig.id,
        switched=switched,
    )
    db.commit()
    return switched


def rollback(db: Session, registry: StorageRegistry, migration_id: uuid.UUID) -> int:
    """Point the database back at the source (which a migration never deletes)."""
    mig = db.get(StorageMigration, migration_id)
    if mig is None or mig.state != "cutover":
        raise MigrationError("only a migration that was cut over can be rolled back")
    src = registry.for_backend(mig.source_backend)
    back = 0
    items = db.scalars(
        select(StorageMigrationItem).where(
            StorageMigrationItem.migration_id == mig.id, StorageMigrationItem.state == "switched"
        )
    ).all()
    for item in items:
        if not src.exists(item.src_key):
            raise MigrationError("the source object is gone: rollback is no longer possible")
    for item in items:
        res = db.execute(
            update(StorageObject)
            .where(
                StorageObject.id == item.storage_object_id,
                StorageObject.backend == mig.dest_backend,
                StorageObject.key == item.dst_key,
            )
            .values(backend=item.src_backend, bucket=item.src_bucket, key=item.src_key)
        )
        item.state = "rolled_back" if res.rowcount == 1 else "skipped"
        back += res.rowcount
    mig.state = "rolled_back"
    audit(
        db,
        "storage.migration.rollback",
        org_id=mig.org_id,
        object_type="storage_migration",
        object_id=mig.id,
        restored=back,
    )
    db.commit()
    return back


# ---- permanent deletion -------------------------------------------------------------------------
def purge_asset(
    db: Session, asset: MediaAsset, *, actor: uuid.UUID | None, action: str = "asset.delete"
) -> uuid.UUID:
    """Delete one photo for good: lock its row, write the deletion manifest (every stored object it
    owns, on whichever provider holds it) and delete the rows, all in the CALLER's transaction.
    Returns the tombstone id; after the commit the caller runs it (`tombstones.run_and_commit`).

    The row lock comes first: a worker still writing derivatives either finishes before the file
    list is read (so its files are in the manifest) or finds the row gone and removes its own."""
    db.execute(select(MediaAsset.id).where(MediaAsset.id == asset.id).with_for_update())
    keys = [
        tombstones.entry(b, k)
        for b, k in db.execute(
            select(StorageObject.backend, StorageObject.key).where(
                StorageObject.asset_id == asset.id
            )
        )
    ]
    tombstone = tombstones.record(
        db,
        org_id=asset.org_id,
        event_id=asset.event_id,
        kind="asset",
        subject_id=asset.id,
        keys=keys,
        asset_count=1,
        actor=actor,
    )
    audit(
        db,
        action,
        org_id=asset.org_id,
        event_id=asset.event_id,
        actor=actor,
        object_type="asset",
        object_id=asset.id,
    )
    tombstone_id = tombstone.id
    db.delete(asset)  # FK cascades remove storage_object, face_embedding and queued jobs
    return tombstone_id


def purge_trashed(
    db: Session,
    registry: StorageRegistry,
    *,
    older_than: timedelta,
    apply: bool = False,
    org_id: uuid.UUID | None = None,
    now: datetime | None = None,
) -> dict:
    """Permanently delete photos that have been in the trash longer than `older_than`.

    MANUAL by design (retention decision R1: nothing is ever deleted on a schedule): this runs only
    when an operator invokes it, and is a dry run unless ``apply=True``."""
    cutoff = (now or datetime.now(UTC)) - older_than
    q = select(MediaAsset).where(
        MediaAsset.deleted_at.is_not(None), MediaAsset.deleted_at <= cutoff
    )
    if org_id is not None:
        q = q.where(MediaAsset.org_id == org_id)
    found, purged, size = 0, 0, 0
    for asset in db.scalars(q.order_by(MediaAsset.deleted_at)).all():
        found += 1
        size += asset.byte_size
        if not apply:
            continue
        tomb = purge_asset(db, asset, actor=None, action="asset.purge_trash")
        db.commit()
        tombstones.run_and_commit(db, registry, [tomb])
        purged += 1
    return {"dry_run": not apply, "trashed_found": found, "purged": purged, "original_bytes": size}


# ---- regenerating derivatives ---------------------------------------------------------------------
def regenerate_derivatives(
    db: Session,
    *,
    org_id: uuid.UUID | None = None,
    event_id: uuid.UUID | None = None,
    stale_recipe: bool = False,
    apply: bool = False,
    limit: int = 10_000,
) -> dict:
    """Queue processing again for photos whose thumbnail or preview is MISSING (lost files, a
    restore from a backup that had only originals) and, with ``stale_recipe``, those made with an
    older recipe than the current settings. The original is the only input, so this is always safe;
    a photo stays visible while its new derivatives are built, and the old ones are removed only
    after the new ones are recorded."""
    from app.worker import current_recipe

    kinds = (
        select(StorageObject.asset_id, func.count(func.distinct(StorageObject.kind)).label("n"))
        .where(StorageObject.kind.in_(("thumb", "preview")))
        .group_by(StorageObject.asset_id)
        .subquery()
    )
    q = (
        select(MediaAsset)
        .outerjoin(kinds, kinds.c.asset_id == MediaAsset.id)
        .where(MediaAsset.status == "ready", MediaAsset.deleted_at.is_(None))
    )
    if org_id is not None:
        q = q.where(MediaAsset.org_id == org_id)
    if event_id is not None:
        q = q.where(MediaAsset.event_id == event_id)
    missing = func.coalesce(kinds.c.n, 0) < 2
    if stale_recipe:
        old = (
            select(StorageObject.id)
            .where(
                StorageObject.asset_id == MediaAsset.id,
                StorageObject.kind.in_(("thumb", "preview")),
                func.coalesce(StorageObject.recipe, "") != current_recipe(),
            )
            .exists()
        )
        q = q.where(missing | old)
    else:
        q = q.where(missing)
    found = queued = 0
    for asset in db.scalars(q.order_by(MediaAsset.created_at).limit(limit)).all():
        found += 1
        if apply:
            jobs.enqueue(
                db,
                jobs.PROCESS_ASSET,
                asset,
                f"{jobs.PROCESS_ASSET}:{asset.id}:regen:{time.time_ns()}",
            )
            queued += 1
    if apply:
        audit(db, "storage.regenerate", org_id=org_id, object_type="storage", queued=queued)
        db.commit()
    return {"dry_run": not apply, "found": found, "queued": queued}


# ---- manifest export ----------------------------------------------------------------------------
def export_manifest(
    db: Session,
    *,
    org_id: uuid.UUID,
    event_id: uuid.UUID | None = None,
    provider: str | None = None,
    include_trashed: bool = True,
) -> dict:
    """A private, secret-free inventory of what the database says is stored for a workspace.

    One entry per stored representation: where it lives (provider id, bucket, key, version when known),
    its expected length and SHA-256, and which photo/event it belongs to. It contains NO signed URL,
    credential or endpoint, so it can be kept next to a database backup and later compared with an
    object-store listing (a database backup alone is not a photo backup). Reading it never contacts
    the object store."""
    q = (
        select(StorageObject, MediaAsset)
        .join(MediaAsset, MediaAsset.id == StorageObject.asset_id)
        .where(StorageObject.org_id == org_id)
    )
    if event_id is not None:
        q = q.where(MediaAsset.event_id == event_id)
    if provider is not None:
        q = q.where(StorageObject.backend == provider)
    if not include_trashed:
        q = q.where(MediaAsset.deleted_at.is_(None))
    entries = []
    for obj, asset in db.execute(q.order_by(MediaAsset.created_at, StorageObject.kind)).all():
        entries.append(
            {
                "event_id": str(asset.event_id),
                "asset_id": str(asset.id),
                "kind": obj.kind,
                "provider": obj.backend,
                "bucket": obj.bucket,
                "key": obj.key,
                "version_id": obj.version_id,
                "bytes": obj.byte_size,
                "sha256": obj.sha256,
                "recipe": obj.recipe,
                "trashed": asset.deleted_at is not None,
            }
        )
    return {
        "format": "afm-storage-manifest/1",
        "org_id": str(org_id),
        "generated_at": datetime.now(UTC).isoformat(),
        "objects": len(entries),
        "bytes": sum(e["bytes"] for e in entries),
        "entries": entries,
    }


# ---- queue statistics ---------------------------------------------------------------------------
def queue_stats(db: Session) -> dict:
    """What an operator needs to see about processing: backlog, age, durations, retries, failures."""
    states = {
        (kind, state): n
        for kind, state, n in db.execute(
            select(ProcessingJob.kind, ProcessingJob.state, func.count()).group_by(
                ProcessingJob.kind, ProcessingJob.state
            )
        )
    }
    oldest = db.scalar(
        select(func.min(ProcessingJob.run_at)).where(ProcessingJob.state == "queued")
    )
    durations = db.execute(
        text(
            "SELECT count(*), "
            "percentile_cont(0.5) WITHIN GROUP (ORDER BY extract(epoch FROM finished_at - started_at)), "
            "percentile_cont(0.95) WITHIN GROUP (ORDER BY extract(epoch FROM finished_at - started_at)) "
            "FROM processing_job WHERE state = 'succeeded' AND started_at IS NOT NULL AND finished_at IS NOT NULL"
        )
    ).one()
    retried = int(
        db.scalar(select(func.count()).select_from(ProcessingJob).where(ProcessingJob.attempts > 1))
        or 0
    )
    code = func.coalesce(ProcessingJob.failure_code, "unknown")
    failures = dict(
        db.execute(
            select(code, func.count()).where(ProcessingJob.state == "failed").group_by(code)
        ).all()
    )
    ready = int(
        db.scalar(select(func.count()).select_from(MediaAsset).where(MediaAsset.status == "ready"))
        or 0
    )
    with_both = int(
        db.scalar(
            text(
                "SELECT count(*) FROM media_asset a WHERE a.status = 'ready' AND "
                "(SELECT count(DISTINCT kind) FROM storage_object o WHERE o.asset_id = a.id "
                "AND o.kind IN ('thumb','preview')) = 2"
            )
        )
        or 0
    )
    now = datetime.now(UTC)
    return {
        "jobs": {f"{k}:{s}": n for (k, s), n in sorted(states.items())},
        "oldest_queued_age_seconds": None
        if oldest is None
        else max((now - oldest).total_seconds(), 0.0),
        "duration_seconds": {
            "samples": int(durations[0]),
            "p50": None if durations[1] is None else round(float(durations[1]), 3),
            "p95": None if durations[2] is None else round(float(durations[2]), 3),
        },
        "retried_jobs": retried,
        "failures_by_code": failures,
        "ready_assets": ready,
        "ready_assets_with_both_derivatives": with_both,
        "derivative_ratio": None if ready == 0 else round(with_both / ready, 4),
        "leased_now": int(
            db.scalar(
                select(func.count())
                .select_from(ProcessingJob)
                .where(ProcessingJob.state == "leased")
            )
            or 0
        ),
    }
