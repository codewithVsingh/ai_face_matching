"""Pure-logic checks: error normalisation, provider routing, configuration rules, cloud profiles.
No network. The cloud adapters are exercised only up to URL signing (nothing here calls IDrive e2
or Backblaze B2); live behaviour is a separate, owner-authorised step."""

from __future__ import annotations

import dataclasses
import types
import uuid
from urllib.parse import parse_qs, urlparse

import pytest
from botocore.exceptions import ClientError, ConnectTimeoutError, EndpointConnectionError

from app.storage import providers
from app.storage.base import (
    AccessDenied,
    Capabilities,
    ChecksumMismatch,
    Conflict,
    ObjectNotFound,
    PermanentStorageError,
    ProviderUnavailable,
    QuotaExceeded,
    StorageTimeout,
    Throttled,
    TransientStorageError,
    UnsupportedCapability,
    canonical_key,
    staging_key,
)
from app.storage.local import LocalDiskStorage
from app.storage.registry import StorageRegistry, resolve
from app.storage.s3 import S3Config, S3Storage, translate_error


def _client_error(code: str, status: int, rid: str = "REQ-1") -> ClientError:
    return ClientError(
        {
            "Error": {"Code": code, "Message": "secret internal detail"},
            "ResponseMetadata": {"HTTPStatusCode": status, "RequestId": rid},
        },
        "GetObject",
    )


@pytest.mark.parametrize(
    "code,status,expected",
    [
        ("NoSuchKey", 404, ObjectNotFound),
        ("NoSuchUpload", 404, ObjectNotFound),
        ("AccessDenied", 403, AccessDenied),
        ("InvalidAccessKeyId", 403, AccessDenied),
        ("SlowDown", 503, Throttled),
        ("TooManyRequests", 429, Throttled),
        ("RequestTimeout", 408, StorageTimeout),
        ("BadDigest", 400, ChecksumMismatch),
        ("XAmzContentChecksumMismatch", 400, ChecksumMismatch),
        ("EntityTooLarge", 400, QuotaExceeded),
        ("PreconditionFailed", 412, Conflict),
        ("NotImplemented", 501, UnsupportedCapability),
        ("InternalError", 500, TransientStorageError),
        ("ServiceUnavailable", 503, TransientStorageError),
        ("MalformedXML", 400, PermanentStorageError),
    ],
)
def test_sdk_errors_are_normalised(code, status, expected):
    err = translate_error(_client_error(code, status))
    assert type(err) is expected
    assert "secret internal detail" not in str(err)  # provider text never leaks


def test_retryability_is_part_of_the_classification():
    assert translate_error(_client_error("SlowDown", 503)).retryable
    assert translate_error(_client_error("InternalError", 500)).retryable
    assert not translate_error(_client_error("AccessDenied", 403)).retryable
    assert not translate_error(_client_error("BadDigest", 400)).retryable
    assert not translate_error(_client_error("NoSuchKey", 404)).retryable
    assert translate_error(ConnectTimeoutError(endpoint_url="http://x")).retryable
    assert isinstance(
        translate_error(EndpointConnectionError(endpoint_url="http://x")), TransientStorageError
    )


def test_request_id_is_sanitised():
    err = translate_error(_client_error("NoSuchKey", 404, rid="abc\r\nSet-Cookie: x=1 DEF"))
    assert err.request_id == "abcSet-Cookie:x1DEF"  # only [A-Za-z0-9_.:-] survives
    assert " " not in (err.request_id or "") and "\r" not in (err.request_id or "")


def test_capabilities_can_only_be_removed_by_config():
    caps = Capabilities(multipart=True, presigned_put=True, checksum_algorithms=("sha256",))
    cut = caps.without({"multipart", "checksum_algorithms", "no_such_flag"})
    assert cut.multipart is False and cut.presigned_put is True and cut.checksum_algorithms == ()


# ---- registry: each object is read from the provider it was written to --------------------------
def _registry(tmp_path, default="a", disabled=()):
    adapters = {
        "a": LocalDiskStorage(tmp_path / "a", name="a"),
        "b": LocalDiskStorage(tmp_path / "b", name="b"),
    }
    return StorageRegistry(adapters, default=default, disabled=disabled), adapters


def test_changing_the_default_does_not_move_reads(tmp_path):
    reg, adapters = _registry(tmp_path, default="a")
    key = canonical_key(uuid.uuid4(), uuid.uuid4(), uuid.uuid4(), "original")
    reg.put_bytes(key, b"old-object")  # new writes go to the default (a)
    assert adapters["a"].exists(key)
    reg2 = StorageRegistry(adapters, default="b")  # default changed
    reg2.put_bytes(key, b"new-object-same-key")  # a coincidentally identical key now exists in b
    assert reg2.for_backend("a").read_bytes(key) == b"old-object"  # old object still routed to a
    assert reg2.for_backend("b").read_bytes(key) == b"new-object-same-key"


def test_unknown_or_disabled_provider_fails_closed(tmp_path):
    reg, _ = _registry(tmp_path, disabled=("b",))
    with pytest.raises(ProviderUnavailable):
        reg.for_backend("nope")
    with pytest.raises(ProviderUnavailable):
        reg.for_backend("b")
    with pytest.raises(ProviderUnavailable):
        StorageRegistry({"a": LocalDiskStorage(tmp_path / "x", name="a")}, default="zzz")
    with pytest.raises(ProviderUnavailable):
        StorageRegistry(
            {"a": LocalDiskStorage(tmp_path / "x", name="a")}, default="a", disabled=("a",)
        )


def test_a_changed_bucket_is_refused_not_guessed(tmp_path):
    reg, adapters = _registry(tmp_path)
    adapters["a"].bucket = "bucket-now"
    obj = types.SimpleNamespace(backend="a", bucket="bucket-before")
    with pytest.raises(ProviderUnavailable):
        reg.for_object(obj)
    assert reg.for_object(types.SimpleNamespace(backend="a", bucket="bucket-now")) is adapters["a"]


def test_a_bare_adapter_serves_only_its_own_backend_name(tmp_path):
    bare = LocalDiskStorage(tmp_path / "x")  # name "local"
    assert resolve(bare, "local") is bare
    with pytest.raises(ProviderUnavailable):
        resolve(bare, "local_s3")


# ---- configuration ------------------------------------------------------------------------------
GOOD = {
    "AFM_STORAGE_LOCAL_S3_ENDPOINT": "http://127.0.0.1:9000",
    "AFM_STORAGE_LOCAL_S3_REGION": "us-east-1",
    "AFM_STORAGE_LOCAL_S3_BUCKET": "b",
    "AFM_STORAGE_LOCAL_S3_ACCESS_KEY_ID": "AK",
    "AFM_STORAGE_LOCAL_S3_SECRET_ACCESS_KEY": "SK-very-secret",
}


def test_unconfigured_and_half_configured_providers_are_inactive_not_fatal(tmp_path, monkeypatch):
    reg = providers.build_registry({})
    assert reg.providers == ["local"]
    partial = {k: v for k, v in GOOD.items() if "SECRET" not in k}
    assert providers.build_registry(partial).providers == ["local"]  # missing secret: inactive


def test_default_provider_must_exist_there_is_no_silent_fallback(monkeypatch):
    from app.config import get_settings

    monkeypatch.setattr(get_settings(), "storage_default_provider", "b2")
    with pytest.raises(ProviderUnavailable):
        providers.build_registry({})


def test_plain_http_only_for_loopback_or_private_hosts_never_for_cloud():
    for ok in (
        "http://127.0.0.1:9000",
        "http://localhost:9000",
        "http://192.168.1.20:9000",
        "https://s3.example.com",
    ):
        providers.validate_endpoint(ok, "x")
    for bad in (
        "http://s3.example.com",
        "ftp://x",
        "http://user:pw@127.0.0.1",
        "https://x/?a=b",
        "not a url",
    ):
        with pytest.raises(ProviderUnavailable):
            providers.validate_endpoint(bad, "x")


def test_credentials_never_appear_in_repr_or_reports():
    cfg = providers.load_s3_config(providers.PROFILES["local_s3"], GOOD)
    assert "SK-very-secret" not in repr(cfg) and "SK-very-secret" not in str(cfg)


def test_config_can_disable_capabilities_per_provider():
    env = {**GOOD, "AFM_STORAGE_LOCAL_S3_DISABLE_CAPS": "multipart, versioning"}
    reg = providers.build_registry(env)
    caps = reg.for_backend("local_s3").capabilities
    assert caps.multipart is False and caps.versioning is False and caps.presigned_put is True


# ---- cloud candidates: configuration and URL signing only (NOT live-tested) ---------------------
def _cloud_cfg(provider: str, **over) -> S3Config:
    profile = providers.PROFILES[provider]
    env = {
        f"AFM_STORAGE_{profile.env_id}_ENDPOINT": "https://s3.region.example.com",
        f"AFM_STORAGE_{profile.env_id}_REGION": "region-1",
        f"AFM_STORAGE_{profile.env_id}_BUCKET": "private-test-bucket",
        f"AFM_STORAGE_{profile.env_id}_ACCESS_KEY_ID": "AKEXAMPLE",
        f"AFM_STORAGE_{profile.env_id}_SECRET_ACCESS_KEY": "SKEXAMPLE",
        **{f"AFM_STORAGE_{profile.env_id}_{k}": v for k, v in over.items()},
    }
    cfg = providers.load_s3_config(profile, env)
    assert cfg is not None
    return cfg


@pytest.mark.parametrize("provider", ["idrive_e2", "b2"])
def test_cloud_providers_sign_https_urls_for_the_configured_host(provider):
    cfg = _cloud_cfg(provider)
    s = S3Storage(cfg, providers.PROFILES[provider].capabilities)
    key = staging_key(uuid.uuid4(), uuid.uuid4(), uuid.uuid4())
    url = s.presign_put(key, 600, content_length=1234, content_type="image/jpeg")
    u = urlparse(url)
    q = parse_qs(u.query)
    assert u.scheme == "https" and u.netloc == "s3.region.example.com"
    assert u.path == f"/private-test-bucket/{key}"  # path-style addressing
    assert q["X-Amz-Expires"] == ["600"] and "X-Amz-Signature" in q
    assert "content-length" in q["X-Amz-SignedHeaders"][0]
    assert "SKEXAMPLE" not in url


def test_virtual_host_addressing_puts_the_bucket_in_the_host():
    cfg = _cloud_cfg("idrive_e2", ADDRESSING="virtual")
    s = S3Storage(cfg, providers.PROFILES["idrive_e2"].capabilities)
    key = canonical_key(uuid.uuid4(), uuid.uuid4(), uuid.uuid4(), "original")
    u = urlparse(s.presign_get(key, 60))
    assert u.netloc == "private-test-bucket.s3.region.example.com" and u.path == f"/{key}"


def test_signed_url_uses_the_browser_facing_endpoint_not_the_internal_one():
    cfg = dataclasses.replace(
        _cloud_cfg("idrive_e2"),
        endpoint="http://10.0.0.5:9000",
        public_endpoint="https://files.example.com",
    )
    s = S3Storage(cfg, providers.PROFILES["idrive_e2"].capabilities)
    key = staging_key(uuid.uuid4(), uuid.uuid4(), uuid.uuid4())
    assert (
        urlparse(s.presign_put(key, 60, content_length=1, content_type="image/png")).netloc
        == "files.example.com"
    )


def test_backblaze_always_enumerates_versions_on_delete():
    cfg = _cloud_cfg("b2")
    assert cfg.always_versioned is True
    assert S3Storage(cfg, providers.PROFILES["b2"].capabilities)._versioning_status() == "Enabled"
    assert providers.PROFILES["b2"].capabilities.lifecycle_rules is False  # Native API only


def test_cloud_profiles_claim_documented_not_verified_evidence():
    assert providers.PROFILES["idrive_e2"].evidence == "documented"
    assert providers.PROFILES["b2"].evidence == "documented"
    assert providers.PROFILES["local_s3"].evidence == "local_tested"
