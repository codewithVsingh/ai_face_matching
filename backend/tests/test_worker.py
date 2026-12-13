import io
import threading
from typing import ClassVar

import numpy as np
import pytest
from PIL import Image
from sqlalchemy import text

from app import jobs
from app.faces.detector import DetectedFace
from app.faces.engine import FaceResult
from app.faces.quality import QualityResult
from app.models import MediaAsset
from app.worker import Pipeline, run_one
from tests.conftest import jpeg_bytes, new_event, upload


class FakeEngine:
    """Deterministic stand-in for FaceEngine: 2 searchable faces + 1 rejected (low quality)."""

    model_keys: ClassVar[dict[str, str]] = {"detector": "fake-det", "embedder": "fake-emb"}

    def __init__(self, on_analyze=None):
        self.calls = 0
        self.on_analyze = on_analyze

    def analyze(self, bgr):
        self.calls += 1
        if self.on_analyze:
            self.on_analyze()
        out = []
        for i in range(2):
            emb = np.zeros(128, np.float32)
            emb[i] = 1.0
            face = DetectedFace(10 * i, 10, 80, 90, np.zeros((5, 2)), 0.95)
            out.append(FaceResult(face, QualityResult(True, (), {"face_px": 80.0}), emb))
        bad = DetectedFace(200, 10, 20, 20, np.zeros((5, 2)), 0.6)
        out.append(FaceResult(bad, QualityResult(False, ("too_small",), {"face_px": 20.0}), None))
        return out


@pytest.fixture
def engine():
    return FakeEngine()


@pytest.fixture
def pipeline(storage, engine):
    return Pipeline(storage, engine_factory=lambda: engine)


def drain(session_factory, pipeline, limit=50) -> int:
    n = 0
    while n < limit and run_one(session_factory, pipeline, "test-worker"):
        n += 1
    return n


def make_due(db):
    db.execute(
        text(
            "UPDATE processing_job SET run_at = now() - interval '1 second' WHERE state = 'queued'"
        )
    )
    db.commit()


def exif_jpeg(orientation=None, with_gps=True, taken="2026:12:20 14:05:09") -> bytes:
    exif = Image.Exif()
    exif[0x010F] = "SecretCam Inc"  # Make
    exif[0x0110] = "Serial-12345"  # Model
    if orientation:
        exif[0x0112] = orientation
    exif.get_ifd(0x8769)[0x9003] = taken  # DateTimeOriginal
    if with_gps:
        gps = exif.get_ifd(0x8825)
        gps[1], gps[2], gps[3], gps[4] = "N", (12.0, 58.0, 30.0), "E", (77.0, 35.0, 10.0)
    return jpeg_bytes(77, size=(64, 48), exif=exif)


# ---- derivatives ------------------------------------------------------------------------------
def test_processing_creates_derivatives_and_marks_ready(
    client, owner, session_factory, pipeline, db
):
    ev = new_event(client)
    asset = upload(client, ev["id"], jpeg_bytes(1, size=(1200, 800))).json()
    assert drain(session_factory, pipeline) == 1
    a = client.get(f"/api/assets/{asset['id']}").json()
    assert (a["status"], a["width"], a["height"]) == ("ready", 1200, 800)
    thumb = client.get(f"/api/assets/{asset['id']}/thumb")
    preview = client.get(f"/api/assets/{asset['id']}/preview")
    assert (
        thumb.status_code == preview.status_code == 200
        and thumb.headers["content-type"] == "image/jpeg"
    )
    assert max(Image.open(io.BytesIO(thumb.content)).size) == 480
    assert max(Image.open(io.BytesIO(preview.content)).size) == 1200  # never upscaled
    assert db.execute(text("SELECT state FROM processing_job")).scalar() == "succeeded"


def test_derivatives_contain_no_exif_or_gps_but_original_is_untouched(
    client, owner, session_factory, pipeline, db, storage
):
    ev = new_event(client)
    src = exif_jpeg()
    assert Image.open(io.BytesIO(src)).getexif().get_ifd(0x8825), (
        "test precondition: source has GPS"
    )
    asset = upload(client, ev["id"], src).json()
    drain(session_factory, pipeline)
    for kind in ("thumb", "preview"):
        img = Image.open(io.BytesIO(client.get(f"/api/assets/{asset['id']}/{kind}").content))
        exif = img.getexif()
        assert len(exif) == 0 and not exif.get_ifd(0x8825), f"{kind} leaked metadata"
        assert b"SecretCam" not in client.get(f"/api/assets/{asset['id']}/{kind}").content
    # the original is preserved byte-for-byte for the photographer
    assert client.get(f"/api/assets/{asset['id']}/original").content == src


def test_exif_orientation_is_applied_and_capture_time_recorded(
    client, owner, session_factory, pipeline
):
    ev = new_event(client)
    asset = upload(
        client, ev["id"], exif_jpeg(orientation=6)
    ).json()  # stored 64x48, tagged "rotate 90"
    drain(session_factory, pipeline)
    a = client.get(f"/api/assets/{asset['id']}").json()
    assert (a["width"], a["height"]) == (48, 64)
    assert a["captured_at"].startswith("2026-12-20T14:05:09")


def test_processing_twice_is_idempotent(client, owner, session_factory, pipeline, db):
    ev = new_event(client)
    upload(client, ev["id"], jpeg_bytes(2))
    drain(session_factory, pipeline)
    db.execute(text("UPDATE processing_job SET state='queued', attempts=0, run_at=now()"))
    db.commit()
    drain(session_factory, pipeline)  # at-least-once delivery: the same job may run twice
    assert (
        db.execute(text("SELECT count(*) FROM storage_object")).scalar() == 3
    )  # original+thumb+preview
    assert db.execute(text("SELECT status FROM media_asset")).scalar() == "ready"


# ---- bad input --------------------------------------------------------------------------------
def test_corrupt_image_is_quarantined_without_retries(client, owner, session_factory, pipeline, db):
    ev = new_event(client)
    garbage = (
        b"\xff\xd8\xff\xe0" + b"definitely not a jpeg body" * 20
    )  # passes the magic-byte sniff
    asset = upload(client, ev["id"], garbage, "broken.jpg").json()
    drain(session_factory, pipeline)
    a = client.get(f"/api/assets/{asset['id']}").json()
    assert a["status"] == "quarantined" and a["failure_reason"]
    job = db.execute(text("SELECT state, attempts FROM processing_job")).one()
    assert tuple(job) == ("failed", 1)  # permanent failure: not retried
    assert client.get(f"/api/assets/{asset['id']}/thumb").status_code == 404


def test_pixel_budget_is_enforced_in_the_worker(
    client, owner, session_factory, pipeline, monkeypatch
):
    from app.faces import imaging

    monkeypatch.setattr(imaging, "MAX_PIXELS", 1000)
    asset = upload(client, new_event(client)["id"], jpeg_bytes(3, size=(100, 100))).json()
    drain(session_factory, pipeline)
    a = client.get(f"/api/assets/{asset['id']}").json()
    assert a["status"] == "quarantined" and "too large" in a["failure_reason"]


# ---- retries / leases -------------------------------------------------------------------------
def test_transient_failure_is_retried_with_backoff(
    client, owner, session_factory, pipeline, db, monkeypatch
):
    upload(client, new_event(client)["id"], jpeg_bytes(4))
    real = Pipeline._process_asset
    calls = {"n": 0}

    def flaky(self, db_, job):
        calls["n"] += 1
        if calls["n"] == 1:
            raise OSError("disk hiccup")
        return real(self, db_, job)

    monkeypatch.setattr(Pipeline, "_process_asset", flaky)
    assert drain(session_factory, pipeline) == 1
    job = db.execute(
        text("SELECT state, attempts, last_error, run_at > now() AS future FROM processing_job")
    ).one()
    assert (
        job.state == "queued"
        and job.attempts == 1
        and "disk hiccup" in job.last_error
        and job.future
    )
    assert drain(session_factory, pipeline) == 0  # not due yet: backoff is respected
    make_due(db)
    assert drain(session_factory, pipeline) == 1
    assert db.execute(text("SELECT state FROM processing_job")).scalar() == "succeeded"
    assert db.execute(text("SELECT status FROM media_asset")).scalar() == "ready"


def test_gives_up_after_max_attempts_and_marks_asset_failed(
    client, owner, session_factory, pipeline, db, monkeypatch
):
    upload(client, new_event(client)["id"], jpeg_bytes(5))
    monkeypatch.setattr(
        Pipeline,
        "_process_asset",
        lambda self, db_, job: (_ for _ in ()).throw(RuntimeError("boom")),
    )
    for _ in range(3):
        make_due(db)
        drain(session_factory, pipeline)
    job = db.execute(text("SELECT state, attempts FROM processing_job")).one()
    assert tuple(job) == ("failed", 3)
    assert db.execute(text("SELECT status, failure_reason FROM media_asset")).one() == (
        "failed",
        "processing_error",
    )
    make_due(db)
    assert drain(session_factory, pipeline) == 0  # terminal jobs are never picked up again


def test_expired_lease_is_reclaimed_but_a_live_lease_is_not(client, owner, session_factory, db):
    upload(client, new_event(client)["id"], jpeg_bytes(6))
    with session_factory() as s:
        first = jobs.lease_next(s, "worker-A")
    assert first and first.attempts == 1
    with session_factory() as s:
        assert jobs.lease_next(s, "worker-B") is None  # worker-A's lease is still valid
    db.execute(text("UPDATE processing_job SET lease_expires_at = now() - interval '1 minute'"))
    db.commit()
    with session_factory() as s:  # worker-A died; its lease expired
        again = jobs.lease_next(s, "worker-B")
    assert again and again.id == first.id and again.attempts == 2 and again.leased_by == "worker-B"


def test_job_whose_lease_keeps_expiring_is_eventually_failed(client, owner, session_factory, db):
    upload(client, new_event(client)["id"], jpeg_bytes(7))
    db.execute(
        text(
            "UPDATE processing_job SET state='leased', attempts=3, lease_expires_at=now()-interval '1 minute'"
        )
    )
    db.commit()
    with session_factory() as s:
        assert jobs.lease_next(s, "w") is None
    assert db.execute(text("SELECT state FROM processing_job")).scalar() == "failed"


def test_a_job_locked_by_another_worker_is_skipped_not_waited_for(client, owner, session_factory):
    """Deterministic SKIP LOCKED check: without it the second lease would block on the held row
    (here: fail after the 2 s lock_timeout) instead of taking the next job."""
    ev = new_event(client)
    for i in range(2):
        upload(client, ev["id"], jpeg_bytes(900 + i))
    with session_factory() as holder:
        locked_id = holder.execute(
            text("SELECT id FROM processing_job ORDER BY run_at, id LIMIT 1 FOR UPDATE")
        ).scalar()
        with session_factory() as other:
            other.execute(text("SET LOCAL lock_timeout = '2s'"))
            job = jobs.lease_next(other, "second-worker")
        assert job is not None and job.id != locked_id
        holder.rollback()


def test_concurrent_workers_never_lease_the_same_job(client, owner, session_factory, db):
    ev = new_event(client)
    for i in range(24):
        upload(client, ev["id"], jpeg_bytes(1000 + i))
    got, lock = [], threading.Lock()
    barrier = threading.Barrier(6)

    def worker(name):
        barrier.wait()
        while True:
            with session_factory() as s:
                job = jobs.lease_next(s, name)
            if job is None:
                return
            with lock:
                got.append(job.id)

    threads = [threading.Thread(target=worker, args=(f"w{i}",)) for i in range(6)]
    [t.start() for t in threads]
    [t.join(timeout=60) for t in threads]
    assert len(got) == 24 and len(set(got)) == 24  # every job leased exactly once


def test_enqueue_is_idempotent(client, owner, session_factory, db):
    ev = new_event(client)
    asset = upload(client, ev["id"], jpeg_bytes(8)).json()
    with session_factory() as s:
        a = s.get(MediaAsset, asset["id"])
        assert (
            jobs.enqueue(s, jobs.PROCESS_ASSET, a, jobs.process_asset_key(a.id)) is False
        )  # upload already queued it
        s.commit()
    assert db.execute(text("SELECT count(*) FROM processing_job")).scalar() == 1


def test_empty_queue_returns_false(session_factory, pipeline, db):
    assert run_one(session_factory, pipeline, "w") is False


# ---- face search is opt-in --------------------------------------------------------------------
def count_embeddings(db) -> int:
    return db.execute(text("SELECT count(*) FROM face_embedding")).scalar()


def test_no_biometric_processing_unless_the_event_enables_it(
    client, owner, session_factory, pipeline, engine, db
):
    ev = new_event(client)
    upload(client, ev["id"], jpeg_bytes(9))
    drain(session_factory, pipeline)
    assert engine.calls == 0 and count_embeddings(db) == 0
    a = db.execute(
        text("SELECT faces_detected, faces_indexed, face_index_models FROM media_asset")
    ).one()
    assert tuple(a) == (None, None, None)


def test_enabling_backfills_existing_photos(client, owner, session_factory, pipeline, db):
    ev = new_event(client)
    for i in range(3):
        upload(client, ev["id"], jpeg_bytes(20 + i))
    drain(session_factory, pipeline)
    assert count_embeddings(db) == 0
    assert (
        client.patch(f"/api/events/{ev['id']}", json={"face_search_enabled": True}).status_code
        == 200
    )
    assert (
        db.execute(
            text("SELECT count(*) FROM processing_job WHERE kind='index_faces' AND state='queued'")
        ).scalar()
        == 3
    )
    drain(session_factory, pipeline)
    assert count_embeddings(db) == 6  # 2 searchable faces per photo; the rejected one is not stored
    row = db.execute(
        text("SELECT faces_detected, faces_indexed, face_index_models FROM media_asset LIMIT 1")
    ).one()
    assert tuple(row) == (3, 2, "fake-det+fake-emb")
    emb = db.execute(
        text(
            "SELECT detector_key, embedder_key, vector_dims(embedding) FROM face_embedding LIMIT 1"
        )
    ).one()
    assert tuple(emb) == ("fake-det", "fake-emb", 128)


def test_photos_uploaded_after_enabling_are_indexed_in_the_same_pass(
    client, owner, session_factory, pipeline, db
):
    ev = new_event(client)
    client.patch(f"/api/events/{ev['id']}", json={"face_search_enabled": True})
    upload(client, ev["id"], jpeg_bytes(30))
    drain(session_factory, pipeline)
    assert count_embeddings(db) == 2


def test_disabling_deletes_every_face_vector_and_cancels_pending_work(
    client, owner, session_factory, pipeline, db
):
    ev = new_event(client)
    client.patch(f"/api/events/{ev['id']}", json={"face_search_enabled": True})
    for i in range(2):
        upload(client, ev["id"], jpeg_bytes(40 + i))
    drain(session_factory, pipeline)
    assert count_embeddings(db) == 4
    upload(client, ev["id"], jpeg_bytes(50))  # processing job still queued
    client.patch(f"/api/events/{ev['id']}", json={"face_search_enabled": False})
    assert count_embeddings(db) == 0
    assert (
        db.execute(
            text("SELECT count(*) FROM media_asset WHERE faces_indexed IS NOT NULL")
        ).scalar()
        == 0
    )
    drain(session_factory, pipeline)  # the pending upload is processed WITHOUT creating embeddings
    assert count_embeddings(db) == 0
    actions = [
        r[0]
        for r in db.execute(
            text(
                "SELECT action FROM audit_event WHERE action LIKE 'event.face_search%' ORDER BY id"
            )
        )
    ]
    assert actions == ["event.face_search_enabled", "event.face_search_disabled"]


def test_disabling_during_indexing_cannot_leave_biometric_data_behind(
    client, owner, session_factory, storage, db
):
    """A job already running (faces detected, not yet written) must notice the switch-off."""
    ev = new_event(client)
    client.patch(f"/api/events/{ev['id']}", json={"face_search_enabled": True})
    upload(client, ev["id"], jpeg_bytes(60))
    fake = FakeEngine(
        on_analyze=lambda: client.patch(
            f"/api/events/{ev['id']}", json={"face_search_enabled": False}
        )
    )
    drain(session_factory, Pipeline(storage, engine_factory=lambda: fake))
    assert fake.calls == 1
    assert count_embeddings(db) == 0
    assert db.execute(text("SELECT status FROM media_asset")).scalar() == "ready"


def test_embeddings_vanish_with_their_photo(client, owner, session_factory, pipeline, db):
    ev = new_event(client)
    client.patch(f"/api/events/{ev['id']}", json={"face_search_enabled": True})
    asset = upload(client, ev["id"], jpeg_bytes(70)).json()
    drain(session_factory, pipeline)
    assert count_embeddings(db) == 2
    client.delete(f"/api/assets/{asset['id']}")
    assert count_embeddings(db) == 0


def test_processing_summary_for_the_dashboard(client, owner, session_factory, pipeline):
    ev = new_event(client)
    client.patch(f"/api/events/{ev['id']}", json={"face_search_enabled": True})
    for i in range(2):
        upload(client, ev["id"], jpeg_bytes(80 + i))
    before = client.get(f"/api/events/{ev['id']}/processing").json()
    assert before["assets"] == {"uploaded": 2} and before["jobs"] == {"queued": 2}
    drain(session_factory, pipeline)
    after = client.get(f"/api/events/{ev['id']}/processing").json()
    assert (
        after["assets"] == {"ready": 2}
        and after["jobs"] == {"succeeded": 2}
        and after["faces_indexed"] == 4
    )
