"""Phase 6.5: staged-upload replay, cancellation, abandoned sessions, orphan reporting and re-adoption
of orphans after a database restore (P6-B08, P6-B21).

Real S3-compatible store, real database. Simulated: "a restored older database" is made by deleting
rows (the objects stay in the bucket, exactly as after a restore); a "replay" is a second PUT to the
signed URL of an upload that already finished - the thing an attacker or a retrying browser does.
"""

from __future__ import annotations

import hashlib
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import text

from app import storageops, tombstones, uploads
from app.storage.base import canonical_key
from tests.uploads.helpers import (
    jpeg_bytes,
    new_event,
    put,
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


def _sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


# ---- replay of a signed upload URL (P6-B08) -----------------------------------------------------
def test_replaying_a_finished_upload_url_cannot_change_the_stored_original(
    client, ev, session_factory, registry, s3, process, db
):
    original = jpeg_bytes(31)
    r = start(client, ev["id"], original)
    sess = r.json()
    url_info = sess["uploads"][0]
    assert put(url_info, original).status_code == 200
    asset = client.post(f"/api/uploads/{sess['id']}/complete").json()["asset"]
    process()
    assert client.get(f"/api/assets/{asset['id']}/original").content == original

    # the replay: the same URL, different bytes of the same length, after the upload was verified
    evil = bytes(reversed(original))
    assert len(evil) == len(original)
    replay = put(url_info, evil)
    assert replay.status_code in (200, 403)  # a store may accept or refuse; both are fine for us

    # the photo is served from its OWN canonical object: untouched either way
    assert client.get(f"/api/assets/{asset['id']}/original").content == original
    assert _sha(client.get(f"/api/assets/{asset['id']}/original").content) == _sha(original)

    # if the store accepted the replay, one orphan staging object exists: reported, then removed
    dry = run_cleanup(session_factory, registry, org_id=uuid.UUID(ev["org_id"]))
    assert dry.dry_run and dry.deleted == 0
    if replay.status_code == 200:
        assert dry.orphan_staging == 1 and dry.orphan_bytes >= len(evil)
        applied = run_cleanup(session_factory, registry, apply=True, org_id=uuid.UUID(ev["org_id"]))
        assert applied.deleted == 1 and applied.orphan_staging == 1
    after = run_cleanup(session_factory, registry, org_id=uuid.UUID(ev["org_id"]))
    assert after.orphan_staging == 0
    assert client.get(f"/api/assets/{asset['id']}/original").content == original
    # and no signed URL or credential appears in what the report shows
    assert "X-Amz" not in str(dry.as_dict())


def test_replaying_over_the_staged_bytes_before_complete_is_caught_by_verification(
    client, ev, process
):
    data = jpeg_bytes(32)
    declared = _sha(data)
    r = start(client, ev["id"], data, sha256=declared)
    sess = r.json()
    url_info = sess["uploads"][0]
    assert put(url_info, data).status_code == 200
    # a second PUT with other bytes of the SAME length lands before the client says "complete"
    swapped = bytes(reversed(data))
    assert put(url_info, swapped).status_code == 200
    done = client.post(f"/api/uploads/{sess['id']}/complete")
    assert done.status_code in (415, 422), done.text  # digest_mismatch / corrupt_image: refused
    assert client.get(f"/api/events/{ev['id']}/assets").json()["total"] == 0


# ---- cancellation and abandonment ------------------------------------------------------------------
def test_cancel_removes_the_staged_bytes_and_releases_the_reservation(
    client, ev, s3, db, session_factory, registry
):
    data = jpeg_bytes(33)
    sess = start(client, ev["id"], data).json()
    assert put(sess["uploads"][0], data).status_code == 200
    assert any("/staging/" in k for k in stored_keys(s3, ev))
    assert client.post(f"/api/uploads/{sess['id']}/cancel").status_code == 200
    assert not any("/staging/" in k for k in stored_keys(s3, ev))
    row = db.execute(
        text("SELECT state, reserved_bytes FROM upload_session WHERE id = :i"), {"i": sess["id"]}
    ).one()
    assert tuple(row) == ("canceled", 0)
    # a late PUT to the old URL recreates a staging object: it is an orphan, cleanup reports it
    late = put(sess["uploads"][0], data)
    if late.status_code == 200:
        assert (
            run_cleanup(session_factory, registry, org_id=uuid.UUID(ev["org_id"])).orphan_staging
            == 1
        )
        assert (
            run_cleanup(
                session_factory, registry, apply=True, org_id=uuid.UUID(ev["org_id"])
            ).deleted
            == 1
        )
    assert not any("/staging/" in k for k in stored_keys(s3, ev))


def test_an_abandoned_session_expires_releases_its_bytes_and_leaves_no_staging_object(
    client, ev, s3, db, session_factory, registry
):
    data = jpeg_bytes(34)
    sess = start(client, ev["id"], data).json()
    assert put(sess["uploads"][0], data).status_code == 200  # uploaded but never completed
    db.execute(
        text("UPDATE upload_session SET expires_at = :t WHERE id = :i"),
        {"t": datetime.now(UTC) - timedelta(minutes=1), "i": sess["id"]},
    )
    db.commit()
    with session_factory() as s:
        n = uploads.expire_stale(s, registry)
    assert n == 1
    row = db.execute(
        text("SELECT state, reserved_bytes FROM upload_session WHERE id = :i"), {"i": sess["id"]}
    ).one()
    assert tuple(row) == ("expired", 0)
    assert not any("/staging/" in k for k in stored_keys(s3, ev))
    done = client.post(f"/api/uploads/{sess['id']}/complete")
    assert done.status_code == 409 and done.json()["detail"]["code"] == "upload_expired"


def test_operational_cleanup_of_temporary_uploads_is_not_event_retention(
    client, ev, process, db, session_factory, registry
):
    """Cleanup only ever touches objects NO database row refers to; a photo is never an orphan, however
    old, and the manual retention command (purge-trash) is the only thing that ends a photo's life."""
    a = upload_single(client, ev["id"], jpeg_bytes(35))["asset"]
    process()
    client.post(f"/api/assets/{a['id']}/trash")
    old = datetime.now(UTC) + timedelta(days=400)  # judge everything "very old"
    with session_factory() as s:
        report = storageops.cleanup(
            s,
            registry,
            provider="local_s3",
            grace=timedelta(seconds=0),
            apply=True,
            now=old,
            org_id=uuid.UUID(ev["org_id"]),
        )
    assert report.deleted == 0  # trashed photos are still referenced
    assert client.get(f"/api/assets/{a['id']}/original").status_code == 200
    with session_factory() as s:  # purge-trash without --apply is a report
        dry = storageops.purge_trashed(s, registry, older_than=timedelta(days=0), apply=False)
    assert dry["dry_run"] is True and dry["trashed_found"] == 1 and dry["purged"] == 0
    assert client.get(f"/api/assets/{a['id']}/original").status_code == 200


# ---- re-adopting orphans after restoring an older database (P6-B21) ------------------------------------
def _forget(db, asset_id: str) -> None:
    """What a restore from an older dump looks like: the rows are gone, the objects remain."""
    db.execute(text("DELETE FROM storage_object WHERE asset_id = :a"), {"a": asset_id})
    db.execute(text("DELETE FROM processing_job WHERE asset_id = :a"), {"a": asset_id})
    db.execute(text("DELETE FROM media_asset WHERE id = :a"), {"a": asset_id})
    db.commit()


def test_orphan_originals_are_found_by_a_dry_run_and_come_back_in_the_trash(
    client, ev, process, db, session_factory, registry, s3
):
    keep = upload_single(client, ev["id"], jpeg_bytes(41))["asset"]
    lost_bytes = jpeg_bytes(42)
    lost = upload_single(client, ev["id"], lost_bytes)["asset"]
    process()
    _forget(db, lost["id"])
    assert client.get(f"/api/assets/{lost['id']}").status_code == 404
    now = datetime.now(UTC) + timedelta(seconds=2)

    with session_factory() as s:
        dry = storageops.adopt_orphans(
            s,
            registry,
            provider="local_s3",
            grace=timedelta(0),
            org_id=uuid.UUID(ev["org_id"]),
            now=now,
        )
    assert dry.dry_run and dry.candidates == 1 and dry.adopted == 0
    assert dry.known == 1  # the photo the database still knows is left alone
    assert dry.not_original >= 2  # the lost photo's thumbnail and preview are not adopted
    assert client.get(f"/api/assets/{lost['id']}").status_code == 404  # a dry run changes nothing

    with session_factory() as s:
        done = storageops.adopt_orphans(
            s,
            registry,
            provider="local_s3",
            grace=timedelta(0),
            apply=True,
            org_id=uuid.UUID(ev["org_id"]),
            now=now,
        )
    assert done.adopted == 1 and done.adopted_bytes == len(lost_bytes)

    # it is back, but in the trash and hidden: nobody sees it until the owner restores it
    got = client.get(f"/api/assets/{lost['id']}").json()
    assert got["deleted"] is True and got["hidden"] is True
    assert got["original_filename"].startswith("recovered-")
    trash = client.get(f"/api/events/{ev['id']}/assets", params={"trash": "true"}).json()
    assert [a["id"] for a in trash["items"]] == [lost["id"]]
    assert client.get(f"/api/assets/{lost['id']}/original").content == lost_bytes  # identical bytes
    row = db.execute(
        text("SELECT sha256, byte_size, checksum_source FROM storage_object WHERE asset_id = :a"),
        {"a": lost["id"]},
    ).one()
    assert (
        row[0] == _sha(lost_bytes) and row[1] == len(lost_bytes) and row[2] == "adopt_stream_sha256"
    )

    # restoring makes the worker rebuild its previews; it is then an ordinary photo again
    assert client.post(f"/api/assets/{lost['id']}/restore").status_code == 200
    process()
    back = client.get(f"/api/assets/{lost['id']}").json()
    assert back["status"] == "ready" and back["deleted"] is False
    assert {a["id"] for a in client.get(f"/api/events/{ev['id']}/assets").json()["items"]} == {
        keep["id"],
        lost["id"],
    }
    # running it again adopts nothing more (idempotent)
    with session_factory() as s:
        again = storageops.adopt_orphans(
            s, registry, provider="local_s3", grace=timedelta(0), apply=True, now=now
        )
    assert again.adopted == 0


def test_adoption_skips_what_must_not_come_back(
    client, ev, process, db, session_factory, registry, s3
):
    org, event = uuid.UUID(ev["org_id"]), uuid.UUID(ev["id"])
    now = datetime.now(UTC) + timedelta(seconds=2)

    # 1. a key a pending deletion manifest still lists: the owner deleted it on purpose
    gone = upload_single(client, ev["id"], jpeg_bytes(51))["asset"]
    process()
    gone_key = db.execute(
        text("SELECT key FROM storage_object WHERE asset_id = :a AND kind = 'original'"),
        {"a": gone["id"]},
    ).scalar_one()
    _forget(db, gone["id"])
    db.execute(
        text(
            "INSERT INTO deletion_tombstone (org_id, event_id, kind, subject_id, storage_keys)"
            " VALUES (:o, :e, 'asset', :s, CAST(:k AS jsonb))"
        ),
        {
            "o": str(org),
            "e": str(event),
            "s": gone["id"],
            "k": '["' + tombstones.entry("local_s3", gone_key) + '"]',
        },
    )
    db.commit()

    # 2. an object that is not a photo, 3. a duplicate of an existing photo, 4. an unknown event
    junk_key = canonical_key(org, event, uuid.uuid4(), "original")
    s3.put_bytes(junk_key, b"this is not an image at all" * 5)
    existing_bytes = jpeg_bytes(52)
    existing = upload_single(client, ev["id"], existing_bytes)["asset"]
    dup_key = canonical_key(org, event, uuid.uuid4(), "original")
    s3.put_bytes(dup_key, existing_bytes)
    stray_event_key = canonical_key(org, uuid.uuid4(), uuid.uuid4(), "original")
    s3.put_bytes(stray_event_key, jpeg_bytes(53))

    with session_factory() as s:
        report = storageops.adopt_orphans(
            s, registry, provider="local_s3", grace=timedelta(0), apply=True, org_id=org, now=now
        )
    assert report.pending_deletion == 1
    assert report.unreadable == 1
    assert report.duplicate == 1
    assert report.unknown_event == 1
    assert report.adopted == 0
    assert db.execute(text("SELECT count(*) FROM media_asset")).scalar() == 1  # only `existing`
    assert existing["id"]
    for k in (junk_key, dup_key, stray_event_key):  # nothing was deleted either
        assert s3.exists(k)


def test_adoption_respects_the_grace_period_for_uploads_in_flight(
    client, ev, process, db, session_factory, registry
):
    lost = upload_single(client, ev["id"], jpeg_bytes(61))["asset"]
    process()
    _forget(db, lost["id"])
    with session_factory() as s:  # judged "now" with a one-hour grace: far too young to touch
        report = storageops.adopt_orphans(
            s, registry, provider="local_s3", grace=timedelta(hours=1), apply=True
        )
    assert report.adopted == 0 and report.too_young >= 1
    assert db.execute(text("SELECT count(*) FROM media_asset")).scalar() == 0


def test_the_other_providers_keys_are_never_adopted_into_the_wrong_workspace(
    client, ev, process, db, session_factory, registry, s3
):
    """A key names its workspace; adoption must not attach it to a different organization's event."""
    other = uuid.uuid4()
    foreign = canonical_key(other, uuid.UUID(ev["id"]), uuid.uuid4(), "original")
    s3.put_bytes(foreign, jpeg_bytes(71))
    with session_factory() as s:
        report = storageops.adopt_orphans(
            s,
            registry,
            provider="local_s3",
            grace=timedelta(0),
            apply=True,
            now=datetime.now(UTC) + timedelta(seconds=2),
        )
    assert report.adopted == 0 and report.unknown_event >= 1
    assert db.execute(text("SELECT count(*) FROM media_asset")).scalar() == 0
    s3.delete_all_versions(foreign)
