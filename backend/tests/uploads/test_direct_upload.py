"""Direct-to-storage uploads, end to end against a real S3-compatible store (Phase 6.2).

The u01..u14 labels in test names are this suite's OWN numbering and do NOT equal the official
U01..U22 scenario ids of the Phase 06 prompt; `docs/phases/PHASE_06_TEST_REPORT.md` has the mapping.
Nothing here mocks storage: bytes really travel by signed URL to the local S3-compatible server.
"""

from __future__ import annotations

import dataclasses
import hashlib
import json
from datetime import timedelta

import httpx
import pytest
from sqlalchemy import text

from app import storageops
from app.main import app
from app.storage import get_storage
from app.storage.base import ObjectNotFound
from tests.conftest import register, upload
from tests.uploads.helpers import (
    MIB,
    big_jpeg,
    jpeg_bytes,
    new_event,
    new_key,
    open_multiparts,
    png_bytes,
    put,
    random_bytes,
    start,
    stored_keys,
    upload_parts,
    upload_single,
)


def _session_row(db, sid):
    return db.execute(
        text(
            "SELECT state, staging_key, reserved_bytes, failure_code, provider, bucket, asset_id, upload_id "
            "FROM upload_session WHERE id = :id"
        ),
        {"id": sid},
    ).one()


def _gone(store, key) -> bool:
    try:
        store.stat(key)
    except ObjectNotFound:
        return True
    return False


@pytest.fixture
def ev(client, owner):
    return new_event(client)


@pytest.fixture
def s3(registry):
    return registry.for_backend("local_s3")


# ---- U01: single upload, retrieval, processing ------------------------------------------------------
def test_u01_small_file_goes_to_private_storage_then_is_committed(client, ev, db, s3, process):
    data = jpeg_bytes(1)
    r = start(client, ev["id"], data, name="Cake cutting.jpg")
    assert r.status_code == 201, r.text
    sess = r.json()
    assert sess["mode"] == "single" and sess["state"] in ("created", "uploading")
    assert not {"bucket", "provider", "staging_key", "upload_id", "key"} & set(sess)
    assert len(sess["uploads"]) == 1 and sess["uploads"][0]["method"] == "PUT"
    assert "no-store" in r.headers["cache-control"]  # a signed URL must never be cached

    assert put(sess["uploads"][0], data).status_code == 200
    done = client.post(f"/api/uploads/{sess['id']}/complete")
    assert done.status_code == 200, done.text
    body = done.json()
    assert body["state"] == "verified" and body["duplicate"] is False
    asset = body["asset"]
    assert asset["status"] == "uploaded" and asset["byte_size"] == len(data)

    row = db.execute(
        text("SELECT backend, bucket, key, sha256 FROM storage_object WHERE kind='original'")
    ).one()
    assert row.backend == "local_s3" and row.bucket == s3.bucket
    assert row.key.startswith("v1/") and "/staging/" not in row.key
    assert "Cake" not in row.key  # the name is display data, never part of a storage key
    assert row.sha256 == hashlib.sha256(data).hexdigest()
    assert s3.read_bytes(row.key) == data  # byte for byte
    st = _session_row(db, sess["id"])
    assert st.state == "verified" and st.reserved_bytes == 0 and _gone(s3, st.staging_key)

    assert process() >= 1
    ready = client.get(f"/api/assets/{asset['id']}").json()
    assert ready["status"] == "ready" and ready["width"] and ready["thumb_url"]
    for kind in ("thumb", "preview"):
        got = client.get(f"/api/assets/{asset['id']}/{kind}")
        assert got.status_code == 200 and got.headers["content-type"] == "image/jpeg"
        assert got.content[:2] == b"\xff\xd8"
    derivs = db.execute(
        text("SELECT backend, key, recipe FROM storage_object WHERE kind IN ('thumb','preview')")
    ).all()
    assert len(derivs) == 2 and all(
        d.backend == "local_s3" and d.key.startswith("v1/") for d in derivs
    )
    assert all(d.recipe for d in derivs)


def test_u01_original_is_served_back_unchanged(client, ev, db):
    data = jpeg_bytes(2)
    asset = upload_single(client, ev["id"], data)["asset"]
    got = client.get(f"/api/assets/{asset['id']}/original")
    assert got.status_code == 200 and got.content == data


# ---- U02: exact duplicates ----------------------------------------------------------------------------
def test_u02_exact_duplicate_is_reused_charges_nothing_and_keeps_no_second_copy(client, ev, db, s3):
    data = jpeg_bytes(3)
    first = upload_single(client, ev["id"], data)
    again = upload_single(client, ev["id"], data, name="renamed.jpg")
    assert again["duplicate"] is True and again["asset_id"] == first["asset_id"]
    assert db.execute(text("SELECT count(*) FROM media_asset")).scalar() == 1
    assert (
        db.execute(text("SELECT count(*) FROM storage_object WHERE kind='original'")).scalar() == 1
    )
    assert db.execute(text("SELECT count(*) FROM processing_job")).scalar() == 1
    assert _session_row(db, again["id"]).reserved_bytes == 0
    assert [
        k for k in stored_keys(s3, ev) if "/staging/" in k
    ] == []  # the duplicate's staging bytes are gone


def test_u02_same_bytes_in_another_event_is_a_separate_asset(client, ev, db):
    other = new_event(client, "Reception")
    data = jpeg_bytes(4)
    a = upload_single(client, ev["id"], data)
    b = upload_single(client, other["id"], data)
    assert a["asset_id"] != b["asset_id"] and b["duplicate"] is False


# ---- U03/U04: multipart, resume, pause (= stop sending), cancel ----------------------------------------
@pytest.fixture
def multipart_small(monkeypatch):
    """Make a ~6 MiB photo a multipart upload (production default threshold is 16 MiB)."""
    from app.config import get_settings

    monkeypatch.setattr(get_settings(), "upload_multipart_threshold_bytes", 2 * MIB)
    monkeypatch.setattr(get_settings(), "upload_part_bytes", 5 * MIB)


def test_u03_multipart_upload_completes_and_matches_the_original(
    client, ev, db, s3, multipart_small
):
    data = big_jpeg()
    r = start(client, ev["id"], data)
    assert r.status_code == 201, r.text
    sess = r.json()
    assert sess["mode"] == "multipart" and sess["part_count"] == 2 and sess["part_size"] == 5 * MIB
    assert sess["uploaded_parts"] is None or sess["uploaded_parts"] == []
    upload_parts(client, sess, data)
    done = client.post(f"/api/uploads/{sess['id']}/complete")
    assert done.status_code == 200, done.text
    key = db.execute(text("SELECT key FROM storage_object WHERE kind='original'")).scalar()
    assert hashlib.sha256(s3.read_bytes(key)).hexdigest() == hashlib.sha256(data).hexdigest()
    assert open_multiparts(s3, ev) == []  # nothing half-finished left


def test_u03_resume_after_reload_sends_only_the_missing_parts(client, ev, s3, multipart_small):
    data = big_jpeg(seed=11)
    key = new_key()
    first = start(client, ev["id"], data, key=key).json()
    upload_parts(client, first, data, [1])  # the browser dies after part 1

    again = start(client, ev["id"], data, key=key)  # same Idempotency-Key after the reload
    assert again.status_code == 200
    resumed = again.json()
    assert resumed["id"] == first["id"]
    # the provider (not the browser) says what it holds
    assert [(p["number"], p["size"]) for p in resumed["uploaded_parts"]] == [(1, 5 * MIB)]
    upload_parts(client, resumed, data, [2])
    done = client.post(f"/api/uploads/{first['id']}/complete")
    assert done.status_code == 200 and done.json()["state"] == "verified"


def test_u03_complete_with_a_missing_part_is_refused_and_can_be_retried(
    client, ev, multipart_small
):
    data = big_jpeg(seed=12)
    sess = start(client, ev["id"], data).json()
    upload_parts(client, sess, data, [1])
    r = client.post(f"/api/uploads/{sess['id']}/complete")
    assert r.status_code == 409 and r.json()["detail"]["code"] == "parts_missing"
    assert r.json()["detail"]["missing"] == [2]
    upload_parts(client, sess, data, [2])
    assert client.post(f"/api/uploads/{sess['id']}/complete").status_code == 200


def test_u03_part_urls_are_bounded_and_validated(client, ev, multipart_small):
    sess = start(client, ev["id"], big_jpeg(seed=13)).json()
    sid = sess["id"]
    assert client.post(f"/api/uploads/{sid}/urls", json={"parts": []}).status_code == 422
    assert (
        client.post(f"/api/uploads/{sid}/urls", json={"parts": [3]}).status_code == 422
    )  # only 2 parts
    assert client.post(f"/api/uploads/{sid}/urls", json={"parts": [0]}).status_code == 422
    too_many = list(range(1, sess["max_part_urls"] + 2))
    assert client.post(f"/api/uploads/{sid}/urls", json={"parts": too_many}).status_code in (422,)


def test_u04_cancel_frees_the_space_and_aborts_the_provider_upload(
    client, ev, db, s3, multipart_small
):
    data = big_jpeg(seed=14)
    sess = start(client, ev["id"], data).json()
    upload_parts(client, sess, data, [1])
    assert len(open_multiparts(s3, ev)) == 1

    r = client.post(f"/api/uploads/{sess['id']}/cancel")
    assert r.status_code == 200 and r.json()["state"] == "canceled"
    assert open_multiparts(s3, ev) == []
    assert _session_row(db, sess["id"]).reserved_bytes == 0
    assert client.post(f"/api/uploads/{sess['id']}/cancel").status_code == 200  # idempotent
    after = client.post(f"/api/uploads/{sess['id']}/complete")
    assert after.status_code == 409 and after.json()["detail"]["code"] == "upload_canceled"
    assert db.execute(text("SELECT count(*) FROM media_asset")).scalar() == 0


def test_u04_a_verified_upload_cannot_be_canceled(client, ev):
    done = upload_single(client, ev["id"], jpeg_bytes(5))
    r = client.post(f"/api/uploads/{done['id']}/cancel")
    assert r.status_code == 409


# ---- U05: expiry and renewal ---------------------------------------------------------------------------
def test_u05_expired_session_is_closed_refunded_and_cleaned_up(client, ev, db, s3, session_factory):
    data = jpeg_bytes(6)
    sess = start(client, ev["id"], data).json()
    assert put(sess["uploads"][0], data).status_code == 200
    st = _session_row(db, sess["id"])
    assert not _gone(s3, st.staging_key)

    db.execute(
        text("UPDATE upload_session SET expires_at = now() - interval '1 minute' WHERE id = :i"),
        {"i": sess["id"]},
    )
    db.commit()
    r = client.post(f"/api/uploads/{sess['id']}/urls", json={"parts": []})
    assert r.status_code == 409 and r.json()["detail"]["code"] == "upload_expired"
    db.expire_all()
    st = _session_row(db, sess["id"])
    assert st.state == "expired" and st.reserved_bytes == 0 and _gone(s3, st.staging_key)
    done = client.post(f"/api/uploads/{sess['id']}/complete")
    assert done.status_code == 409 and done.json()["detail"]["code"] == "upload_expired"


def test_u05_housekeeping_expires_forgotten_sessions(client, ev, db, registry, session_factory):
    from app import uploads

    sess = start(client, ev["id"], jpeg_bytes(7)).json()
    db.execute(
        text("UPDATE upload_session SET expires_at = now() - interval '1 minute' WHERE id = :i"),
        {"i": sess["id"]},
    )
    db.commit()
    with session_factory() as s:
        assert uploads.expire_stale(s, registry) == 1
        assert uploads.expire_stale(s, registry) == 0  # safe to rerun
    assert _session_row(db, sess["id"]).state == "expired"


def test_u05_an_expired_signature_is_renewed_without_a_new_session(client, ev, db):
    data = jpeg_bytes(8)
    sess = start(client, ev["id"], data).json()
    renewed = client.post(f"/api/uploads/{sess['id']}/urls", json={"parts": [1]})
    assert renewed.status_code == 200
    assert put(renewed.json()["uploads"][0], data).status_code == 200
    assert client.post(f"/api/uploads/{sess['id']}/complete").status_code == 200


# ---- U06: idempotency ----------------------------------------------------------------------------------
def test_u06_same_key_same_request_returns_the_same_session_and_reserves_once(client, ev, db):
    data = jpeg_bytes(9)
    key = new_key()
    a = start(client, ev["id"], data, key=key)
    b = start(client, ev["id"], data, key=key)
    assert (a.status_code, b.status_code) == (201, 200)
    assert a.json()["id"] == b.json()["id"]
    assert db.execute(text("SELECT count(*) FROM upload_session")).scalar() == 1
    assert db.execute(
        text("SELECT sum(bytes) FROM usage_ledger WHERE entry='reserve'")
    ).scalar() == len(data)


def test_u06_same_key_different_request_is_a_conflict(client, ev):
    key = new_key()
    assert start(client, ev["id"], jpeg_bytes(10), key=key).status_code == 201
    r = start(client, ev["id"], jpeg_bytes(11), key=key)
    assert r.status_code == 409 and r.json()["detail"]["code"] == "idempotency_conflict"


def test_u06_the_key_is_required_and_validated(client, ev):
    data = jpeg_bytes(12)
    body = {"filename": "a.jpg", "size": len(data), "content_type": "image/jpeg"}
    assert client.post(f"/api/events/{ev['id']}/uploads", json=body).status_code == 422
    r = client.post(f"/api/events/{ev['id']}/uploads", json=body, headers={"Idempotency-Key": "x"})
    assert r.status_code == 422 and r.json()["detail"]["code"] == "invalid_idempotency_key"


def test_u06_complete_is_idempotent_and_never_creates_a_second_asset(client, ev, db):
    done = upload_single(client, ev["id"], jpeg_bytes(13))
    again = client.post(f"/api/uploads/{done['id']}/complete")
    assert again.status_code == 200 and again.json()["asset_id"] == done["asset_id"]
    assert db.execute(text("SELECT count(*) FROM media_asset")).scalar() == 1
    assert db.execute(text("SELECT count(*) FROM usage_ledger WHERE entry='commit'")).scalar() == 1


# ---- U08: replay of a signed URL after the upload is over ----------------------------------------------
def test_u08_replaying_a_signed_put_after_finalize_cannot_change_the_committed_photo(
    client, ev, db, s3, registry, session_factory
):
    data = jpeg_bytes(14)
    sess = start(client, ev["id"], data).json()
    assert put(sess["uploads"][0], data).status_code == 200
    done = client.post(f"/api/uploads/{sess['id']}/complete").json()
    committed_key = db.execute(
        text("SELECT key FROM storage_object WHERE kind='original'")
    ).scalar()

    evil = random_bytes(len(data), seed=99)  # same length: the signature allows exactly that
    replay = put(sess["uploads"][0], evil)
    # The signature is still valid until it expires, so storage accepts the bytes - into STAGING only
    assert replay.status_code == 200
    assert s3.read_bytes(committed_key) == data  # the canonical original is untouched
    again = client.post(f"/api/uploads/{sess['id']}/complete").json()
    assert again["asset_id"] == done["asset_id"]
    assert db.execute(text("SELECT count(*) FROM media_asset")).scalar() == 1

    # ... and the stray staging object is an orphan that the cleanup tool finds and removes
    st = _session_row(db, sess["id"])
    assert not _gone(s3, st.staging_key)
    with session_factory() as s:
        report = storageops.cleanup(
            s, registry, provider="local_s3", grace=timedelta(seconds=0), apply=True
        )
    assert report.orphan_staging >= 1 and report.deleted >= 1
    assert _gone(s3, st.staging_key)
    assert s3.read_bytes(committed_key) == data


def test_u08_replay_after_cancel_cannot_become_a_photo(client, ev, db, s3):
    data = jpeg_bytes(15)
    sess = start(client, ev["id"], data).json()
    client.post(f"/api/uploads/{sess['id']}/cancel")
    put(sess["uploads"][0], data)  # signature still valid: bytes land in staging
    r = client.post(f"/api/uploads/{sess['id']}/complete")
    assert r.status_code == 409 and r.json()["detail"]["code"] == "upload_canceled"
    assert db.execute(text("SELECT count(*) FROM media_asset")).scalar() == 0


# ---- U09/U10: authorization, forged completion, IDOR --------------------------------------------------
def test_u09_nobody_outside_the_workspace_can_see_or_drive_a_session(client, make_client, ev):
    data = jpeg_bytes(16)
    sess = start(client, ev["id"], data).json()
    sid = sess["id"]
    intruder = make_client()
    register(intruder)
    assert intruder.get(f"/api/uploads/{sid}").status_code == 404
    assert intruder.post(f"/api/uploads/{sid}/urls", json={"parts": [1]}).status_code == 404
    assert intruder.post(f"/api/uploads/{sid}/complete").status_code == 404
    assert intruder.post(f"/api/uploads/{sid}/cancel").status_code == 404
    assert intruder.get(f"/api/events/{ev['id']}/uploads").status_code == 404
    other = start(intruder, ev["id"], data)
    assert other.status_code == 404  # not even a hint that the event exists
    anon = make_client()
    assert anon.post(f"/api/uploads/{sid}/complete").status_code == 401
    assert anon.get(f"/api/events/{ev['id']}/uploads").status_code == 401
    # and the owner's session is untouched by all of that
    assert put(sess["uploads"][0], data).status_code == 200
    assert client.post(f"/api/uploads/{sid}/complete").status_code == 200


def test_u09_the_client_cannot_choose_a_bucket_key_or_provider(client, ev, db, s3):
    data = jpeg_bytes(17)
    r = client.post(
        f"/api/events/{ev['id']}/uploads",
        json={
            "filename": "a.jpg",
            "size": len(data),
            "content_type": "image/jpeg",
            "bucket": "someone-elses-bucket",
            "key": "v1/original/../../etc",
            "provider": "local",
            "staging_key": "x",
            "upload_id": "forged",
        },
        headers={"Idempotency-Key": new_key()},
    )
    assert r.status_code == 201
    st = _session_row(db, r.json()["id"])
    assert (st.provider, st.bucket) == ("local_s3", s3.bucket)
    assert st.staging_key.startswith(f"v1/staging/{ev['org_id']}/") and ".." not in st.staging_key


def test_u09_completing_without_sending_anything_is_refused_and_recoverable(client, ev):
    data = jpeg_bytes(18)
    sess = start(client, ev["id"], data).json()
    r = client.post(f"/api/uploads/{sess['id']}/complete")
    assert r.status_code == 409 and r.json()["detail"]["code"] == "upload_missing"
    assert put(sess["uploads"][0], data).status_code == 200
    assert client.post(f"/api/uploads/{sess['id']}/complete").status_code == 200


def test_u09_storage_itself_refuses_bytes_of_the_wrong_size_or_type(client, ev, db, s3):
    data = jpeg_bytes(19)
    sess = start(client, ev["id"], data).json()
    info = sess["uploads"][0]
    assert put(info, data + b"x").status_code == 403  # the URL is bound to the declared length
    assert put(info, data[:-1]).status_code == 403
    wrong_type = httpx.put(
        info["url"], content=data, headers={"Content-Type": "text/html"}, timeout=30
    )
    assert wrong_type.status_code == 403
    assert _gone(s3, _session_row(db, sess["id"]).staging_key)


def test_u09_bytes_that_do_not_match_the_announced_size_are_rejected(client, ev, db, s3):
    """Even if something other than the signed URL wrote to staging, finalize re-checks everything."""
    data = jpeg_bytes(20)
    sess = start(client, ev["id"], data).json()
    st = _session_row(db, sess["id"])
    s3.put_bytes(st.staging_key, data + b"\x00" * 10, overwrite=True)
    r = client.post(f"/api/uploads/{sess['id']}/complete")
    assert r.status_code == 422 and r.json()["detail"]["code"] == "size_mismatch"
    assert _session_row(db, sess["id"]).state == "rejected"
    assert db.execute(text("SELECT count(*) FROM media_asset")).scalar() == 0


@pytest.mark.parametrize(
    "delta", [+10, -10], ids=["longer_than_announced", "shorter_than_announced"]
)
def test_u09_the_bytes_actually_read_are_checked_not_just_the_size_the_store_reports(
    client, ev, db, s3, monkeypatch, delta
):
    """Defence in depth: if the store's metadata says the announced size but the bytes read back differ
    (an inconsistent or tampered store, a race after the first check), finalize still refuses."""
    data = jpeg_bytes(21)
    sess = start(client, ev["id"], data).json()
    st = _session_row(db, sess["id"])
    s3.put_bytes(
        st.staging_key, data + b"\x00" * delta if delta > 0 else data[:delta], overwrite=True
    )
    real_stat, declared = s3.stat, len(data)
    monkeypatch.setattr(s3, "stat", lambda key: dataclasses.replace(real_stat(key), size=declared))
    r = client.post(f"/api/uploads/{sess['id']}/complete")
    assert r.status_code == 422 and r.json()["detail"]["code"] == "size_mismatch", r.text
    assert _session_row(db, sess["id"]).state == "rejected"
    assert db.execute(text("SELECT count(*) FROM media_asset")).scalar() == 0


def test_u09_a_wrong_digest_hint_means_the_upload_was_corrupted(client, ev, db):
    data = jpeg_bytes(21)
    sess = start(client, ev["id"], data, sha256="0" * 64).json()
    assert put(sess["uploads"][0], data).status_code == 200
    r = client.post(f"/api/uploads/{sess['id']}/complete")
    assert r.status_code == 422 and r.json()["detail"]["code"] == "digest_mismatch"


def test_u09_a_correct_digest_hint_is_accepted(client, ev):
    data = jpeg_bytes(22)
    done = upload_single(client, ev["id"], data, sha256=hashlib.sha256(data).hexdigest().upper())
    assert done["state"] == "verified"


def test_u10_signed_links_are_issued_only_to_members(client, make_client, ev):
    asset = upload_single(client, ev["id"], jpeg_bytes(23))["asset"]
    intruder = make_client()
    register(intruder)
    for kind in ("thumb", "preview", "original"):
        assert intruder.get(f"/api/assets/{asset['id']}/{kind}/link").status_code == 404
        assert intruder.get(f"/api/assets/{asset['id']}/{kind}").status_code == 404
    anon = make_client()
    assert anon.get(f"/api/assets/{asset['id']}/original/link").status_code == 401


# ---- U11: anonymous access to the bucket ---------------------------------------------------------------
def test_u11_the_bucket_is_private_and_signed_links_are_scoped(client, ev, db, s3, process):
    data = jpeg_bytes(24)
    asset = upload_single(client, ev["id"], data)["asset"]
    process()
    key = db.execute(text("SELECT key FROM storage_object WHERE kind='original'")).scalar()
    base = s3.cfg.endpoint.rstrip("/")
    assert httpx.get(f"{base}/{s3.bucket}/{key}", timeout=10).status_code == 403  # no signature
    assert httpx.get(f"{base}/{s3.bucket}", timeout=10).status_code == 403  # no anonymous listing
    assert httpx.get(f"{base}/{s3.bucket}/?list-type=2&prefix=v1/", timeout=10).status_code == 403

    link = client.get(f"/api/assets/{asset['id']}/original/link")
    assert link.status_code == 200 and "no-store" in link.headers["cache-control"]
    body = link.json()
    assert 10 <= body["expires_in"] <= 3600
    got = httpx.get(body["url"], timeout=10)
    assert got.status_code == 200 and got.content == data
    base_url, _, query = body["url"].partition("?")
    assert httpx.get(base_url, timeout=10).status_code == 403  # signature stripped
    other_key = db.execute(text("SELECT key FROM storage_object WHERE kind='thumb'")).scalar()
    swapped = f"{base}/{s3.bucket}/{other_key}?{query}"
    assert httpx.get(swapped, timeout=10).status_code == 403  # signature is bound to its own object


def test_u11_signed_link_is_unavailable_for_the_legacy_disk_provider(client, ev, db):
    # a legacy-provider asset: make the default provider "local" for this upload only
    legacy_registry = app.dependency_overrides[get_storage]()
    legacy_registry.default = "local"
    try:
        a = upload(client, ev["id"], jpeg_bytes(25)).json()
    finally:
        legacy_registry.default = "local_s3"
    assert (
        db.execute(
            text("SELECT backend FROM storage_object WHERE asset_id = :a"), {"a": a["id"]}
        ).scalar()
        == "local"
    )
    r = client.get(f"/api/assets/{a['id']}/original/link")
    assert r.status_code == 409 and r.json()["detail"]["code"] == "signed_links_unavailable"
    assert (
        client.get(f"/api/assets/{a['id']}/original").status_code == 200
    )  # normal path still works


# ---- U12/U13/U14: hostile or unsupported files --------------------------------------------------------
def _rejected(client, ev, db, s3, data, name="photo.jpg", ctype="image/jpeg"):
    sess = start(client, ev["id"], data, name=name, ctype=ctype)
    assert sess.status_code == 201, sess.text
    sess = sess.json()
    assert put(sess["uploads"][0], data).status_code == 200
    r = client.post(f"/api/uploads/{sess['id']}/complete")
    st = _session_row(db, sess["id"])
    assert st.state == "rejected" and st.reserved_bytes == 0
    assert _gone(s3, st.staging_key)  # the refused bytes are not kept
    assert db.execute(text("SELECT count(*) FROM media_asset")).scalar() == 0
    assert db.execute(text("SELECT count(*) FROM storage_object")).scalar() == 0
    return r


def test_u12_text_renamed_to_jpg_is_refused(client, ev, db, s3):
    r = _rejected(client, ev, db, s3, b"<html><script>alert(1)</script></html>" * 20)
    assert r.status_code == 415 and r.json()["detail"]["code"] == "unsupported_format"
    assert "JPEG, PNG and WebP" in r.json()["detail"]["message"]


def test_u12_random_bytes_with_a_jpeg_name_are_refused(client, ev, db, s3):
    r = _rejected(client, ev, db, s3, random_bytes(2048, seed=5))
    assert r.status_code == 415


def test_u12_a_truncated_jpeg_is_refused_as_damaged(client, ev, db, s3):
    whole = jpeg_bytes(26, size=(200, 150))
    r = _rejected(client, ev, db, s3, whole[: len(whole) // 2])
    assert r.status_code == 422 and r.json()["detail"]["code"] == "corrupt_image"


def test_u12_the_bytes_decide_not_the_extension(client, ev, db):
    done = upload_single(client, ev["id"], png_bytes(), name="actually-a-png.jpg")
    assert done["asset"]["content_type"] == "image/png"


def test_u13_heic_and_raw_are_refused_with_an_honest_message(client, ev, db, s3):
    heic = b"\x00\x00\x00\x18ftypheic\x00\x00\x00\x00mif1heic" + random_bytes(300)
    r = _rejected(client, ev, db, s3, heic, name="IMG_0001.jpg")  # even if renamed
    assert (
        r.json()["detail"]["code"] == "heic_unsupported"
        and "Export" in r.json()["detail"]["message"]
    )
    # declared up front: refused before any byte is uploaded or any space reserved
    early = start(client, ev["id"], heic, name="IMG_0002.HEIC", ctype="image/heic")
    assert early.status_code == 415 and early.json()["detail"]["code"] == "heic_unsupported"
    raw = start(client, ev["id"], b"x" * 100, name="DSC_0001.NEF", ctype="application/octet-stream")
    assert raw.status_code == 415 and raw.json()["detail"]["code"] == "raw_unsupported"
    assert (
        db.execute(text("SELECT count(*) FROM upload_session WHERE reserved_bytes > 0")).scalar()
        == 0
    )


def test_u14_a_decompression_bomb_is_refused_before_any_pixel_is_decoded(
    client, ev, db, s3, monkeypatch
):
    from app.config import get_settings

    monkeypatch.setattr(get_settings(), "max_decoded_pixels", 1_000_000)
    bomb = png_bytes(size=(4000, 4000), color=(0, 0, 0))  # tiny on disk, 16 M pixels
    assert len(bomb) < 100_000
    r = _rejected(client, ev, db, s3, bomb, name="bomb.png", ctype="image/png")
    assert r.json()["detail"]["code"] == "too_many_pixels"


def test_u14_empty_and_oversized_declarations_are_refused_at_initiation(client, ev, monkeypatch):
    from app.config import get_settings

    r = client.post(
        f"/api/events/{ev['id']}/uploads",
        json={"filename": "a.jpg", "size": 0, "content_type": "image/jpeg"},
        headers={"Idempotency-Key": new_key()},
    )
    assert r.status_code == 422  # size must be positive
    monkeypatch.setattr(get_settings(), "max_upload_bytes", 1000)
    r = start(client, ev["id"], b"x" * 2000)
    assert r.status_code == 413 and r.json()["detail"]["code"] == "too_large"


def test_u12_hostile_names_and_paths_are_neutralised(client, ev, db):
    r = start(client, ev["id"], jpeg_bytes(27), name="bad\r\nname\x00.jpg")
    assert r.status_code == 422 and r.json()["detail"]["code"] == "invalid_filename"
    done = upload_single(client, ev["id"], jpeg_bytes(28), name="../../etc/passwd.jpg")
    assert done["filename"] == "passwd.jpg"
    key = db.execute(text("SELECT key FROM storage_object WHERE kind='original'")).scalar()
    assert "passwd" not in key
    for bad in ("/abs/x.jpg", "C:/x/y.jpg", "../up/x.jpg"):
        album = client.post(f"/api/events/{ev['id']}/albums", json={"title": "A"}).json()
        r = start(client, ev["id"], jpeg_bytes(29), album_id=album["id"], relative_path=bad)
        assert r.status_code == 422 and r.json()["detail"]["code"] == "invalid_path", bad


# ---- albums / folders from a folder import --------------------------------------------------------------
def test_folder_import_creates_the_folder_structure_once(client, ev, db):
    album = client.post(f"/api/events/{ev['id']}/albums", json={"title": "Day 1"}).json()
    a = upload_single(
        client, ev["id"], jpeg_bytes(30), album_id=album["id"], relative_path="Stage/Left/a.jpg"
    )
    b = upload_single(
        client, ev["id"], jpeg_bytes(31), album_id=album["id"], relative_path="Stage/Left/b.jpg"
    )
    c = upload_single(
        client, ev["id"], jpeg_bytes(32), album_id=album["id"], relative_path="Stage/c.jpg"
    )
    names = db.execute(text("SELECT name, depth FROM folder ORDER BY depth")).all()
    assert [tuple(n) for n in names] == [("Stage", 1), ("Left", 2)]  # created once, not per file
    folder_of = {
        r[0]: r[1]
        for r in db.execute(text("SELECT id::text, folder_id::text FROM media_asset")).all()
    }
    assert folder_of[a["asset_id"]] == folder_of[b["asset_id"]] != folder_of[c["asset_id"]]


def test_a_folder_path_needs_an_album_and_the_album_must_be_in_this_event(client, ev):
    r = start(client, ev["id"], jpeg_bytes(33), relative_path="Day 1/a.jpg")
    assert r.status_code == 422 and r.json()["detail"]["code"] == "album_required"
    other_event = new_event(client, "Other")
    foreign = client.post(f"/api/events/{other_event['id']}/albums", json={"title": "X"}).json()
    r = start(client, ev["id"], jpeg_bytes(34), album_id=foreign["id"])
    assert r.status_code == 404


def test_an_album_deleted_while_the_file_was_uploading_refuses_the_photo_cleanly(
    client, ev, db, s3
):
    album = client.post(f"/api/events/{ev['id']}/albums", json={"title": "Gone soon"}).json()
    data = jpeg_bytes(35)
    sess = start(client, ev["id"], data, album_id=album["id"]).json()
    assert put(sess["uploads"][0], data).status_code == 200
    assert client.delete(f"/api/albums/{album['id']}").status_code in (200, 204)
    r = client.post(f"/api/uploads/{sess['id']}/complete")
    assert r.status_code == 409 and r.json()["detail"]["code"] == "album_not_found"
    assert db.execute(text("SELECT count(*) FROM media_asset")).scalar() == 0
    assert db.execute(text("SELECT count(*) FROM storage_object")).scalar() == 0
    assert stored_keys(s3, ev) == []  # neither the canonical copy nor staging remain


# ---- archived events ------------------------------------------------------------------------------------
def test_an_archived_event_accepts_no_new_uploads_and_pauses_finalizing(client, ev, db):
    data = jpeg_bytes(36)
    sess = start(client, ev["id"], data).json()
    assert put(sess["uploads"][0], data).status_code == 200
    assert client.patch(f"/api/events/{ev['id']}", json={"state": "archived"}).status_code == 200
    r = client.post(f"/api/uploads/{sess['id']}/complete")
    assert r.status_code == 409 and r.json()["detail"]["code"] == "event_archived"
    assert start(client, ev["id"], data).status_code == 409
    assert client.patch(f"/api/events/{ev['id']}", json={"state": "active"}).status_code == 200
    assert client.post(f"/api/uploads/{sess['id']}/complete").status_code == 200  # nothing was lost


def test_the_portal_can_list_uploads_that_are_still_in_flight(client, ev):
    sess = start(client, ev["id"], jpeg_bytes(37)).json()
    done = upload_single(client, ev["id"], jpeg_bytes(38))
    listing = client.get(f"/api/events/{ev['id']}/uploads").json()
    assert [s["id"] for s in listing] == [sess["id"]]
    everything = client.get(f"/api/events/{ev['id']}/uploads?active=false").json()
    assert {s["id"] for s in everything} == {sess["id"], done["id"]}
    assert all(
        "uploads" in s and s["uploads"] == [] for s in listing
    )  # no signed URLs in a listing
    assert "http" not in json.dumps(listing)
