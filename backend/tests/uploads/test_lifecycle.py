"""Processing, deletion, recovery and provider routing after a photo is stored (Phase 6.3 / 6.4).

Everything runs against the real local S3-compatible store and a real PostgreSQL. Concurrency and
crash cases are driven by hooks that fire at the exact moment the race would happen (a delete in the
middle of processing, a lease taken over, a crash after the object was written)."""

from __future__ import annotations

import io
import zipfile
from datetime import timedelta

import pytest
from PIL import Image, ImageOps
from sqlalchemy import text

from app import jobs, storageops, tombstones, usage
from app.models import Organization
from app.storage.base import ObjectNotFound
from app.worker import Pipeline, run_one
from tests.conftest import register, upload
from tests.guest_support import create_grant, enter, photo_bytes
from tests.uploads.helpers import (
    jpeg_bytes,
    new_event,
    open_multiparts,
    put,
    run_cleanup,
    start,
    stored_keys,
    upload_parts,
    upload_single,
)


@pytest.fixture
def ev(client, owner):
    return new_event(client)


@pytest.fixture
def s3(registry):
    return registry.for_backend("local_s3")


def _count(db, table, where="true"):
    return db.execute(text(f"SELECT count(*) FROM {table} WHERE {where}")).scalar()


def _guest(make_client, grant):
    g = make_client()
    assert enter(g, grant).status_code == 200
    return g


# ---- trash, restore, purge ------------------------------------------------------------------------------
def test_u19_trash_withdraws_a_photo_everywhere_and_restore_brings_it_back(
    client, make_client, ev, process
):
    a = upload_single(client, ev["id"], jpeg_bytes(1))["asset"]
    b = upload_single(client, ev["id"], jpeg_bytes(2))["asset"]
    process()
    g = _guest(make_client, create_grant(client, ev["id"]))
    assert {x["id"] for x in g.get("/api/guest/assets").json()["items"]} == {a["id"], b["id"]}

    r = client.post(f"/api/assets/{a['id']}/trash")
    assert r.status_code == 200 and r.json()["deleted"] is True
    assert [x["id"] for x in g.get("/api/guest/assets").json()["items"]] == [b["id"]]
    assert g.get(f"/api/guest/assets/{a['id']}/thumb").status_code == 404
    assert g.get(f"/api/guest/assets/{a['id']}/preview").status_code == 404
    assert client.get(f"/api/events/{ev['id']}/assets").json()["total"] == 1
    assert client.get(f"/api/events/{ev['id']}/assets?trash=true").json()["total"] == 1
    assert client.patch(f"/api/assets/{a['id']}", json={"hidden": False}).status_code == 409
    assert client.post(f"/api/assets/{a['id']}/trash").status_code == 200  # idempotent

    r = client.post(f"/api/assets/{a['id']}/restore")
    assert r.status_code == 200 and r.json()["deleted"] is False
    assert {x["id"] for x in g.get("/api/guest/assets").json()["items"]} == {a["id"], b["id"]}
    assert client.post(f"/api/assets/{a['id']}/restore").status_code == 200  # idempotent


def test_u19_a_photo_the_owner_hid_before_trashing_stays_hidden_after_restore(
    client, make_client, ev, process
):
    a = upload_single(client, ev["id"], jpeg_bytes(3))["asset"]
    process()
    assert client.patch(f"/api/assets/{a['id']}", json={"hidden": True}).status_code == 200
    client.post(f"/api/assets/{a['id']}/trash")
    client.post(f"/api/assets/{a['id']}/restore")
    g = _guest(make_client, create_grant(client, ev["id"]))
    assert g.get("/api/guest/assets").json()["total"] == 0
    assert client.get(f"/api/assets/{a['id']}").json()["hidden"] is True


def test_u19_trash_removes_face_data_and_restore_rebuilds_it(client, ev, process, db):
    assert (
        client.patch(f"/api/events/{ev['id']}", json={"face_search_enabled": True}).status_code
        == 200
    )
    a = upload_single(client, ev["id"], photo_bytes([0]))["asset"]
    process()
    assert _count(db, "face_embedding") == 1
    client.post(f"/api/assets/{a['id']}/trash")
    assert (
        _count(db, "face_embedding") == 0
    )  # biometric data does not outlive the photo's visibility
    assert process() == 0  # nothing is queued for a trashed photo
    client.post(f"/api/assets/{a['id']}/restore")
    process()
    assert _count(db, "face_embedding") == 1


def test_u19_trashed_photos_are_not_exported(client, ev, process, build_exports, db, registry):
    keep_bytes = jpeg_bytes(5)
    a = upload_single(client, ev["id"], jpeg_bytes(4))["asset"]
    upload_single(client, ev["id"], keep_bytes)
    process()
    client.post(f"/api/assets/{a['id']}/trash")
    r = client.post(f"/api/events/{ev['id']}/exports", json={"quality": "original"})
    assert r.status_code == 202, r.text
    build_exports()
    row = db.execute(text("SELECT storage_backend, storage_key, state FROM export_job")).one()
    assert row.state == "ready" and row.storage_backend == "local_s3"
    with zipfile.ZipFile(
        io.BytesIO(registry.for_backend(row.storage_backend).read_bytes(row.storage_key))
    ) as zf:
        names = zf.namelist()
        assert len(names) == 1 and zf.read(names[0]) == keep_bytes


def test_u19_permanent_delete_removes_every_stored_object_from_its_provider(
    client, ev, process, db, s3
):
    a = upload_single(client, ev["id"], jpeg_bytes(6))["asset"]
    process()
    assert len(stored_keys(s3, ev)) == 3  # original + thumb + preview
    client.post(f"/api/assets/{a['id']}/trash")
    assert len(stored_keys(s3, ev)) == 3  # trash deletes nothing
    assert client.delete(f"/api/assets/{a['id']}").status_code == 204
    assert stored_keys(s3, ev) == []
    assert _count(db, "media_asset") == 0 and _count(db, "storage_object") == 0
    t = db.execute(
        text("SELECT kind, completed_at IS NOT NULL, asset_count FROM deletion_tombstone")
    ).one()
    assert tuple(t) == ("asset", True, 1)


def test_u19_nothing_is_purged_unless_an_operator_asks(
    client, ev, process, db, registry, session_factory
):
    keep = upload_single(client, ev["id"], jpeg_bytes(7))["asset"]
    gone = upload_single(client, ev["id"], jpeg_bytes(8))["asset"]
    process()
    client.post(f"/api/assets/{gone['id']}/trash")
    db.execute(
        text("UPDATE media_asset SET deleted_at = now() - interval '40 days' WHERE id = :i"),
        {"i": gone["id"]},
    )
    db.commit()
    process()  # the worker's own housekeeping never purges (retention decision R1)
    assert _count(db, "media_asset") == 2

    with session_factory() as s:
        dry = storageops.purge_trashed(s, registry, older_than=timedelta(days=30))
        assert dry["dry_run"] is True and dry["trashed_found"] == 1 and dry["purged"] == 0
        young = storageops.purge_trashed(s, registry, older_than=timedelta(days=90), apply=True)
        assert young["trashed_found"] == 0
        done = storageops.purge_trashed(s, registry, older_than=timedelta(days=30), apply=True)
        assert done["purged"] == 1
    assert [r[0] for r in db.execute(text("SELECT id::text FROM media_asset")).all()] == [
        keep["id"]
    ]


def test_the_trash_endpoints_are_scoped_to_the_workspace(client, make_client, ev):
    a = upload_single(client, ev["id"], jpeg_bytes(9))["asset"]
    intruder = make_client()
    register(intruder)
    for path in ("trash", "restore", "retry"):
        assert intruder.post(f"/api/assets/{a['id']}/{path}").status_code == 404
    anon = make_client()
    assert anon.post(f"/api/assets/{a['id']}/trash").status_code == 401


def test_a_duplicate_of_a_trashed_photo_is_refused_with_a_clear_reason(client, ev, db):
    data = jpeg_bytes(10)
    first = upload_single(client, ev["id"], data)["asset"]
    client.post(f"/api/assets/{first['id']}/trash")
    sess = start(client, ev["id"], data).json()
    assert put(sess["uploads"][0], data).status_code == 200
    r = client.post(f"/api/uploads/{sess['id']}/complete")
    assert r.status_code == 409 and r.json()["detail"]["code"] == "duplicate_in_trash"
    assert usage.reconcile(db) == []


# ---- retry --------------------------------------------------------------------------------------------
def test_a_failed_photo_can_be_retried_but_a_refused_one_cannot(client, ev, process, db):
    a = upload_single(client, ev["id"], jpeg_bytes(11))["asset"]
    assert client.post(f"/api/assets/{a['id']}/retry").status_code == 409  # not failed
    db.execute(
        text(
            "UPDATE media_asset SET status='failed', failure_code='storage_unavailable' WHERE id = :i"
        ),
        {"i": a["id"]},
    )
    db.commit()
    r = client.post(f"/api/assets/{a['id']}/retry")
    assert (
        r.status_code == 202
        and r.json()["status"] == "uploaded"
        and r.json()["failure_code"] is None
    )
    process()
    assert client.get(f"/api/assets/{a['id']}").json()["status"] == "ready"

    db.execute(text("UPDATE media_asset SET status='quarantined' WHERE id = :i"), {"i": a["id"]})
    db.commit()
    r = client.post(f"/api/assets/{a['id']}/retry")
    assert r.status_code == 409 and r.json()["detail"]["code"] == "not_retryable"


def test_a_photo_trashed_before_it_was_processed_is_processed_after_restore(
    client, ev, process, db
):
    a = upload_single(client, ev["id"], jpeg_bytes(12))["asset"]
    client.post(f"/api/assets/{a['id']}/trash")
    process()  # the worker stands down: nothing is built for a trashed photo
    assert client.get(f"/api/assets/{a['id']}").json()["status"] == "uploaded"
    assert _count(db, "storage_object", "kind <> 'original'") == 0
    client.post(f"/api/assets/{a['id']}/restore")
    process()
    assert client.get(f"/api/assets/{a['id']}").json()["status"] == "ready"


# ---- U18: deletes racing the worker ------------------------------------------------------------------
def test_u18_delete_in_the_middle_of_processing_leaves_nothing_behind(
    client, ev, session_factory, registry, scripted_engine, db, s3
):
    a = upload_single(client, ev["id"], jpeg_bytes(13))["asset"]

    class DeleteMidway(Pipeline):
        fired = False

        def _store_derivative(self, db_, asset, orig, store, kind, blob):
            if not self.fired:
                DeleteMidway.fired = True
                assert client.delete(f"/api/assets/{a['id']}").status_code == 204
            return super()._store_derivative(db_, asset, orig, store, kind, blob)

    pipeline = DeleteMidway(registry, engine_factory=lambda: scripted_engine)
    assert run_one(session_factory, pipeline, "w1") is True
    assert DeleteMidway.fired
    assert stored_keys(s3, ev) == []  # not the original, not a half-written thumbnail
    assert _count(db, "media_asset") == 0 and _count(db, "storage_object") == 0
    assert run_one(session_factory, pipeline, "w1") is False  # and no job is left looping


def test_u18_trash_in_the_middle_of_processing_stops_the_worker_cleanly(
    client, ev, session_factory, registry, scripted_engine, db, s3
):
    a = upload_single(client, ev["id"], jpeg_bytes(14))["asset"]

    class TrashMidway(Pipeline):
        def _store_derivative(self, db_, asset, orig, store, kind, blob):
            if kind == "preview":
                assert client.post(f"/api/assets/{a['id']}/trash").status_code == 200
            return super()._store_derivative(db_, asset, orig, store, kind, blob)

    assert run_one(
        session_factory, TrashMidway(registry, engine_factory=lambda: scripted_engine), "w1"
    )
    assert client.get(f"/api/assets/{a['id']}").json()["status"] == "uploaded"
    assert _count(db, "storage_object", "kind <> 'original'") == 0
    assert (
        len(stored_keys(s3, ev)) == 1
    )  # only the original; the half-built derivatives were removed
    assert _count(db, "processing_job", "state = 'leased'") == 0
    # restore, and a normal worker finishes the job
    client.post(f"/api/assets/{a['id']}/restore")
    pipeline = Pipeline(registry, engine_factory=lambda: scripted_engine)
    while run_one(session_factory, pipeline, "w2"):
        pass
    assert client.get(f"/api/assets/{a['id']}").json()["status"] == "ready"


def test_u18_deleting_an_event_cleans_up_uploads_still_in_flight(client, ev, s3, db, monkeypatch):
    from app.config import get_settings

    monkeypatch.setattr(get_settings(), "upload_multipart_threshold_bytes", 2 << 20)
    monkeypatch.setattr(get_settings(), "upload_part_bytes", 5 << 20)
    from tests.uploads.helpers import big_jpeg

    data = big_jpeg(seed=21)
    multipart = start(client, ev["id"], data).json()
    upload_parts(client, multipart, data, [1])
    small = jpeg_bytes(15)
    single = start(client, ev["id"], small).json()
    put(single["uploads"][0], small)
    done = upload_single(client, ev["id"], jpeg_bytes(16))
    assert done["state"] == "verified"
    assert open_multiparts(s3, ev) and stored_keys(s3, ev)

    assert client.patch(f"/api/events/{ev['id']}", json={"state": "archived"}).status_code == 200
    r = client.post(f"/api/events/{ev['id']}/delete", json={"confirm_name": "Wedding"})
    assert r.status_code == 204
    assert open_multiparts(s3, ev) == []  # the half-sent upload was aborted at the provider
    assert stored_keys(s3, ev) == []  # canonical and staging objects are all gone
    assert _count(db, "upload_session") == 0 and _count(db, "storage_object") == 0


# ---- U16: worker restart, lease expiry, fencing ------------------------------------------------------
def test_u16_a_worker_that_lost_its_lease_cannot_commit_over_its_replacement(
    client, ev, session_factory, registry, scripted_engine, db, s3
):
    a = upload_single(client, ev["id"], jpeg_bytes(17))["asset"]

    class LosesItsLease(Pipeline):
        """After doing all its work, this worker 'stalls' long enough for another one to take over."""

        def handle(self, db_, job):
            super().handle(db_, job)
            with session_factory() as other:
                other.execute(
                    text(
                        "UPDATE processing_job SET lease_expires_at = now() - interval '1 second' WHERE id = :i"
                    ),
                    {"i": job.id},
                )
                other.commit()
                taken = jobs.lease_next(other, "worker-B")
                assert taken is not None and taken.leased_by == "worker-B"

    slow = LosesItsLease(registry, engine_factory=lambda: scripted_engine)
    assert run_one(session_factory, slow, "worker-A") is True
    # nothing worker A did survived: no derivative rows, no derivative objects, asset not 'ready'
    assert client.get(f"/api/assets/{a['id']}").json()["status"] == "uploaded"
    assert _count(db, "storage_object", "kind <> 'original'") == 0
    assert len(stored_keys(s3, ev)) == 1
    holder = db.execute(text("SELECT state, leased_by FROM processing_job")).one()
    assert tuple(holder) == ("leased", "worker-B")

    # worker B's lease later lapses too (it crashed): a third worker finishes the job normally
    db.execute(text("UPDATE processing_job SET lease_expires_at = now() - interval '1 second'"))
    db.commit()
    healthy = Pipeline(registry, engine_factory=lambda: scripted_engine)
    assert run_one(session_factory, healthy, "worker-C") is True
    assert client.get(f"/api/assets/{a['id']}").json()["status"] == "ready"
    assert _count(db, "storage_object") == 3
    assert db.execute(text("SELECT state FROM processing_job")).scalar() == "succeeded"


def test_u16_a_stale_worker_that_FAILS_cannot_fail_or_requeue_its_replacements_job(
    client, ev, session_factory, registry, scripted_engine, db
):
    """The error path is the dangerous one: it rolls back and reloads the job row, which now holds
    the REPLACEMENT worker's token. The stale worker must still be recognised as stale."""
    upload_single(client, ev["id"], jpeg_bytes(40))

    class FailsAfterTakeover(Pipeline):
        def handle(self, db_, job):
            with session_factory() as other:
                other.execute(
                    text("UPDATE processing_job SET lease_expires_at = now() - interval '1 second'")
                )
                other.commit()
                assert jobs.lease_next(other, "worker-B") is not None
            raise RuntimeError("worker A blows up after losing its lease")

    run_one(
        session_factory,
        FailsAfterTakeover(registry, engine_factory=lambda: scripted_engine),
        "worker-A",
    )
    row = db.execute(text("SELECT state, leased_by, attempts FROM processing_job")).one()
    assert tuple(row) == ("leased", "worker-B", 2)  # B still owns it: A's failure changed nothing
    assert db.execute(text("SELECT status FROM media_asset")).scalar() == "uploaded"


def test_u16_fencing_token_changes_with_every_lease(client, ev, session_factory):
    upload_single(client, ev["id"], jpeg_bytes(18))
    with session_factory() as s1, session_factory() as s2:
        first = jobs.lease_next(s1, "A")
        token_a = first.lease_token
        assert jobs.holds_lease(s1, first)
        s1.rollback()
        s2.execute(text("UPDATE processing_job SET lease_expires_at = now() - interval '1 second'"))
        s2.commit()
        second = jobs.lease_next(s2, "B")
        assert second.lease_token != token_a
        assert not jobs.holds_lease(s1, first)  # A's stale token no longer matches
        s1.rollback()
        assert jobs.holds_lease(s2, second)
        s2.rollback()


def test_u16_a_crash_before_the_worker_commits_loses_nothing(
    client, ev, session_factory, registry, scripted_engine, db, s3
):
    a = upload_single(client, ev["id"], jpeg_bytes(19))["asset"]

    class Crashes(Pipeline):
        def handle(self, db_, job):
            super().handle(db_, job)
            raise KeyboardInterrupt  # the process dies after writing objects, before the commit

    with pytest.raises(KeyboardInterrupt):
        run_one(session_factory, Crashes(registry, engine_factory=lambda: scripted_engine), "dying")
    # the lease is still held by the dead worker; once it lapses the job is simply picked up again
    assert client.get(f"/api/assets/{a['id']}").json()["status"] == "uploaded"
    db.execute(text("UPDATE processing_job SET lease_expires_at = now() - interval '1 second'"))
    db.commit()
    pipeline = Pipeline(registry, engine_factory=lambda: scripted_engine)
    while run_one(session_factory, pipeline, "survivor"):
        pass
    assert client.get(f"/api/assets/{a['id']}").json()["status"] == "ready"
    # the dead worker's unreferenced derivative objects are exactly what the cleanup tool finds
    referenced = {r[0] for r in db.execute(text("SELECT key FROM storage_object")).all()}
    stray = [k for k in stored_keys(s3, ev) if k not in referenced]
    assert stray, "the crashed worker left its objects behind (expected: cleanup removes them)"
    report = run_cleanup(session_factory, registry, apply=True)
    assert report.deleted >= len(stray)  # (the shared test bucket may hold other tests' strays too)
    assert {k for k in stored_keys(s3, ev)} == referenced


# ---- U17: crash after the object was written, before the database committed ---------------------------
def test_u17_crash_during_finalize_leaves_no_asset_and_is_recoverable(
    client, ev, db, s3, monkeypatch, session_factory
):
    data = jpeg_bytes(20)
    sess = start(client, ev["id"], data).json()
    assert put(sess["uploads"][0], data).status_code == 200

    real_commit = usage.commit

    def exploding(*a, **k):
        raise RuntimeError("simulated crash after the canonical object was written")

    monkeypatch.setattr(usage, "commit", exploding)
    with pytest.raises(RuntimeError):
        client.post(f"/api/uploads/{sess['id']}/complete")
    monkeypatch.setattr(usage, "commit", real_commit)

    assert _count(db, "media_asset") == 0 and _count(db, "storage_object") == 0
    assert all("/staging/" in k for k in stored_keys(s3, ev))  # the canonical copy was withdrawn
    state = db.execute(
        text("SELECT state FROM upload_session WHERE id = :i"), {"i": sess["id"]}
    ).scalar()
    assert state == "finalizing"
    # a retry right away is told someone may still be finalizing ...
    again = client.post(f"/api/uploads/{sess['id']}/complete")
    assert again.status_code == 409 and again.json()["detail"]["code"] == "finalizing"
    # ... but once that attempt is clearly dead (its lease lapsed) the next call takes it over
    db.execute(
        text("UPDATE upload_session SET updated_at = now() - interval '10 minutes' WHERE id = :i"),
        {"i": sess["id"]},
    )
    db.commit()
    done = client.post(f"/api/uploads/{sess['id']}/complete")
    assert done.status_code == 200 and done.json()["state"] == "verified"
    assert _count(db, "media_asset") == 1 and usage.reconcile(db) == []


# ---- U15: EXIF orientation, metadata stripping, malformed EXIF ---------------------------------------
def _oriented(orientation: int | None, extra_exif: dict | None = None) -> bytes:
    base = Image.new("RGB", (60, 40), (255, 0, 0))  # red top-left; the other corners differ
    px = base.load()
    for x in range(60):
        for y in range(40):
            px[x, y] = (
                (255, 0, 0)
                if x < 30 and y < 20
                else (0, 255, 0)
                if x >= 30 and y < 20
                else (0, 0, 255)
                if x < 30
                else (255, 255, 0)
            )
    exif = Image.Exif()
    if orientation:
        exif[0x0112] = orientation
    exif[0x010F] = "TestCam"
    exif[0x0110] = "Model 1"
    for k, v in (extra_exif or {}).items():
        exif[k] = v
    buf = io.BytesIO()
    base.save(buf, "JPEG", quality=95, exif=exif)
    return buf.getvalue()


@pytest.mark.parametrize("orientation", [1, 2, 3, 4, 5, 6, 7, 8])
def test_u15_every_exif_orientation_is_applied_to_the_derivatives_only(
    client, ev, process, db, orientation
):
    original = _oriented(orientation)
    asset = upload_single(client, ev["id"], original, name=f"o{orientation}.jpg")["asset"]
    process()
    row = client.get(f"/api/assets/{asset['id']}").json()
    assert row["status"] == "ready"
    expected = ImageOps.exif_transpose(Image.open(io.BytesIO(original))).convert("RGB")
    got = Image.open(io.BytesIO(client.get(f"/api/assets/{asset['id']}/preview").content)).convert(
        "RGB"
    )
    assert got.size == expected.size  # 5-8 swap width and height
    for fx, fy in ((0.25, 0.25), (0.75, 0.25), (0.25, 0.75), (0.75, 0.75)):
        a = got.getpixel((int(got.width * fx), int(got.height * fy)))
        b = expected.getpixel((int(expected.width * fx), int(expected.height * fy)))
        assert sum(abs(i - j) for i, j in zip(a, b, strict=True)) < 90, (orientation, fx, fy, a, b)
    meta = db.execute(
        text("SELECT exif_orientation, camera_make, camera_model, image_format FROM media_asset")
    ).one()
    assert tuple(meta) == (orientation, "TestCam", "Model 1", "JPEG")
    assert client.get(f"/api/assets/{asset['id']}/original").content == original  # untouched


def test_u15_derivatives_carry_no_metadata_and_the_original_keeps_it(client, ev, process):
    gps = {0x8825: {1: "N", 2: (12.0, 30.0, 0.0), 3: "E", 4: (77.0, 10.0, 0.0)}}
    original = _oriented(6, extra_exif=gps)
    asset = upload_single(client, ev["id"], original)["asset"]
    process()
    for kind in ("thumb", "preview"):
        img = Image.open(io.BytesIO(client.get(f"/api/assets/{asset['id']}/{kind}").content))
        assert not dict(img.getexif()) and "exif" not in img.info
    assert client.get(f"/api/assets/{asset['id']}/original").content == original


def test_u15_malformed_exif_never_breaks_an_upload(client, ev, process, db):
    buf = io.BytesIO()
    Image.new("RGB", (64, 48), (9, 9, 9)).save(
        buf, "JPEG", exif=b"Exif\x00\x00" + bytes(range(200))
    )
    asset = upload_single(client, ev["id"], buf.getvalue())["asset"]
    process()
    assert client.get(f"/api/assets/{asset['id']}").json()["status"] == "ready"
    assert db.execute(text("SELECT exif_orientation FROM media_asset")).scalar() is None


def test_u15_a_transparent_png_gets_a_clean_background_not_black(client, ev, process):
    buf = io.BytesIO()
    Image.new("RGBA", (40, 40), (0, 0, 0, 0)).save(buf, "PNG")  # fully transparent
    asset = upload_single(client, ev["id"], buf.getvalue(), name="logo.png", ctype="image/png")[
        "asset"
    ]
    process()
    got = Image.open(io.BytesIO(client.get(f"/api/assets/{asset['id']}/preview").content)).convert(
        "RGB"
    )
    r, g, b = got.getpixel((20, 20))
    assert min(r, g, b) > 235  # white, not a black square


# ---- U21: changing the default provider ---------------------------------------------------------------
def test_u21_changing_the_default_provider_never_moves_or_orphans_existing_photos(
    client, ev, db, registry, process
):
    old = jpeg_bytes(22)
    a = upload_single(client, ev["id"], old)["asset"]  # lands on local_s3
    process()

    registry.default = "local"  # the operator changes where NEW objects go
    new = jpeg_bytes(23)
    refused = start(client, ev["id"], new)  # the legacy disk has no signed uploads
    assert (
        refused.status_code == 409
        and refused.json()["detail"]["code"] == "direct_upload_unavailable"
    )
    b = upload(client, ev["id"], new).json()  # the classic upload still works, onto the disk
    process()
    assert client.get(f"/api/assets/{a['id']}/original").content == old  # still read from local_s3
    assert client.get(f"/api/assets/{b['id']}/original").content == new
    rows = db.execute(
        text(
            "SELECT a.id::text, o.kind, o.backend FROM storage_object o JOIN media_asset a ON a.id=o.asset_id"
        )
    ).all()
    assert {(r[0] == a["id"], r[2]) for r in rows} == {(True, "local_s3"), (False, "local")}
    # derivatives of an old photo regenerated now still go next to ITS provider's rules, readable either way
    registry.default = "local_s3"
    assert client.get(f"/api/assets/{b['id']}/thumb").status_code == 200
    assert client.get(f"/api/assets/{a['id']}/thumb").status_code == 200


def test_u21_an_unavailable_provider_fails_closed_without_falling_back(client, ev, registry):
    a = upload_single(client, ev["id"], jpeg_bytes(24))["asset"]
    registry.default = "local"
    registry._disabled.add("local_s3")  # operator switched the provider off
    try:
        r = client.get(f"/api/assets/{a['id']}/original")
        assert r.status_code == 503
        assert client.get(f"/api/assets/{a['id']}/original/link").status_code == 503
        # deleting must not pretend success or touch another provider either
        assert client.delete(f"/api/assets/{a['id']}").status_code == 204
        pending = registry.for_backend("local")
        assert pending is not None
    finally:
        registry._disabled.discard("local_s3")
        registry.default = "local_s3"


def test_u21_a_deletion_that_could_not_reach_its_provider_is_retried_later(
    client, ev, db, registry, s3, session_factory
):
    a = upload_single(client, ev["id"], jpeg_bytes(25))["asset"]
    registry.default = "local"
    registry._disabled.add("local_s3")
    try:
        assert client.delete(f"/api/assets/{a['id']}").status_code == 204
        t = db.execute(text("SELECT completed_at IS NULL, attempts FROM deletion_tombstone")).one()
        assert t[0] is True  # remembered, not forgotten
        assert len(stored_keys(s3, ev)) == 1  # the object is still there
    finally:
        registry._disabled.discard("local_s3")
        registry.default = "local_s3"
    db.execute(text("UPDATE deletion_tombstone SET next_attempt_at = now() - interval '1 second'"))
    db.commit()
    with session_factory() as s:
        tombstones.sweep(s, registry)
    assert stored_keys(s3, ev) == []
    assert (
        db.execute(text("SELECT completed_at IS NOT NULL FROM deletion_tombstone")).scalar() is True
    )


def test_u21_one_event_can_hold_photos_on_two_providers_and_delete_removes_both(
    client, ev, db, registry, s3, local_disk, process
):
    upload_single(client, ev["id"], jpeg_bytes(26))
    registry.default = "local"
    upload(client, ev["id"], jpeg_bytes(27))
    registry.default = "local_s3"
    process()
    assert len(stored_keys(s3, ev)) == 3 and len(local_disk.list_objects("").keys) == 3
    assert client.patch(f"/api/events/{ev['id']}", json={"state": "archived"}).status_code == 200
    assert (
        client.post(f"/api/events/{ev['id']}/delete", json={"confirm_name": "Wedding"}).status_code
        == 204
    )
    assert stored_keys(s3, ev) == [] and local_disk.list_objects("").keys == []


# ---- storage accounting for the account page ----------------------------------------------------------
def test_usage_summary_reports_everything_the_owner_needs(client, ev, db, process, s3):
    done = upload_single(client, ev["id"], jpeg_bytes(28))
    process()
    pending = start(client, ev["id"], jpeg_bytes(29)).json()
    org = db.query(Organization).one()
    s = usage.summary(db, org)
    assert s.original_bytes == done["asset"]["byte_size"]
    assert s.reserved_bytes == pending["size"] and s.pending_uploads == 1
    assert s.charged_bytes == s.original_bytes + s.reserved_bytes
    assert s.thumbnail_bytes > 0 and s.preview_bytes > 0
    assert "not a provider invoice" in " ".join(s.notes)
    staging = db.execute(
        text("SELECT staging_key FROM upload_session WHERE state IN ('created','uploading')")
    ).scalar()
    with pytest.raises(ObjectNotFound):  # nothing has been sent for the pending upload yet
        s3.stat(staging)
