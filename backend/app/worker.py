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
import time
from collections.abc import Callable

from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session, sessionmaker

from app import jobs
from app.config import get_settings
from app.db import SessionLocal
from app.faces.engine import FaceEngine
from app.faces.imaging import ImageRejected, load_pil, pil_to_bgr
from app.media import make_derivative, read_capture_time
from app.models import Event, FaceEmbedding, MediaAsset, ProcessingJob, StorageObject
from app.retention import purge_guest_data
from app.storage import get_storage
from app.storage.base import StorageAdapter, object_key

log = logging.getLogger("afm.worker")
SWEEP_EVERY_SECONDS = 600


class JobTerminal(Exception):
    """Permanent failure: retrying cannot help (bad image, asset gone, ...)."""


class Pipeline:
    def __init__(
        self, storage: StorageAdapter, engine_factory: Callable[[], FaceEngine] = FaceEngine
    ):
        self.storage = storage
        self._engine_factory = engine_factory
        self._engine: FaceEngine | None = None

    @property
    def face_engine(self) -> FaceEngine:
        if self._engine is None:
            self._engine = self._engine_factory()  # loads models once per worker process
        return self._engine

    # ---- dispatch -----------------------------------------------------------------------------
    def handle(self, db: Session, job: ProcessingJob) -> None:
        if job.kind == jobs.PROCESS_ASSET:
            self._process_asset(db, job)
        elif job.kind == jobs.INDEX_FACES:
            self._index_faces_job(db, job)
        else:
            raise JobTerminal(f"unknown job kind {job.kind!r}")

    # ---- helpers ------------------------------------------------------------------------------
    def _load_original(self, db: Session, asset: MediaAsset) -> bytes:
        orig = db.scalar(
            select(StorageObject).where(
                StorageObject.asset_id == asset.id, StorageObject.kind == "original"
            )
        )
        if orig is None:
            raise JobTerminal("original object missing")
        return self.storage.read_bytes(orig.key)

    def _store_derivative(self, db: Session, asset: MediaAsset, kind: str, blob: bytes) -> None:
        import hashlib

        key = object_key(asset.org_id, asset.event_id, asset.id, kind, "jpg")
        self.storage.put_bytes(key, blob, overwrite=True)  # derivatives are regenerable
        row = db.scalar(
            select(StorageObject).where(
                StorageObject.asset_id == asset.id, StorageObject.kind == kind
            )
        )
        values = {
            "key": key,
            "content_type": "image/jpeg",
            "byte_size": len(blob),
            "sha256": hashlib.sha256(blob).hexdigest(),
        }
        if row is None:
            db.add(
                StorageObject(
                    org_id=asset.org_id,
                    asset_id=asset.id,
                    kind=kind,
                    backend=self.storage.name,
                    **values,
                )
            )
        else:
            for k, v in values.items():
                setattr(row, k, v)

    # ---- handlers -----------------------------------------------------------------------------
    def _process_asset(self, db: Session, job: ProcessingJob) -> None:
        asset = db.get(MediaAsset, job.asset_id)
        if asset is None:
            return  # deleted while queued: nothing to do
        settings = get_settings()
        asset.status = "processing"
        data = self._load_original(db, asset)
        try:
            im = load_pil(data)
        except ImageRejected as exc:
            asset.status = "quarantined"
            asset.failure_reason = str(exc)[:300]
            raise JobTerminal(str(exc)) from exc

        asset.width, asset.height = im.size
        asset.captured_at = read_capture_time(data)
        self._store_derivative(db, asset, "thumb", make_derivative(im, settings.thumb_px, 80))
        self._store_derivative(db, asset, "preview", make_derivative(im, settings.preview_px, 85))
        asset.status = "ready"
        asset.failure_reason = None

        event = db.get(Event, asset.event_id)
        if event is not None and event.face_search_enabled:
            self._index_faces(db, asset, im)

    def _index_faces_job(self, db: Session, job: ProcessingJob) -> None:
        asset = db.get(MediaAsset, job.asset_id)
        if asset is None or asset.status != "ready":
            return
        try:
            im = load_pil(self._load_original(db, asset))
        except ImageRejected as exc:
            raise JobTerminal(str(exc)) from exc
        self._index_faces(db, asset, im)

    def _index_faces(self, db: Session, asset: MediaAsset, im) -> None:
        """Detect + embed, then store - but only if face search is STILL enabled for the event.

        The flag is re-read under a shared row lock right before writing. Switching the feature
        off updates the event row (waiting for this transaction) and then deletes embeddings, so
        a job that was already in flight cannot leave biometric data behind."""
        engine = self.face_engine
        results = engine.analyze(pil_to_bgr(im))
        event = db.execute(
            select(Event)
            .where(Event.id == asset.event_id)
            .with_for_update(read=True)
            .execution_options(
                populate_existing=True
            )  # must see the committed flag, not a cached one
        ).scalar_one_or_none()
        if event is None or not event.face_search_enabled:
            return
        db.execute(delete(FaceEmbedding).where(FaceEmbedding.asset_id == asset.id))
        keys = engine.model_keys
        indexed = 0
        for r in results:
            if r.embedding is None:
                continue
            f = r.face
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


def run_one(session_factory: sessionmaker, pipeline: Pipeline, worker_id: str) -> bool:
    """Process at most one job. Returns False when the queue had nothing due."""
    with session_factory() as db:
        job = jobs.lease_next(db, worker_id)
        if job is None:
            return False
        job_id, kind, asset_id = job.id, job.kind, job.asset_id
        try:
            pipeline.handle(db, job)
            jobs.succeed(db, job)
            db.commit()
            log.info("job %s %s ok", job_id, kind)
        except JobTerminal as exc:
            # keep the asset changes made before the failure (e.g. status=quarantined)
            jobs.fail(db, job, str(exc), retryable=False)
            db.commit()
            log.warning("job %s %s terminal: %s", job_id, kind, exc)
        except Exception as exc:
            db.rollback()
            job = db.get(ProcessingJob, job_id, populate_existing=True)
            retry = jobs.fail(db, job, f"{type(exc).__name__}: {exc}", retryable=True)
            if not retry and kind == jobs.PROCESS_ASSET:
                db.execute(
                    update(MediaAsset)
                    .where(MediaAsset.id == asset_id)
                    .values(status="failed", failure_reason="processing_error")
                )
            db.commit()
            log.exception(
                "job %s %s failed (%s)", job_id, kind, "will retry" if retry else "terminal"
            )
        return True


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
    last_sweep = 0.0
    while not stop["flag"]:
        if time.monotonic() - last_sweep >= SWEEP_EVERY_SECONDS:
            last_sweep = time.monotonic()
            try:
                with SessionLocal() as db:
                    counts = purge_guest_data(db)
                if any(counts.values()):
                    log.info("retention sweep: %s", counts)
            except Exception:
                log.exception("retention sweep failed")
        if run_one(SessionLocal, pipeline, worker_id):
            continue
        if args.once:
            break
        time.sleep(args.poll)
    log.info("worker stopped")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
