"""Quota, reservations and the usage ledger (Phase 6.2 / U07). The race tests use real threads and
a real PostgreSQL: the guarantee is "never more bytes in flight or stored than the quota", and a
mocked database could not prove that."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import text

from app import storageops, usage
from app.models import Organization
from app.storage.s3 import S3Storage
from tests.conftest import upload
from tests.uploads.helpers import jpeg_bytes, new_event, new_key, put, start, upload_single


@pytest.fixture
def ev(client, owner):
    return new_event(client)


def _set_quota(db, quota):
    db.execute(text("UPDATE organization SET storage_quota_bytes = :q"), {"q": quota})
    db.commit()


def _summary(db):
    org = db.query(Organization).one()
    return usage.summary(db, org)


def test_u07_simultaneous_uploads_cannot_oversubscribe_the_quota(client, ev, db):
    size = len(jpeg_bytes(100))
    photos = [jpeg_bytes(100 + i) for i in range(8)]  # similar sizes; use the largest as the unit
    unit = max(len(p) for p in photos)
    _set_quota(db, unit * 3 + 50)  # room for three files, not four

    def go(i: int):
        return start(client, ev["id"], photos[i], key=new_key())

    with ThreadPoolExecutor(8) as ex:
        results = list(ex.map(go, range(8)))
    codes = sorted(r.status_code for r in results)
    assert codes.count(201) == 3 and codes.count(413) == 5, codes
    for r in results:
        if r.status_code == 413:
            assert r.json()["detail"]["code"] == "quota_exceeded"
            assert r.json()["detail"]["available_bytes"] >= 0
    reserved = db.execute(
        text("SELECT coalesce(sum(reserved_bytes),0) FROM upload_session")
    ).scalar()
    assert reserved <= unit * 3 + 50
    assert (
        db.execute(text("SELECT count(*) FROM upload_session")).scalar() == 3
    )  # losers left no row
    assert size > 0


def test_u07_the_same_idempotency_key_sent_in_parallel_makes_one_reservation(client, ev, db):
    data = jpeg_bytes(110)
    key = new_key()
    with ThreadPoolExecutor(6) as ex:
        results = list(ex.map(lambda _: start(client, ev["id"], data, key=key), range(6)))
    assert {r.status_code for r in results} <= {200, 201}
    assert len({r.json()["id"] for r in results}) == 1
    assert db.execute(text("SELECT count(*) FROM upload_session")).scalar() == 1
    assert db.execute(text("SELECT count(*) FROM usage_ledger WHERE entry='reserve'")).scalar() == 1


def test_u07_two_uploads_of_the_same_bytes_finalized_at_once_make_one_photo(client, ev, db):
    data = jpeg_bytes(111)
    sessions = [start(client, ev["id"], data, key=new_key()).json() for _ in range(2)]
    for s in sessions:
        assert put(s["uploads"][0], data).status_code == 200
    with ThreadPoolExecutor(2) as ex:
        done = list(ex.map(lambda s: client.post(f"/api/uploads/{s['id']}/complete"), sessions))
    assert [d.status_code for d in done] == [200, 200]
    assert db.execute(text("SELECT count(*) FROM media_asset")).scalar() == 1
    assert (
        db.execute(text("SELECT count(*) FROM storage_object WHERE kind='original'")).scalar() == 1
    )
    assert sorted(d.json()["duplicate"] for d in done) == [False, True]
    assert (
        db.execute(text("SELECT coalesce(sum(reserved_bytes),0) FROM upload_session")).scalar() == 0
    )
    assert usage.reconcile(db) == []


def test_u07_finalizing_the_same_session_from_two_places_commits_it_once(client, ev, db):
    data = jpeg_bytes(112)
    s = start(client, ev["id"], data).json()
    assert put(s["uploads"][0], data).status_code == 200
    with ThreadPoolExecutor(4) as ex:
        done = list(ex.map(lambda _: client.post(f"/api/uploads/{s['id']}/complete"), range(4)))
    assert {d.status_code for d in done} <= {200, 409}
    assert any(d.status_code == 200 for d in done)
    assert db.execute(text("SELECT count(*) FROM media_asset")).scalar() == 1
    assert db.execute(text("SELECT count(*) FROM usage_ledger WHERE entry='commit'")).scalar() == 1
    final = client.post(f"/api/uploads/{s['id']}/complete")
    assert final.status_code == 200 and final.json()["state"] == "verified"


def test_a_canceled_upload_gives_its_space_back_at_once(client, ev, db):
    data = jpeg_bytes(113)
    _set_quota(db, len(data) + 10)
    first = start(client, ev["id"], data, key=new_key())
    assert first.status_code == 201
    blocked = start(client, ev["id"], jpeg_bytes(114), key=new_key())
    assert blocked.status_code == 413
    client.post(f"/api/uploads/{first.json()['id']}/cancel")
    assert start(client, ev["id"], jpeg_bytes(114), key=new_key()).status_code == 201


def test_the_quota_counts_originals_and_reservations_but_not_derivatives(client, ev, db, process):
    done = upload_single(client, ev["id"], jpeg_bytes(115))
    reserved = start(client, ev["id"], jpeg_bytes(116)).json()
    process()
    s = _summary(db)
    original = done["asset"]["byte_size"]
    assert s.original_bytes == original
    assert s.reserved_bytes == reserved["size"]
    assert s.thumbnail_bytes > 0 and s.preview_bytes > 0  # measured and shown, but not charged
    assert s.charged_bytes == original + reserved["size"]


def test_a_workspace_without_a_quota_is_unlimited(client, ev):
    assert start(client, ev["id"], jpeg_bytes(117)).status_code == 201


def test_the_quota_is_per_workspace(client, make_client, ev, db):
    data = jpeg_bytes(118)
    _set_quota(db, 1)  # the first workspace is full
    assert start(client, ev["id"], data).status_code == 413
    other = make_client()
    from tests.conftest import register

    register(other)
    other_event = new_event(other)
    db.execute(
        text(
            "UPDATE organization SET storage_quota_bytes = NULL WHERE id <> (SELECT org_id FROM event WHERE id = :e)"
        ),
        {"e": ev["id"]},
    )
    db.commit()
    assert start(other, other_event["id"], data).status_code == 201


def test_the_standard_upload_obeys_the_same_quota_and_still_dedupes_for_free(client, ev, db):
    first = jpeg_bytes(119)
    _set_quota(db, len(first) + 10)
    assert upload(client, ev["id"], first).status_code == 201
    over = upload(client, ev["id"], jpeg_bytes(120))
    assert over.status_code == 413 and over.json()["detail"]["code"] == "quota_exceeded"
    again = upload(client, ev["id"], first, "copy.jpg")  # an exact duplicate costs nothing
    assert again.status_code == 200 and again.json()["duplicate"] is True


def test_the_standard_upload_respects_space_reserved_by_direct_uploads(client, ev, db):
    data = jpeg_bytes(121)
    _set_quota(db, len(data) + 10)
    assert start(client, ev["id"], data).status_code == 201  # reserves the space
    r = upload(client, ev["id"], jpeg_bytes(122))
    assert r.status_code == 413


def test_the_ledger_and_the_live_numbers_agree_after_a_mixed_workload(client, ev, db):
    done = upload_single(client, ev["id"], jpeg_bytes(123))
    canceled = start(client, ev["id"], jpeg_bytes(124)).json()
    client.post(f"/api/uploads/{canceled['id']}/cancel")
    upload_single(client, ev["id"], jpeg_bytes(123), name="dup.jpg")
    pending = start(client, ev["id"], jpeg_bytes(125)).json()
    assert usage.reconcile(db) == []
    ledger = dict(
        db.execute(text("SELECT entry, sum(bytes) FROM usage_ledger GROUP BY entry")).all()
    )
    assert ledger["commit"] == done["asset"]["byte_size"]
    assert ledger["reserve"] - ledger["commit"] - ledger["release"] == pending["size"]


def test_reconcile_finds_a_reservation_that_drifted(client, ev, db):
    s = start(client, ev["id"], jpeg_bytes(126)).json()
    db.execute(
        text("UPDATE upload_session SET reserved_bytes = reserved_bytes + 5 WHERE id = :i"),
        {"i": s["id"]},
    )
    db.commit()
    findings = usage.reconcile(db)
    assert [f["issue"] for f in findings] == ["reserved bytes differ from the ledger"]


# ---- the standard upload no longer holds the workspace lock while it writes the object (Phase 6.5) ------
def _orphans(session_factory, registry) -> int:
    far = datetime.now(UTC) + timedelta(days=400)
    with session_factory() as s:
        report = storageops.cleanup(
            s, registry, provider="local_s3", grace=timedelta(seconds=0), apply=False, now=far
        )
    return report.orphan_objects + report.orphan_staging


def test_standard_uploads_racing_for_the_last_bytes_still_never_oversubscribe(
    client, ev, db, session_factory, registry
):
    photos = [jpeg_bytes(300 + i) for i in range(8)]
    unit = max(len(p) for p in photos)
    _set_quota(db, unit * 3 + 50)
    before = _orphans(
        session_factory, registry
    )  # the shared test bucket may hold leftovers of other tests
    with ThreadPoolExecutor(8) as ex:
        results = list(ex.map(lambda p: upload(client, ev["id"], p), photos))
    codes = sorted(r.status_code for r in results)
    assert codes.count(201) == 3 and codes.count(413) == 5, codes
    summary = _summary(db)
    assert summary.charged_bytes <= unit * 3 + 50
    assert db.execute(text("SELECT count(*) FROM media_asset")).scalar() == 3
    # every loser removed what it had already written: no stray object is left in the store
    assert _orphans(session_factory, registry) == before


def test_the_workspace_lock_is_free_while_a_standard_upload_writes_its_object(
    client, ev, db, session_factory, registry, monkeypatch
):
    """Measured in Phase 6.5: holding the lock across the storage write made every upload of a workspace wait
    for the slowest write. While the object is being written another transaction must be able to take it."""
    seen: list[bool] = []

    def probe(org_id):
        with session_factory() as other:
            other.execute(text("SET LOCAL lock_timeout = '300ms'"))
            try:
                other.execute(
                    text("SELECT id FROM organization WHERE id = :o FOR UPDATE NOWAIT"),
                    {"o": org_id},
                )
                seen.append(True)
            except Exception:
                seen.append(False)
            finally:
                other.rollback()

    org_id = db.execute(text("SELECT id FROM organization")).scalar()
    original = S3Storage.put_file

    def spy(self, key, path, *a, **kw):
        probe(org_id)
        return original(self, key, path, *a, **kw)

    monkeypatch.setattr(S3Storage, "put_file", spy)
    assert upload(client, ev["id"], jpeg_bytes(310)).status_code == 201
    assert seen == [True]


def test_a_standard_upload_that_lost_the_race_for_space_leaves_nothing_behind(
    client, ev, db, session_factory, registry, monkeypatch
):
    """The early check passes, then another workspace member fills the quota while the object is being
    written: the authoritative check under the lock must refuse and the object must be removed again."""
    first, second = jpeg_bytes(311), jpeg_bytes(312)
    _set_quota(db, max(len(first), len(second)) + 10)
    before = _orphans(session_factory, registry)
    original = S3Storage.put_file
    state = {"done": False}

    def spy(self, key, path, *a, **kw):
        result = original(self, key, path, *a, **kw)
        if not state["done"]:
            state["done"] = True
            # a competitor takes the room (a direct upload reserving it) between our check and our commit
            assert start(client, ev["id"], first, key=new_key()).status_code == 201
        return result

    monkeypatch.setattr(S3Storage, "put_file", spy)
    r = upload(client, ev["id"], second)
    assert r.status_code == 413 and r.json()["detail"]["code"] == "quota_exceeded"
    assert db.execute(text("SELECT count(*) FROM media_asset")).scalar() == 0
    assert _orphans(session_factory, registry) == before


# ---- physical usage is reported separately from the quota (Phase 6.5) ------------------------------------
def test_the_physical_usage_report_separates_live_trashed_and_unfinished_bytes_from_the_quota(
    client, ev, db, process
):
    live = upload_single(client, ev["id"], jpeg_bytes(401))["asset"]
    gone = upload_single(client, ev["id"], jpeg_bytes(402))["asset"]
    process()
    assert client.post(f"/api/assets/{gone['id']}/trash").status_code == 200
    pending = jpeg_bytes(403)
    assert start(client, ev["id"], pending, key=new_key()).status_code == 201  # unfinished upload

    org = db.query(Organization).one()
    report = usage.physical(db, org.id)
    kinds = next(iter(report["by_provider"].values()))
    assert kinds["original"]["live"] > 0 and kinds["original"]["trashed"] > 0
    assert kinds["preview"]["live_objects"] == 1 and kinds["preview"]["trashed_objects"] == 1
    assert kinds["thumb"]["live_objects"] == 1 and kinds["thumb"]["trashed_objects"] == 1
    assert report["staging_declared"] == {"unfinished_uploads": 1, "bytes": len(pending)}
    assert report["temporary_exports"]["objects"] == 0
    # the quota charges originals (a trashed photo included until purged) + the reservation, nothing else
    summary = usage.summary(db, org)
    assert summary.charged_bytes == (
        kinds["original"]["live"] + kinds["original"]["trashed"] + len(pending)
    )
    assert report["photo_files_live_bytes"] > 0 and report["photo_files_trashed_bytes"] > 0
    assert live["id"] != gone["id"]


def test_u07_the_reservation_really_takes_the_workspace_row_lock(client, ev, db, session_factory):
    """Deterministic version of the race test (the threaded test could not tell if the lock was
    removed: the window is tiny). While another transaction holds the workspace row lock, a new
    upload reservation must WAIT; it proceeds only after the lock is released."""
    import threading
    import time

    from app import usage as usage_mod

    holder = session_factory()
    try:
        org_id = holder.query(Organization.id).scalar()
        usage_mod.lock_org(holder, org_id)  # simulates a concurrent quota decision in flight
        done = threading.Event()
        box: dict = {}

        def attempt():
            box["r"] = start(client, ev["id"], jpeg_bytes(140), key=new_key())
            done.set()

        t = threading.Thread(target=attempt)
        t.start()
        assert not done.wait(1.0), "the reservation did not wait for the workspace lock"
        holder.commit()  # releases the row lock
        assert done.wait(10), "the reservation never resumed"
        t.join()
        assert box["r"].status_code == 201
    finally:
        holder.close()
        time.sleep(0)
