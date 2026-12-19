"""Background worker: `python -m app.worker [--once]`.

Runs as a separate PROCESS from the API (same codebase, same database), so CPU-heavy image and
face work never blocks web requests.
"""

from __future__ import annotations

import argparse
import logging
import os
import signal
import socket
import tempfile
import time
from collections.abc import Callable
from pathlib import Path

from sqlalchemy import delete, func, select, text, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session, sessionmaker

from app import (
    account,
    alerts,
    devices,
    exports,
    favourites,
    imagepolicy,
    invitations,
    jobs,
    leads,
    outbox,
    privacy,
    profiling,
    proofing_messages,
    removals,
    report_mail,
    rescan,
    retention,
    review,
    scanning,
    storage_capacity,
    team,
    tombstones,
    uploads,
    workspace_lifecycle,
)
from app.audit import audit
from app.billing import keepsake
from app.billing import lifecycle as billing_lifecycle
from app.config import get_settings
from app.crm import sweep as crm_sweep
from app.db import SessionLocal
from app.faces.engine import FaceEngine
from app.faces.geometry import SUPPRESSION_IOU, iou
from app.faces.imaging import ImageRejected, load_pil, pil_to_bgr
from app.media import make_derivative
from app.models import (
    Event,
    FaceEmbedding,
    FaceSuppression,
    MediaAsset,
    ProcessingJob,
    StorageObject,
)
from app.resources import ensure_scratch_space
from app.retention import purge_guest_data
from app.storage import get_storage
from app.storage.base import StorageAdapter, canonical_key, object_key
from app.storage.registry import StorageRegistry, resolve_obj

log = logging.getLogger("afm.worker")
HEARTBEAT_EVERY_SECONDS = 10  # the portal shows processing as unavailable when these stop
SWEEP_EVERY_SECONDS = 600  # guest data retention
CLEANUP_EVERY_SECONDS = 30  # stored-file deletion retries and expired downloads
MAIL_EVERY_SECONDS = 5  # outgoing e-mail delivery (does nothing unless SMTP is configured)
ALERT_EVERY_SECONDS = 300  # guest alert digests, stale sign-ups, mail housekeeping


class JobTerminal(Exception):
    """Permanent failure: retrying cannot help (bad image, asset gone, ...). `code` is a stable,
    safe string kept on the job and the asset."""

    def __init__(self, message: str, code: str = "processing_error"):
        super().__init__(message)
        self.code = code


class Abandoned(Exception):
    """The asset was deleted or trashed while this job ran: stop, write nothing, resurrect nothing."""


def current_recipe() -> str:
    """Identity of the derivative recipe. A different recipe means different bytes, so changing
    thumbnail/preview settings or AFM_PIPELINE_VERSION produces NEW representations (the old ones
    are kept until the new ones are verified and recorded)."""
    st = get_settings()
    return f"jpeg:t{st.thumb_px}q{st.thumb_quality}:p{st.preview_px}q{st.preview_quality}:v{st.pipeline_version}"


class Pipeline:
    def __init__(
        self, storage: StorageAdapter, engine_factory: Callable[[], FaceEngine] = FaceEngine
    ):
        self.storage = storage
        self._engine_factory = engine_factory
        self._engine: FaceEngine | None = None
        # per-job bookkeeping (a worker handles one job at a time)
        self._written: list[tuple[object, str]] = []  # objects this attempt created
        self._stale: list[tuple[object, str]] = []  # replaced objects, removed after the commit
        self.bytes_read = 0
        self.bytes_written = 0

    @property
    def face_engine(self) -> FaceEngine:
        if self._engine is None:
            self._engine = self._engine_factory()  # loads models once per worker process
        return self._engine

    # ---- dispatch -----------------------------------------------------------------------------
    def handle(self, db: Session, job: ProcessingJob) -> None:
        self._written, self._stale = [], []
        if job.kind == jobs.PROCESS_ASSET:
            self._process_asset(db, job)
        elif job.kind == jobs.INDEX_FACES:
            self._index_faces_job(db, job)
        else:
            raise JobTerminal(f"unknown job kind {job.kind!r}")

    def after_commit(self) -> None:
        """Remove representations this job replaced (they are no longer referenced)."""
        for store, key in self._stale:
            try:
                store.delete(key)
            except Exception:
                log.warning(
                    "could not remove a replaced derivative; the orphan sweep will", exc_info=True
                )
        self._written, self._stale = [], []

    def after_rollback(self) -> None:
        """Remove representations this attempt wrote but never recorded."""
        for store, key in self._written:
            try:
                store.delete(key)
            except Exception:
                log.warning(
                    "could not remove an unrecorded derivative; the orphan sweep will",
                    exc_info=True,
                )
        self._written, self._stale = [], []

    # ---- helpers ------------------------------------------------------------------------------
    def _original(self, db: Session, asset: MediaAsset) -> StorageObject:
        orig = db.scalar(
            select(StorageObject).where(
                StorageObject.asset_id == asset.id, StorageObject.kind == "original"
            )
        )
        if orig is None:
            raise JobTerminal("original object missing", "original_missing")
        return orig

    def _download(self, store, obj: StorageObject) -> Path:
        """Stream the original into a private scratch file (bounded memory; PIL needs a seekable
        file). The caller deletes it."""
        ensure_scratch_space(obj.byte_size or 0)  # ScratchSpaceLow is retryable (job is retried)
        fd, name = tempfile.mkstemp(prefix="afm-proc-", suffix=".bin")
        path = Path(name)
        try:
            with os.fdopen(fd, "wb") as out:
                if hasattr(store, "iter_chunks"):
                    for chunk in store.iter_chunks(obj.key):
                        out.write(chunk)
                else:
                    out.write(store.read_bytes(obj.key))
        except BaseException:
            path.unlink(missing_ok=True)
            raise
        self.bytes_read += path.stat().st_size
        return path

    def _store_derivative(
        self, db: Session, asset: MediaAsset, orig: StorageObject, store, kind: str, blob: bytes
    ) -> None:
        """Write one derivative next to its original and point the asset at it.

        Legacy (local-disk) keys are overwritten in place (regenerable, as in Phases 2-5). Every
        other provider gets a NEW random key per run, so a retry or a recipe change never mutates an
        object that is still referenced; the replaced one is removed only after the commit."""
        import hashlib

        row = db.scalar(
            select(StorageObject).where(
                StorageObject.asset_id == asset.id, StorageObject.kind == kind
            )
        )
        legacy = store.name == "local"
        key = (
            object_key(asset.org_id, asset.event_id, asset.id, kind, "jpg")
            if legacy
            else canonical_key(asset.org_id, asset.event_id, asset.id, kind)
        )
        store.put_bytes(key, blob, overwrite=legacy)
        if not legacy:
            self._written.append((store, key))
        self.bytes_written += len(blob)
        values = {
            "backend": store.name,
            "bucket": getattr(store, "bucket", None),
            "key": key,
            "content_type": "image/jpeg",
            "byte_size": len(blob),
            "sha256": hashlib.sha256(blob).hexdigest(),
            "recipe": current_recipe(),
            "checksum_source": "worker_sha256",
            "version_id": None,
            "etag": None,
        }
        if row is None:
            db.add(StorageObject(org_id=asset.org_id, asset_id=asset.id, kind=kind, **values))
        else:
            if (row.backend, row.key) != (store.name, key):
                try:
                    self._stale.append((resolve_obj(self.storage, row), row.key))
                except Exception:  # noqa: BLE001 - provider unavailable: leave it for the orphan sweep
                    log.warning("replaced derivative is on an unavailable provider")
            for k, v in values.items():
                setattr(row, k, v)

    # ---- handlers -----------------------------------------------------------------------------
    def _process_asset(self, db: Session, job: ProcessingJob) -> None:
        asset = db.get(MediaAsset, job.asset_id)
        if asset is None or asset.deleted_at is not None:
            return  # deleted or trashed while queued: nothing to do, nothing to resurrect
        settings = get_settings()
        orig = self._original(db, asset)
        store = resolve_obj(self.storage, orig)
        if asset.status != "ready":  # rebuilding derivatives of a live photo must not hide it
            asset.status = "processing"
        lap = profiling.lap()
        scratch = self._download(store, orig)
        profiling.count("scratch_bytes", scratch.stat().st_size if profiling.ENABLED else 0)
        lap = profiling.lap_to("original_download", lap)
        try:
            if scanning.enabled():
                # Before anything is decoded or derived: an unscannable file is never published.
                # ScanUnavailable propagates to the generic failure path: retried, then `failed`
                verdict = scanning.scan_file(scratch)
                if not verdict.clean:
                    asset.status = "quarantined"
                    asset.failure_code = "malware_detected"
                    asset.failure_reason = "The file was flagged by the malware scanner."
                    log.warning(
                        "asset %s quarantined: scanner signature %s", asset.id, verdict.signature
                    )
                    raise JobTerminal("malware_detected", "malware_detected")
            try:
                facts = imagepolicy.inspect_file(
                    scratch, settings.max_decoded_pixels, settings.max_image_frames
                )
                im = load_pil(scratch)
                lap = profiling.lap_to("inspect_and_full_decode", lap)
            except (imagepolicy.Rejected, ImageRejected) as exc:
                code = exc.code if isinstance(exc, imagepolicy.Rejected) else "corrupt_image"
                asset.status = "quarantined"
                asset.failure_code = code
                asset.failure_reason = (
                    exc.message if isinstance(exc, imagepolicy.Rejected) else str(exc)
                )[:300]
                raise JobTerminal(code, code) from exc
            if not jobs.heartbeat(db, job):
                raise Abandoned  # our lease was taken over: let the new holder do the work
            asset.width, asset.height = im.size
            asset.captured_at = facts.captured_at
            asset.camera_make, asset.camera_model = facts.camera_make, facts.camera_model
            asset.exif_orientation, asset.image_format = facts.exif_orientation, facts.format
            thumb = make_derivative(
                im,
                settings.thumb_px,
                settings.thumb_quality,
                target_bytes=settings.thumb_target_bytes,
            )
            lap = profiling.lap_to("thumb_encode", lap)
            self._store_derivative(db, asset, orig, store, "thumb", thumb)
            lap = profiling.lap_to("thumb_store", lap)
            preview = make_derivative(
                im,
                settings.preview_px,
                settings.preview_quality,
                target_bytes=settings.preview_target_bytes,
                min_quality=72,
            )
            lap = profiling.lap_to("preview_encode", lap)
            self._store_derivative(db, asset, orig, store, "preview", preview)
            lap = profiling.lap_to("preview_store", lap)
            event = db.get(Event, asset.event_id)
            held_guest = asset.review_state == "pending" and review.needs_face_scan_after_approval(asset)
            if event is not None and event.face_search_enabled and not held_guest:
                self._index_faces(db, asset, im)  # a guest's photo waits for approval first
            # Lock the asset row LAST. Lock order everywhere is event row, then photo row (switching
            # face search off updates the event first, then the photos), so taking the photo lock
            # before the face step above could deadlock with it. A delete/trash that happens while
            # we work either waits for this transaction (and then sees our derivatives) or has
            # already won (and we stop here, removing what we wrote).
            locked = db.execute(
                select(MediaAsset.id, MediaAsset.deleted_at)
                .where(MediaAsset.id == asset.id)
                .with_for_update()
            ).first()
            if locked is None or locked.deleted_at is not None:
                raise Abandoned
            asset.status = "ready"
            asset.failure_reason = None
            asset.failure_code = None
        finally:
            scratch.unlink(missing_ok=True)

    def _index_faces_job(self, db: Session, job: ProcessingJob) -> None:
        asset = db.get(MediaAsset, job.asset_id)
        if asset is None or asset.status != "ready" or asset.deleted_at is not None:
            return
        orig = self._original(db, asset)
        scratch = self._download(resolve_obj(self.storage, orig), orig)
        try:
            try:
                im = load_pil(scratch)
            except ImageRejected as exc:
                raise JobTerminal(str(exc), "corrupt_image") from exc
            self._index_faces(db, asset, im)
        finally:
            scratch.unlink(missing_ok=True)

    def _index_faces(self, db: Session, asset: MediaAsset, im) -> None:
        """Detect + embed, then store - but only if face search is STILL wanted for this photo.

        The event row is re-read under a shared lock right before writing. Switching face search
        off, archiving the event, or opting this photo out each update the event/photo row FIRST
        (waiting for this transaction) and delete the vectors afterwards, so a job that was already
        in flight cannot leave biometric data behind. Faces the photographer removed on request
        (`face_suppression`) are never stored again."""
        engine = self.face_engine
        results = engine.analyze(pil_to_bgr(im))
        event = db.execute(
            select(Event)
            .where(Event.id == asset.event_id)
            .with_for_update(read=True)
            .execution_options(
                populate_existing=True
            )  # must see the committed state, not a cached one
        ).scalar_one_or_none()
        if event is None or not event.face_search_enabled or event.state != "active":
            return
        db.flush()  # populate_existing below must not throw away this job's unsaved changes
        locked = db.execute(
            select(MediaAsset)
            .where(MediaAsset.id == asset.id)
            .with_for_update(read=True)
            .execution_options(populate_existing=True)
        ).scalar_one_or_none()
        if locked is None or locked.faces_excluded_at is not None or locked.deleted_at is not None:
            return
        removed = [
            (b.box_x, b.box_y, b.box_w, b.box_h)
            for b in db.scalars(select(FaceSuppression).where(FaceSuppression.asset_id == asset.id))
        ]
        db.execute(delete(FaceEmbedding).where(FaceEmbedding.asset_id == asset.id))
        keys = engine.model_keys
        indexed = 0
        for r in results:
            if r.embedding is None:
                continue
            f = r.face
            if any(iou((f.x, f.y, f.w, f.h), box) >= SUPPRESSION_IOU for box in removed):
                continue
            db.add(
                FaceEmbedding(
                    org_id=asset.org_id,
                    event_id=asset.event_id,
                    asset_id=asset.id,
                    box_x=f.x,
                    box_y=f.y,
                    box_w=f.w,
                    box_h=f.h,
                    det_score=f.score,
                    quality={k: round(v, 4) for k, v in r.quality.metrics.items()},
                    detector_key=keys["detector"],
                    embedder_key=keys["embedder"],
                    embedding=r.embedding.tolist(),
                )
            )
            indexed += 1
        asset.faces_detected = len(results)
        asset.faces_indexed = indexed
        asset.face_index_models = f"{keys['detector']}+{keys['embedder']}"
        asset.face_index_gate = rescan.current_gate()  # Phase 22 (P12-5)


def run_one(session_factory: sessionmaker, pipeline: Pipeline, worker_id: str) -> bool:
    """Process at most one job. Returns False when the queue had nothing due.

    Fencing: right before committing, the worker checks it still holds the job's lease (and keeps
    the row locked while it commits). If the lease was taken over, everything this attempt did is
    rolled back, so a slow or paused worker can never commit over the worker that replaced it."""
    with session_factory() as db:
        job = jobs.lease_next(db, worker_id)
        if job is None:
            return False
        job_id, kind, asset_id = job.id, job.kind, job.asset_id
        try:
            with profiling.record("worker_job", job_kind=kind):
                pipeline.handle(db, job)
            if not jobs.holds_lease(db, job):
                db.rollback()
                pipeline.after_rollback()
                log.warning(
                    "job %s %s: lease was taken over; discarding this attempt", job_id, kind
                )
                return True
            jobs.succeed(db, job)
            db.commit()
            pipeline.after_commit()
            log.info("job %s %s ok", job_id, kind)
        except Abandoned:
            # deleted/trashed (or lease lost) while running: leave no trace of this attempt
            db.rollback()
            pipeline.after_rollback()
            _finish_abandoned(db, job_id)
            log.info("job %s %s abandoned (asset gone, trashed or lease lost)", job_id, kind)
        except JobTerminal as exc:
            if not jobs.holds_lease(db, job):
                db.rollback()
                pipeline.after_rollback()
                return True
            # keep the asset changes made before the failure (e.g. status=quarantined)
            jobs.fail(db, job, str(exc), retryable=False, code=exc.code)
            db.commit()
            pipeline.after_rollback()
            log.warning("job %s %s terminal: %s", job_id, kind, exc.code)
            if kind == jobs.PROCESS_ASSET:
                _notify_asset_problem(db, asset_id)
        except Exception as exc:
            db.rollback()
            pipeline.after_rollback()
            job = db.get(ProcessingJob, job_id, populate_existing=True)
            code = getattr(exc, "code", "processing_error")  # StorageError carries a stable code
            retry = jobs.fail(db, job, f"{type(exc).__name__}: {exc}", retryable=True, code=code)
            if not retry and kind == jobs.PROCESS_ASSET:
                db.execute(
                    update(MediaAsset)
                    .where(
                        MediaAsset.id == asset_id,
                        MediaAsset.deleted_at.is_(None),
                        MediaAsset.status != "ready",  # a live photo keeps the derivatives it has
                    )
                    .values(status="failed", failure_reason="processing_error", failure_code=code)
                )
            db.commit()
            log.exception(
                "job %s %s failed (%s)", job_id, kind, "will retry" if retry else "terminal"
            )
            if not retry and kind == jobs.PROCESS_ASSET:
                _notify_asset_problem(db, asset_id)
        return True


def _notify_asset_problem(db: Session, asset_id) -> None:
    """Tell the workspace's owners and admins that a photo could not be published (Phase 8
    notification foundation). Best effort: a notification problem never disturbs the worker."""
    try:
        from app import notifications

        asset = db.get(MediaAsset, asset_id, populate_existing=True)
        if asset is None or asset.status not in ("quarantined", "failed"):
            return
        quarantined = asset.status == "quarantined"
        audit(  # P7-4: a blocked or unprocessable upload belongs in the activity log
            db,
            "asset.quarantined" if quarantined else "asset.processing_failed",
            org_id=asset.org_id,
            event_id=asset.event_id,
            object_type="asset",
            object_id=asset.id,
            decision="deny" if quarantined else "allow",
            reason=asset.failure_code,
        )
        notifications.notify(
            db,
            asset.org_id,
            notifications.admins_of(db, asset.org_id),
            "uploads.quarantined" if quarantined else "uploads.failed",
            "A photo was blocked by the malware scanner"
            if quarantined
            else "A photo could not be processed",
            body=asset.original_filename[:120],
            link=f"/app/events/{asset.event_id}",
        )
        db.commit()
    except Exception:
        db.rollback()
        log.warning("could not create the upload notification", exc_info=True)


def _finish_abandoned(db: Session, job_id: int) -> None:
    """Close a job whose asset no longer wants it (only if we still hold the lease). When the asset
    was deleted its job rows went with it, so there may be nothing left to close."""
    job = db.get(ProcessingJob, job_id, populate_existing=True)
    if job is not None and job.state == "leased":
        jobs.succeed(db, job)
        db.commit()


def _expire_uploads(db: Session, storage) -> dict[str, int]:
    """Free the reservations and staging objects of uploads that were never finished."""
    registry = (
        storage
        if isinstance(storage, StorageRegistry)
        else StorageRegistry({storage.name: storage}, default=storage.name)
    )
    return {"uploads_expired": uploads.expire_stale(db, registry)}


def _reconcile_register(db: Session, storage) -> dict[str, int]:
    """D8: apply deletion/revocation records this database has not applied yet (it heals itself
    after a restore) and drop expired rate-limit counters. Both are idempotent."""
    from app import ratelimit, reconcile, register

    out = {"spool_moved": register.flush_spool()}
    out |= {k: v for k, v in reconcile.reconcile(db, storage).items() if k != "already_applied"}
    out["rate_limit_rows_dropped"] = ratelimit.expire_before(db)
    return out


def _with_db(fn, storage):
    with SessionLocal() as db:
        counts = fn(db, storage)
    if counts and any(counts.values()):
        log.info("%s", counts)
    return counts


def _beat(worker_id: str, session_factory=None) -> None:
    """Tell the portal this worker is alive (one row per worker; old rows from dead workers go)."""
    from app.models import WorkerHeartbeat

    with (session_factory or SessionLocal)() as db:
        stmt = pg_insert(WorkerHeartbeat).values(worker_id=worker_id)
        db.execute(
            stmt.on_conflict_do_update(
                index_elements=[WorkerHeartbeat.worker_id], set_={"seen_at": func.now()}
            )
        )
        db.execute(
            delete(WorkerHeartbeat).where(
                WorkerHeartbeat.seen_at < func.now() - text("interval '1 day'")
            )
        )
        db.commit()


def _guarded(what: str, fn):
    """Run one piece of housekeeping; a failure is logged and never stops the worker."""
    try:
        return fn()
    except Exception:
        log.exception("%s failed", what)
        return False


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Event photo background worker")
    ap.add_argument("--once", action="store_true", help="drain the queue, then exit")
    ap.add_argument("--poll", type=float, default=1.0, help="idle sleep in seconds")
    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")

    worker_id = f"{socket.gethostname()}:{os.getpid()}"
    pipeline = Pipeline(get_storage())
    stop = {"flag": False}
    for sig in (signal.SIGINT, signal.SIGTERM):
        signal.signal(sig, lambda *_: stop.__setitem__("flag", True))

    log.info("worker %s started", worker_id)
    storage = pipeline.storage
    last_sweep = last_cleanup = last_beat = last_mail = last_alerts = 0.0
    while not stop["flag"]:
        if time.monotonic() - last_beat >= HEARTBEAT_EVERY_SECONDS or not last_beat:
            last_beat = time.monotonic()
            _guarded("heartbeat", lambda: _beat(worker_id))
        if time.monotonic() - last_cleanup >= CLEANUP_EVERY_SECONDS:
            last_cleanup = time.monotonic()
            _guarded("file deletion retries", lambda: _with_db(tombstones.sweep, storage))
            _guarded("expired downloads", lambda: _with_db(exports.sweep, storage))
            _guarded("expired uploads", lambda: _with_db(_expire_uploads, storage))
            _guarded("deletion register", lambda: _with_db(_reconcile_register, storage))
        if time.monotonic() - last_mail >= MAIL_EVERY_SECONDS:
            last_mail = time.monotonic()
            _guarded(
                "outgoing mail",
                lambda: _with_db(lambda db, _s: {"mails_sent": outbox.deliver_due(db)}, storage),
            )
        if time.monotonic() - last_alerts >= ALERT_EVERY_SECONDS:
            last_alerts = time.monotonic()
            _guarded("guest alerts", lambda: _with_db(lambda db, _s: alerts.sweep(db), storage))
            _guarded("ended assignments", lambda: _with_db(lambda db, _s: team.expire_assignments(db), storage))
            _guarded(
                "invitation reminders and address tidy-up",
                lambda: _with_db(lambda db, _s: invitations.sweep(db), storage),
            )
            _guarded(
                "lead tidy-up", lambda: _with_db(lambda db, _s: leads.sweep(db), storage)
            )
            _guarded(
                "favourite list tidy-up",
                lambda: _with_db(lambda db, _s: favourites.sweep(db), storage),
            )
            _guarded(
                "scheduled event reports",
                lambda: _with_db(lambda db, _s: report_mail.sweep(db), storage),
            )
            _guarded(
                "CRM follow-ups and late invoices",
                lambda: _with_db(lambda db, _s: crm_sweep.sweep(db), storage),
            )
            _guarded(
                "linked-computer tidy-up",
                lambda: _with_db(lambda db, _s: devices.sweep(db), storage),
            )
            _guarded(
                "mail housekeeping", lambda: _with_db(lambda db, _s: outbox.sweep(db), storage)
            )
            _guarded(
                "plan periods and unpaid orders",
                lambda: _with_db(lambda db, _s: billing_lifecycle.sweep(db), storage),
            )
            _guarded(
                "galleries about to close",
                lambda: _with_db(lambda db, _s: keepsake.warn(db), storage),
            )
            _guarded(
                "automatic re-scan after a settings change",
                lambda: _with_db(lambda db, _s: rescan.sweep(db), storage),
            )
            _guarded(
                "account deletions", lambda: _with_db(lambda db, _s: account.sweep(db), storage)
            )
            _guarded(
                "workspace deletions",
                lambda: _with_db(lambda db, s: workspace_lifecycle.sweep(db, s), storage),
            )
            _guarded(
                "studio retention choices",
                lambda: _with_db(lambda db, _s: retention.studio_sweep(db), storage),
            )
            _guarded(
                "proofing reminders",
                lambda: _with_db(lambda db, _s: proofing_messages.sweep(db), storage),
            )
            _guarded(
                "privacy request tidy-up",
                lambda: _with_db(lambda db, _s: privacy.sweep(db), storage),
            )
            _guarded(
                "storage nearly full",
                lambda: _with_db(lambda db, _s: storage_capacity.sweep(db), storage),
            )
            _guarded(
                "removal request tidy-up",
                lambda: _with_db(lambda db, _s: {"purged": removals.purge_resolved(db)}, storage),
            )
        if time.monotonic() - last_sweep >= SWEEP_EVERY_SECONDS:
            last_sweep = time.monotonic()
            _guarded(
                "retention sweep", lambda: _with_db(lambda db, _s: purge_guest_data(db), storage)
            )
        if run_one(SessionLocal, pipeline, worker_id):
            continue
        if _guarded("download build", lambda: exports.run_one(SessionLocal, storage)):
            continue
        if args.once:
            break
        time.sleep(args.poll)
    log.info("worker stopped")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
