"""Operations: orphan cleanup, provider migration with rollback, derivative regeneration and the
restore rehearsal, queue statistics (Phase 6.4). Real stores, real database. The u20/u22 labels in
the test names are this suite's own numbering; the official ids are U18 (cleanup) and U20
(migration/restore) - see docs/phases/PHASE_06_TEST_REPORT.md."""

from __future__ import annotations

import hashlib
import io
import json
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import text

from app import jobs, storageops, tombstones
from app.models import StorageMigration
from app.storage.base import canonical_key, object_key, staging_key
from app.worker import Pipeline, run_one
from tests.conftest import upload
from tests.uploads.helpers import (
    jpeg_bytes,
    new_event,
    run_cleanup,
    start,
    stored_keys,
    upload_single,
)


@pytest.fixture
def ev(client, owner):
    return new_event(client)


@pytest.fixture
def s3(registry):
    return registry.for_backend("local_s3")


def _put_orphan(s3, ev, kind="original", data=b"orphan bytes") -> str:
    key = canonical_key(uuid.UUID(ev["org_id"]), uuid.UUID(ev["id"]), uuid.uuid4(), kind)
    s3.put_bytes(key, data)
    return key


def _exists(store, key) -> bool:
    return store.exists(key)


# ---- U20: cleanup is a dry run by default and never touches what is in use ---------------------------
def test_u20_dry_run_reports_orphans_and_deletes_nothing(
    client, ev, s3, session_factory, registry, process
):
    upload_single(client, ev["id"], jpeg_bytes(1))
    process()
    kept = set(stored_keys(s3, ev))
    orphan = _put_orphan(s3, ev)
    stray_staging = staging_key(uuid.UUID(ev["org_id"]), uuid.UUID(ev["id"]), uuid.uuid4())
    s3.put_bytes(stray_staging, b"abandoned upload")

    report = run_cleanup(
        session_factory, registry, org_id=uuid.UUID(ev["org_id"])
    )  # apply defaults to False
    assert report.dry_run is True and report.deleted == 0
    assert report.orphan_objects >= 1 and report.orphan_staging >= 1
    assert orphan in report.samples["object"]
    assert _exists(s3, orphan) and _exists(s3, stray_staging)
    assert kept <= set(stored_keys(s3, ev))


def test_u20_cleanup_can_be_limited_to_one_workspace(client, ev, s3, session_factory, registry):
    """--org limits the sweep: another workspace's orphans are not even looked at."""
    mine = _put_orphan(s3, ev)
    foreign_ev = {"org_id": str(uuid.uuid4()), "id": str(uuid.uuid4())}
    theirs = _put_orphan(s3, foreign_ev)
    try:
        report = run_cleanup(session_factory, registry, apply=True, org_id=uuid.UUID(ev["org_id"]))
        assert report.deleted == 1 and report.orphan_objects == 1
        assert not _exists(s3, mine)
        assert _exists(s3, theirs)  # untouched
    finally:
        s3.delete(theirs)


def test_u20_apply_removes_only_orphans_and_never_referenced_objects(
    client, ev, s3, session_factory, registry, process, db
):
    a = upload_single(client, ev["id"], jpeg_bytes(2))["asset"]
    process()
    referenced = {r[0] for r in db.execute(text("SELECT key FROM storage_object")).all()}
    orphan = _put_orphan(s3, ev, "thumb")
    report = run_cleanup(session_factory, registry, apply=True)
    assert report.deleted >= 1 and report.errors == 0
    assert not _exists(s3, orphan)
    assert all(_exists(s3, k) for k in referenced)
    assert client.get(f"/api/assets/{a['id']}/thumb").status_code == 200
    again = run_cleanup(session_factory, registry, apply=True)  # idempotent
    assert again.deleted == 0 and again.orphan_objects == 0


def test_u20_a_young_object_is_never_an_orphan_yet(client, ev, s3, session_factory, registry):
    fresh = _put_orphan(s3, ev)  # maybe a file whose database row is about to be committed
    report = run_cleanup(session_factory, registry, apply=True, grace_seconds=3600)
    assert report.too_young >= 1 and report.deleted == 0 and _exists(s3, fresh)
    report = run_cleanup(session_factory, registry, apply=True, grace_seconds=0)
    assert report.deleted >= 1 and not _exists(s3, fresh)


def test_u20_an_object_that_becomes_referenced_after_the_listing_is_spared(
    client, ev, s3, session_factory, registry, monkeypatch
):
    victim = _put_orphan(s3, ev)
    real = storageops._referenced
    calls = []

    def racy(db, backend, keys):
        found = real(db, backend, keys)
        if victim in keys:
            calls.append(len(keys))
            if (
                len(calls) == 2
            ):  # the independent re-check just before deleting: now it IS referenced
                found.add(victim)
        return found

    monkeypatch.setattr(storageops, "_referenced", racy)
    report = run_cleanup(session_factory, registry, apply=True)
    assert report.skipped_on_recheck == 1 and _exists(s3, victim)


def test_u20_keys_a_deletion_manifest_still_owns_are_left_to_it(
    client, ev, s3, session_factory, registry, db
):
    key = _put_orphan(s3, ev)
    db.execute(
        text(
            "INSERT INTO deletion_tombstone (org_id, event_id, kind, subject_id, storage_keys) "
            "VALUES (:o, :e, 'asset', :s, CAST(:k AS jsonb))"
        ),
        {
            "o": ev["org_id"],
            "e": ev["id"],
            "s": str(uuid.uuid4()),
            "k": f'["{tombstones.entry("local_s3", key)}"]',
        },
    )
    db.commit()
    run_cleanup(session_factory, registry, apply=True)
    assert _exists(
        s3, key
    )  # not an orphan: a retry queue is about to remove it, with its own audit trail


def test_u20_foreign_files_outside_the_managed_prefix_are_never_touched(
    client, ev, s3, session_factory, registry
):
    s3.admin.put_object(Bucket=s3.bucket, Key="someone-elses/readme.txt", Body=b"not ours")
    run_cleanup(session_factory, registry, apply=True)
    assert (
        s3.admin.head_object(Bucket=s3.bucket, Key="someone-elses/readme.txt")["ContentLength"] == 8
    )
    s3.admin.delete_object(Bucket=s3.bucket, Key="someone-elses/readme.txt")


def test_u20_stale_multipart_uploads_are_aborted_but_live_ones_are_not(
    client, ev, s3, session_factory, registry, monkeypatch, db
):
    from app.config import get_settings
    from tests.uploads.helpers import big_jpeg, open_multiparts, upload_parts

    monkeypatch.setattr(get_settings(), "upload_multipart_threshold_bytes", 2 << 20)
    monkeypatch.setattr(get_settings(), "upload_part_bytes", 5 << 20)
    data = big_jpeg(seed=31)
    live = start(client, ev["id"], data).json()
    upload_parts(client, live, data, [1])
    abandoned_key = staging_key(uuid.UUID(ev["org_id"]), uuid.UUID(ev["id"]), uuid.uuid4())
    s3.create_multipart(abandoned_key, "image/jpeg")
    assert len(open_multiparts(s3, ev)) == 2

    dry = run_cleanup(session_factory, registry)
    assert (
        dry.stale_multipart >= 1
        and dry.multipart_aborted == 0
        and len(open_multiparts(s3, ev)) == 2
    )
    done = run_cleanup(session_factory, registry, apply=True)
    assert done.multipart_aborted >= 1
    live_key = db.execute(
        text("SELECT staging_key FROM upload_session WHERE id = :i"), {"i": live["id"]}
    ).scalar()
    assert [u.key for u in open_multiparts(s3, ev)] == [
        live_key
    ]  # only the abandoned one was aborted
    # the live upload can still finish
    upload_parts(client, live, data, [2])
    assert client.post(f"/api/uploads/{live['id']}/complete").status_code == 200


def test_u20_the_legacy_local_layout_is_report_only(
    client, ev, session_factory, registry, local_disk
):
    stray = object_key(
        uuid.UUID(ev["org_id"]), uuid.UUID(ev["id"]), uuid.uuid4(), "original", "jpg"
    )
    local_disk.put_bytes(stray, b"legacy orphan")
    with session_factory() as s:
        report = storageops.cleanup(
            s,
            registry,
            provider="local",
            grace=timedelta(seconds=0),
            apply=True,
            legacy_report=True,
            now=datetime.now(UTC) + timedelta(seconds=2),  # (file clocks and Python's differ by ms)
        )
    assert report.legacy_unreferenced == 1 and report.deleted == 0
    assert local_disk.exists(
        stray
    )  # legacy keys are not random: nothing is ever deleted automatically


# ---- U22: migration between providers, rollback, restore -----------------------------------------------
@pytest.fixture
def legacy_library(client, ev, registry, process, db):
    """Three photos on the legacy disk provider, fully processed (original + thumb + preview each)."""
    registry.default = "local"
    originals = {}
    for i in range(3):
        data = jpeg_bytes(50 + i)
        a = upload(client, ev["id"], data, f"p{i}.jpg").json()
        originals[a["id"]] = data
    process()
    registry.default = "local_s3"
    assert db.execute(text("SELECT count(DISTINCT backend) FROM storage_object")).scalar() == 1
    return originals


def _backends(db):
    return {
        r[0]: r[1]
        for r in db.execute(
            text("SELECT backend, count(*) FROM storage_object GROUP BY backend")
        ).all()
    }


def test_u22_migrate_copy_verify_cutover_then_rollback(
    client, ev, registry, session_factory, legacy_library, db, s3, local_disk
):
    org_id = uuid.UUID(ev["org_id"])
    with session_factory() as s:
        mig = storageops.plan_migration(s, registry, org_id=org_id, source="local", dest="local_s3")
        mid = mig.id
        assert mig.object_count == 9 and mig.byte_count > 0 and mig.state == "planned"
    assert _backends(db) == {"local": 9}  # planning changes nothing

    with session_factory() as s:
        stats = storageops.run_migration(s, registry, mid, batch=100)
    assert stats == {"copied": 9, "failed": 0, "remaining": 0}
    assert _backends(db) == {"local": 9}  # copied and verified, but NOT switched yet
    for r in db.execute(text("SELECT key, sha256 FROM storage_object")).all():
        assert (
            hashlib.sha256(s3.read_bytes(r.key)).hexdigest() == r.sha256
        )  # destination bytes verified

    with session_factory() as s:
        assert storageops.cutover(s, registry, mid) == 9
    assert _backends(db) == {"local_s3": 9}
    assert all(
        db.execute(text("SELECT bucket FROM storage_object")).scalars().all()[i] == s3.bucket
        for i in range(9)
    )
    for aid, data in legacy_library.items():
        assert (
            client.get(f"/api/assets/{aid}/original").content == data
        )  # served from the new provider
        assert client.get(f"/api/assets/{aid}/thumb").status_code == 200

    with session_factory() as s:
        assert storageops.rollback(s, registry, mid) == 9
    assert _backends(db) == {"local": 9}
    for aid, data in legacy_library.items():
        assert (
            client.get(f"/api/assets/{aid}/original").content == data
        )  # the source was never touched
    assert db.get(StorageMigration, mid).state == "rolled_back"


def test_u22_the_source_is_never_deleted_and_rollback_refuses_once_it_is_gone(
    client, ev, registry, session_factory, legacy_library, db, local_disk
):
    org_id = uuid.UUID(ev["org_id"])
    with session_factory() as s:
        mid = storageops.plan_migration(
            s, registry, org_id=org_id, source="local", dest="local_s3"
        ).id
        storageops.run_migration(s, registry, mid)
        storageops.cutover(s, registry, mid)
    assert len(local_disk.list_objects("").keys) == 9  # still all there after cutover
    victim = db.execute(text("SELECT key FROM storage_object LIMIT 1")).scalar()
    local_disk.delete(victim)  # an operator (rightly) cleans the old provider up later
    with (
        session_factory() as s,
        pytest.raises(storageops.MigrationError, match="source object is gone"),
    ):
        storageops.rollback(s, registry, mid)
    assert _backends(db) == {"local_s3": 9}  # refused, and nothing half-reverted


def test_u22_a_corrupted_source_is_never_propagated_and_blocks_cutover(
    client, ev, registry, session_factory, legacy_library, db, local_disk
):
    org_id = uuid.UUID(ev["org_id"])
    victim = db.execute(
        text("SELECT key FROM storage_object WHERE kind='original' LIMIT 1")
    ).scalar()
    local_disk.put_bytes(victim, b"bit rot", overwrite=True)
    with session_factory() as s:
        mid = storageops.plan_migration(
            s, registry, org_id=org_id, source="local", dest="local_s3"
        ).id
        for _ in range(3):  # retried up to the attempt limit
            stats = storageops.run_migration(s, registry, mid)
        assert stats == {
            "copied": 0,
            "failed": 1,
            "remaining": 1,
        }  # (nothing left that a retry can move)
        assert s.get(StorageMigration, mid).state == "failed"
        with pytest.raises(storageops.MigrationError):
            storageops.cutover(s, registry, mid)
    err = db.execute(text("SELECT error FROM storage_migration_item WHERE state='failed'")).scalar()
    assert err == "source_digest_mismatch"
    assert not registry.for_backend("local_s3").exists(
        victim
    )  # the corrupt bytes never reached the destination
    assert _backends(db) == {"local": 9}


def test_u22_a_bad_copy_is_detected_by_reading_the_destination_back(
    client, ev, registry, session_factory, legacy_library, db, monkeypatch
):
    org_id = uuid.UUID(ev["org_id"])
    real = storageops._digest_stream
    monkeypatch.setattr(
        storageops,
        "_digest_stream",
        lambda store, key: ("0" * 64, 1) if store.name == "local_s3" else real(store, key),
    )
    with session_factory() as s:
        mid = storageops.plan_migration(
            s, registry, org_id=org_id, source="local", dest="local_s3"
        ).id
        stats = storageops.run_migration(s, registry, mid)
    assert stats["copied"] == 0 and stats["failed"] == 9
    assert (
        db.execute(text("SELECT DISTINCT error FROM storage_migration_item")).scalar()
        == "destination_digest_mismatch"
    )
    assert _backends(db) == {"local": 9}


def test_u22_an_existing_different_object_at_the_destination_is_never_overwritten(
    client, ev, registry, session_factory, legacy_library, db, s3
):
    org_id = uuid.UUID(ev["org_id"])
    key = db.execute(text("SELECT key FROM storage_object WHERE kind='original' LIMIT 1")).scalar()
    s3.put_bytes(key, b"someone else's data")
    with session_factory() as s:
        mid = storageops.plan_migration(
            s, registry, org_id=org_id, source="local", dest="local_s3"
        ).id
        stats = storageops.run_migration(s, registry, mid)
    assert stats["failed"] == 1 and stats["copied"] == 8
    assert s3.read_bytes(key) == b"someone else's data"


def test_u22_migration_resumes_from_its_checkpoints_and_is_idempotent(
    client, ev, registry, session_factory, legacy_library, db, s3
):
    org_id = uuid.UUID(ev["org_id"])
    with session_factory() as s:
        mid = storageops.plan_migration(
            s, registry, org_id=org_id, source="local", dest="local_s3"
        ).id
        first = storageops.run_migration(s, registry, mid, batch=4)  # "interrupted" after 4 objects
    assert first == {"copied": 4, "failed": 0, "remaining": 5}
    with session_factory() as s:
        second = storageops.run_migration(s, registry, mid, batch=100)
        third = storageops.run_migration(s, registry, mid, batch=100)
        assert storageops.cutover(s, registry, mid) == 9
    assert second == {"copied": 5, "failed": 0, "remaining": 0} and third == {
        "copied": 0,
        "failed": 0,
        "remaining": 0,
    }


def test_u22_an_object_changed_after_planning_is_left_alone_at_cutover(
    client, ev, registry, session_factory, legacy_library, db
):
    org_id = uuid.UUID(ev["org_id"])
    with session_factory() as s:
        mid = storageops.plan_migration(
            s, registry, org_id=org_id, source="local", dest="local_s3"
        ).id
        storageops.run_migration(s, registry, mid)
    thumb_id = db.execute(text("SELECT id FROM storage_object WHERE kind='thumb' LIMIT 1")).scalar()
    db.execute(
        text("UPDATE storage_object SET key = 'v1/regenerated/elsewhere' WHERE id = :i"),
        {"i": thumb_id},
    )
    db.commit()
    with session_factory() as s:
        assert storageops.cutover(s, registry, mid) == 8
    assert (
        db.execute(text("SELECT error FROM storage_migration_item WHERE state='skipped'")).scalar()
        == "changed_before_cutover"
    )
    assert _backends(db) == {"local": 1, "local_s3": 8}


def test_u22_planning_rules(client, ev, registry, session_factory, legacy_library):
    org_id = uuid.UUID(ev["org_id"])
    with session_factory() as s:
        with pytest.raises(storageops.MigrationError):
            storageops.plan_migration(s, registry, org_id=org_id, source="local", dest="local")
        first = storageops.plan_migration(
            s, registry, org_id=org_id, source="local", dest="local_s3"
        )
        second = storageops.plan_migration(
            s, registry, org_id=org_id, source="local", dest="local_s3"
        )
        assert first.object_count == 9 and second.object_count == 0  # nothing is planned twice
        with pytest.raises(storageops.MigrationError, match="unknown workspace"):
            storageops.plan_migration(
                s, registry, org_id=uuid.uuid4(), source="local", dest="local_s3"
            )


def test_manifest_lists_every_stored_representation_without_any_secret(
    client, ev, session_factory, process
):
    """The manifest is the inventory a database backup needs to be a PHOTO backup: where each file
    lives, how long it must be and its SHA-256 - and nothing that could grant access."""
    first_bytes, second_bytes = jpeg_bytes(31), jpeg_bytes(32)
    a = upload_single(client, ev["id"], first_bytes)["asset"]
    b = upload_single(client, ev["id"], second_bytes)["asset"]
    process()
    assert client.post(f"/api/assets/{b['id']}/trash").status_code == 200
    org = uuid.UUID(ev["org_id"])
    with session_factory() as s:
        everything = storageops.export_manifest(s, org_id=org)
        live_only = storageops.export_manifest(s, org_id=org, include_trashed=False)
        nobody = storageops.export_manifest(s, org_id=uuid.uuid4())
        elsewhere = storageops.export_manifest(s, org_id=org, provider="local")
    assert everything["objects"] == 6 and live_only["objects"] == 3  # 2 photos x 3 representations
    assert nobody["objects"] == 0 and elsewhere["objects"] == 0
    originals = {e["asset_id"]: e for e in everything["entries"] if e["kind"] == "original"}
    assert originals[a["id"]]["sha256"] == hashlib.sha256(first_bytes).hexdigest()
    assert (
        originals[b["id"]]["bytes"] == len(second_bytes) and originals[b["id"]]["trashed"] is True
    )
    assert {e["kind"] for e in everything["entries"]} == {"original", "thumb", "preview"}
    assert all(e["provider"] == "local_s3" and e["bucket"] for e in everything["entries"])
    assert everything["bytes"] == sum(e["bytes"] for e in everything["entries"])
    blob = json.dumps(everything).lower()
    for forbidden in ("http://", "https://", "x-amz", "signature", "secret", "password", "token="):
        assert forbidden not in blob, f"manifest leaks {forbidden!r}"


def test_u22_restore_rehearsal_originals_plus_metadata_are_enough(
    client, ev, registry, session_factory, process, db, s3
):
    """Disaster: every thumbnail and preview is lost. Originals and the database survive."""
    originals = {}
    for i in range(3):
        data = jpeg_bytes(70 + i)
        a = upload_single(client, ev["id"], data)["asset"]
        originals[a["id"]] = data
    process()
    for kind in ("thumb", "preview"):  # lose the derivatives, objects and rows
        for r in db.execute(
            text("SELECT key FROM storage_object WHERE kind = :k"), {"k": kind}
        ).all():
            s3.delete(r.key)
    db.execute(text("DELETE FROM storage_object WHERE kind <> 'original'"))
    db.commit()

    with session_factory() as s:
        dry = storageops.regenerate_derivatives(s)
        assert dry == {"dry_run": True, "found": 3, "queued": 0}
        done = storageops.regenerate_derivatives(s, apply=True)
        assert done["queued"] == 3
    assert (
        client.get(f"/api/events/{ev['id']}/assets").json()["items"][0]["status"] == "ready"
    )  # visible meanwhile
    pipeline = Pipeline(registry, engine_factory=lambda: None)  # no face engine is needed
    while run_one(session_factory, pipeline, "restore"):
        pass
    for aid, data in originals.items():
        assert client.get(f"/api/assets/{aid}/original").content == data
        for kind in ("thumb", "preview"):
            r = client.get(f"/api/assets/{aid}/{kind}")
            assert r.status_code == 200 and r.content[:2] == b"\xff\xd8"
    assert storageops.regenerate_derivatives(db)["found"] == 0  # nothing left to repair


def test_a_new_recipe_rebuilds_derivatives_and_removes_the_old_ones_only_afterwards(
    client, ev, registry, session_factory, process, db, s3, monkeypatch
):
    from app.config import get_settings

    a = upload_single(client, ev["id"], jpeg_bytes(80, size=(900, 600)))["asset"]
    process()
    old = {
        r.kind: (r.key, r.recipe)
        for r in db.execute(
            text("SELECT kind, key, recipe FROM storage_object WHERE kind <> 'original'")
        ).all()
    }
    monkeypatch.setattr(get_settings(), "thumb_px", 200)
    with session_factory() as s:
        assert (
            storageops.regenerate_derivatives(s, apply=True)["found"] == 0
        )  # nothing is MISSING ...
        assert (
            storageops.regenerate_derivatives(s, stale_recipe=True, apply=True)["queued"] == 1
        )  # ... but one is stale
    process()
    new = {
        r.kind: (r.key, r.recipe)
        for r in db.execute(
            text("SELECT kind, key, recipe FROM storage_object WHERE kind <> 'original'")
        ).all()
    }
    assert new["thumb"][0] != old["thumb"][0] and new["thumb"][1] != old["thumb"][1]
    assert not s3.exists(old["thumb"][0]) and s3.exists(
        new["thumb"][0]
    )  # the old file goes after the commit
    assert client.get(f"/api/assets/{a['id']}/thumb").status_code == 200
    from PIL import Image

    assert (
        max(Image.open(io.BytesIO(client.get(f"/api/assets/{a['id']}/thumb").content)).size) <= 200
    )


# ---- queue statistics ----------------------------------------------------------------------------------
def test_queue_stats_describe_backlog_durations_retries_and_failures(
    client, ev, process, db, session_factory, registry
):
    for i in range(3):
        upload_single(client, ev["id"], jpeg_bytes(90 + i))
    before = storageops.queue_stats(db)
    assert before["jobs"] == {"process_asset:queued": 3}
    assert (
        before["oldest_queued_age_seconds"] is not None
        and before["duration_seconds"]["samples"] == 0
    )

    process()
    after = storageops.queue_stats(db)
    assert after["jobs"] == {"process_asset:succeeded": 3}
    assert after["oldest_queued_age_seconds"] is None
    assert after["duration_seconds"]["samples"] == 3
    assert 0 <= after["duration_seconds"]["p50"] <= after["duration_seconds"]["p95"]
    assert after["ready_assets"] == 3 and after["derivative_ratio"] == 1.0

    # a job that fails on every attempt is counted with its stable failure code
    upload_single(client, ev["id"], jpeg_bytes(99))

    class AlwaysFails(Pipeline):
        def handle(self, db_, job):
            from app.storage.base import TransientStorageError

            raise TransientStorageError("provider busy")

    bad = AlwaysFails(registry, engine_factory=lambda: None)
    for _ in range(10):
        db.execute(text("UPDATE processing_job SET run_at = now() WHERE state = 'queued'"))
        db.commit()
        if not run_one(session_factory, bad, "w"):
            break
    failed = storageops.queue_stats(db)
    assert (
        failed["failures_by_code"] == {"storage_transient": 1}
        or sum(failed["failures_by_code"].values()) == 1
    )
    assert failed["retried_jobs"] >= 1
    assert (
        db.execute(
            text("SELECT status, failure_code FROM media_asset WHERE status = 'failed'")
        ).one()
        is not None
    )


def test_jobs_leased_to_one_workspace_are_capped_when_fairness_is_switched_on(
    client, make_client, ev, db, monkeypatch, session_factory
):
    from app.config import get_settings
    from tests.conftest import register

    monkeypatch.setattr(get_settings(), "job_max_running_per_org", 2)
    for i in range(5):
        upload_single(client, ev["id"], jpeg_bytes(120 + i))
    other = make_client()
    register(other)
    other_ev = new_event(other)
    upload_single(other, other_ev["id"], jpeg_bytes(130))
    leased = []
    with session_factory() as s:
        while (job := jobs.lease_next(s, f"w{len(leased)}")) is not None:
            leased.append(job.org_id)
    per_org = {o: leased.count(o) for o in set(leased)}
    assert sorted(per_org.values()) == [
        1,
        2,
    ]  # the busy workspace holds at most 2; the other still gets its turn
