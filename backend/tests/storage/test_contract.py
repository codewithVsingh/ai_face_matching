"""Provider contract suite: the same assertions run against the local-disk provider and, with real
SDK traffic, against the local S3-compatible store. A mock passing would not count: nothing here
is mocked."""

from __future__ import annotations

import hashlib
import io
import time
import uuid

import httpx
import pytest

from app.storage.base import (
    AlreadyExists,
    ObjectNotFound,
    PartInfo,
    StorageError,
    UnsupportedCapability,
    canonical_key,
)

DATA = b"event-photo-bytes-" * 500


def test_put_read_stat_delete_roundtrip(store, key):
    store.put_bytes(key, DATA)
    assert store.exists(key)
    assert store.read_bytes(key) == DATA
    meta = store.stat(key)
    assert meta.size == len(DATA)
    with store.open(key) as f:
        assert f.read(5) == DATA[:5]
    store.delete(key)
    assert not store.exists(key)
    store.delete(key)  # deleting what is already gone is not an error


def test_originals_are_immutable_unless_derivative(store, key):
    store.put_bytes(key, b"one")
    with pytest.raises(AlreadyExists):
        store.put_bytes(key, b"two")
    assert store.read_bytes(key) == b"one"
    store.put_bytes(key, b"three", overwrite=True)  # derivatives are regenerable
    assert store.read_bytes(key) == b"three"


def test_missing_object_is_a_normalised_not_found(store, key):
    with pytest.raises(ObjectNotFound):
        store.stat(key)
    with pytest.raises(ObjectNotFound):
        store.read_bytes(key)
    assert store.exists(key) is False


def test_keys_that_are_not_server_generated_are_refused(store):
    for bad in ["../etc/passwd", "v1/x/y", "a/b/c/original.jpg", "/abs", "v1/staging/../x", ""]:
        with pytest.raises(StorageError):
            store.put_bytes(bad, b"x")


def test_ranged_read(store, key):
    store.put_bytes(key, bytes(range(256)) * 8)
    got = b"".join(store.iter_chunks(key, start=10, end=19))
    assert got == (bytes(range(256)) * 8)[10:20]


def test_put_stream_and_server_side_copy(store, key):
    store.put_stream(key, io.BytesIO(DATA), len(DATA), "image/jpeg")
    dst = canonical_key(uuid.uuid4(), uuid.uuid4(), uuid.uuid4(), "original")
    store.copy(key, dst)
    assert store.read_bytes(dst) == DATA
    with pytest.raises(AlreadyExists):
        store.copy(key, dst)  # never overwrites
    missing = canonical_key(uuid.uuid4(), uuid.uuid4(), uuid.uuid4(), "original")
    with pytest.raises(ObjectNotFound):
        store.copy(missing, canonical_key(uuid.uuid4(), uuid.uuid4(), uuid.uuid4(), "original"))


def test_inventory_is_scoped_to_a_prefix_and_paginated(store):
    org, event = uuid.uuid4(), uuid.uuid4()
    keys = {canonical_key(org, event, uuid.uuid4(), "original") for _ in range(5)}
    for k in keys:
        store.put_bytes(k, b"x")
    other = canonical_key(uuid.uuid4(), uuid.uuid4(), uuid.uuid4(), "original")
    store.put_bytes(other, b"x")
    seen, token = [], None
    while True:
        page = store.list_objects(f"v1/{org}/{event}/", limit=2, token=token)
        assert len(page.keys) <= 2
        seen += [m.key for m in page.keys]
        token = page.next_token
        if not token:
            break
    assert set(seen) == keys and other not in seen


# ---- S3-only behaviour (the local-disk provider declares these unsupported) ---------------------
def test_local_disk_declares_signed_urls_and_multipart_unsupported(tmp_path, key):
    from app.storage.local import LocalDiskStorage

    disk = LocalDiskStorage(tmp_path / "d")
    with pytest.raises(UnsupportedCapability):
        disk.presign_put(key, 60, content_length=1, content_type="image/jpeg")
    with pytest.raises(UnsupportedCapability):
        disk.create_multipart(key, "image/jpeg")
    assert disk.capabilities.multipart is False


def test_bucket_is_private_anonymous_requests_are_denied(s3_store, key):
    s3_store.put_bytes(key, DATA)
    base = f"{s3_store.cfg.endpoint}/{s3_store.bucket}"
    assert httpx.get(f"{base}/{key}").status_code == 403
    assert httpx.get(f"{base}?list-type=2").status_code == 403


def test_signed_get_works_then_expires(s3_store, key):
    s3_store.put_bytes(key, DATA)
    url = s3_store.presign_get(key, 2, filename='my "photo".jpg')
    r = httpx.get(url)
    assert r.status_code == 200 and r.content == DATA
    assert "attachment" in r.headers["content-disposition"]
    time.sleep(3.2)
    assert httpx.get(url).status_code == 403  # expired


def test_signed_url_is_bound_to_one_object(s3_store, key, skey):
    s3_store.put_bytes(key, DATA)
    s3_store.put_bytes(skey, b"other")
    url = s3_store.presign_get(key, 60)
    tampered = url.replace(key, skey)
    assert httpx.get(tampered).status_code == 403


def test_signed_put_binds_length_and_type_and_object(s3_store, skey):
    body = b"p" * 4096
    url = s3_store.presign_put(skey, 60, content_length=len(body), content_type="image/jpeg")
    assert "content-length" in url.lower()
    assert (
        httpx.put(url, content=b"q" * 9000, headers={"Content-Type": "image/jpeg"}).status_code
        == 403
    )
    assert httpx.put(url, content=body, headers={"Content-Type": "text/html"}).status_code == 403
    assert httpx.put(url, content=body, headers={"Content-Type": "image/jpeg"}).status_code == 200
    assert s3_store.stat(skey).size == len(body)


def test_multipart_initiate_sign_list_complete_and_verify(s3_store, skey):
    part = 5 * 1024 * 1024
    p1, p2 = b"a" * part, b"b" * 1234
    upload_id = s3_store.create_multipart(skey, "image/jpeg")
    for n, blob in ((1, p1), (2, p2)):
        url = s3_store.presign_part(skey, upload_id, n, 60, content_length=len(blob))
        assert httpx.put(url, content=blob).status_code == 200
    # wrong length for a part URL is refused (signature covers content-length)
    bad = s3_store.presign_part(skey, upload_id, 3, 60, content_length=10)
    assert httpx.put(bad, content=b"z" * 11).status_code == 403
    parts = s3_store.list_parts(skey, upload_id)
    assert [(p.part_number, p.size) for p in parts] == [(1, part), (2, 1234)]
    assert any(u.upload_id == upload_id for u in s3_store.list_multipart_uploads("v1/staging/"))
    meta = s3_store.complete_multipart(skey, upload_id, parts)
    assert meta.size == part + 1234
    # the multipart ETag is opaque, NOT the digest of the bytes
    assert meta.etag != hashlib.md5(p1 + p2).hexdigest()
    assert "-" in meta.etag
    assert b"".join(s3_store.iter_chunks(skey))[:3] == b"aaa"


def test_multipart_completion_with_a_wrong_etag_fails(s3_store, skey):
    from app.storage.base import StorageError

    upload_id = s3_store.create_multipart(skey, "image/jpeg")
    url = s3_store.presign_part(skey, upload_id, 1, 60, content_length=10)
    httpx.put(url, content=b"c" * 10)
    with pytest.raises(StorageError):
        s3_store.complete_multipart(skey, upload_id, [PartInfo(1, 10, "0" * 32)])
    s3_store.abort_multipart(skey, upload_id)


def test_abort_removes_the_upload_and_is_idempotent(s3_store, skey):
    upload_id = s3_store.create_multipart(skey, "image/jpeg")
    assert any(u.upload_id == upload_id for u in s3_store.list_multipart_uploads("v1/staging/"))
    s3_store.abort_multipart(skey, upload_id)
    s3_store.abort_multipart(skey, upload_id)  # already gone: not an error
    assert not any(u.upload_id == upload_id for u in s3_store.list_multipart_uploads("v1/staging/"))


def test_cors_allows_the_portal_origin_only(s3_store, skey):
    url = s3_store.presign_put(skey, 60, content_length=3, content_type="image/jpeg")
    ok = httpx.options(
        url, headers={"Origin": "http://localhost:5173", "Access-Control-Request-Method": "PUT"}
    )
    assert ok.headers.get("access-control-allow-origin") == "http://localhost:5173"
    evil = httpx.options(
        url, headers={"Origin": "http://evil.example", "Access-Control-Request-Method": "PUT"}
    )
    assert "access-control-allow-origin" not in evil.headers


def test_capability_switch_fails_explicitly_not_silently(s3_base_cfg, s3_store, skey):
    import dataclasses

    from app.storage.s3 import S3Storage

    caps = s3_store.capabilities.without({"multipart", "presigned_put"})
    limited = S3Storage(dataclasses.replace(s3_base_cfg, bucket=s3_store.bucket), caps)
    with pytest.raises(UnsupportedCapability):
        limited.create_multipart(skey, "image/jpeg")
    with pytest.raises(UnsupportedCapability):
        limited.presign_put(skey, 60, content_length=1, content_type="image/jpeg")


def test_delete_on_a_versioned_bucket_removes_every_version_and_marker(s3_versioned_store, key):
    st = s3_versioned_store
    st.put_bytes(key, b"v1")
    st.put_bytes(key, b"v2", overwrite=True)
    st.admin.delete_object(Bucket=st.bucket, Key=key)  # a plain delete only adds a marker
    res = st.admin.list_object_versions(Bucket=st.bucket, Prefix=key)
    assert len(res.get("Versions", [])) == 2 and len(res.get("DeleteMarkers", [])) == 1
    result = st.delete_all_versions(key)
    assert result.deleted == 2 and result.markers == 1
    after = st.admin.list_object_versions(Bucket=st.bucket, Prefix=key)
    assert not after.get("Versions") and not after.get("DeleteMarkers")
    assert not st.exists(key)


def test_stat_reports_the_provider_sha256_when_it_was_stored(s3_store, key):
    import base64

    body = b"checksum me"
    digest = base64.b64encode(hashlib.sha256(body).digest()).decode()
    s3_store._c.put_object(Bucket=s3_store.bucket, Key=key, Body=body, ChecksumSHA256=digest)
    assert s3_store.stat(key).checksum_sha256 == digest
