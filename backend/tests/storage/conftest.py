"""Fixtures for the storage contract suite.

`local` runs everywhere. `local_s3` needs the disposable local S3-compatible store
(`docker compose --env-file .env --env-file .env.local --profile s3 up -d s3`) and is SKIPPED, with
a reason, when it is not reachable - a skip is never counted as a pass. The suite creates and
destroys its own throw-away buckets and refuses any endpoint that is not loopback/private.
"""

from __future__ import annotations

import dataclasses
import secrets
import uuid

import boto3
import pytest
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError

from app.storage import providers
from app.storage.base import Capabilities, canonical_key, staging_key
from app.storage.local import LocalDiskStorage
from app.storage.s3 import S3Config, S3Storage


@pytest.fixture(scope="session")
def s3_base_cfg() -> S3Config:
    cfg = providers.load_s3_config(providers.PROFILES["local_s3"], providers._env())
    if cfg is None:
        pytest.skip("local S3-compatible store is not configured (.env.local)")
    from urllib.parse import urlparse

    assert providers._is_local_host(urlparse(cfg.endpoint).hostname), (
        "refusing a non-local endpoint"
    )
    return cfg


def _admin(cfg: S3Config):
    return boto3.client(
        "s3",
        endpoint_url=cfg.endpoint,
        region_name=cfg.region,
        aws_access_key_id=cfg.access_key_id,
        aws_secret_access_key=cfg.secret_access_key,
        config=Config(
            signature_version="s3v4",
            s3={"addressing_style": "path"},
            retries={"max_attempts": 2},
            connect_timeout=3,
            read_timeout=10,
        ),
    )


def _empty_and_drop(admin, bucket: str) -> None:
    try:
        for page in admin.get_paginator("list_object_versions").paginate(Bucket=bucket):
            objs = [
                {"Key": v["Key"], "VersionId": v["VersionId"]}
                for v in (*page.get("Versions", []), *page.get("DeleteMarkers", []))
            ]
            if objs:
                admin.delete_objects(Bucket=bucket, Delete={"Objects": objs, "Quiet": True})
        for u in admin.list_multipart_uploads(Bucket=bucket).get("Uploads", []):
            admin.abort_multipart_upload(Bucket=bucket, Key=u["Key"], UploadId=u["UploadId"])
        admin.delete_bucket(Bucket=bucket)
    except (ClientError, BotoCoreError):
        pass


def _make_bucket(cfg: S3Config, versioned: bool):
    admin = _admin(cfg)
    name = f"afm-contract-{secrets.token_hex(6)}"
    try:
        admin.create_bucket(Bucket=name)
    except (ClientError, BotoCoreError) as exc:
        pytest.skip(f"local S3-compatible store is not reachable: {type(exc).__name__}")
    if versioned:
        admin.put_bucket_versioning(Bucket=name, VersioningConfiguration={"Status": "Enabled"})
    return admin, name


@pytest.fixture(scope="session")
def s3_store(s3_base_cfg):
    admin, name = _make_bucket(s3_base_cfg, versioned=False)
    store = S3Storage(
        dataclasses.replace(s3_base_cfg, bucket=name), providers.PROFILES["local_s3"].capabilities
    )
    store.admin = admin  # test-only handle for raw checks
    yield store
    _empty_and_drop(admin, name)


@pytest.fixture(scope="session")
def s3_versioned_store(s3_base_cfg):
    admin, name = _make_bucket(s3_base_cfg, versioned=True)
    store = S3Storage(
        dataclasses.replace(s3_base_cfg, bucket=name), providers.PROFILES["local_s3"].capabilities
    )
    store.admin = admin
    yield store
    _empty_and_drop(admin, name)


@pytest.fixture(params=["local", "local_s3"])
def store(request, tmp_path, s3_store):
    if request.param == "local":
        return LocalDiskStorage(tmp_path / "disk")
    return s3_store


@pytest.fixture
def key() -> str:
    return canonical_key(uuid.uuid4(), uuid.uuid4(), uuid.uuid4(), "original")


@pytest.fixture
def skey() -> str:
    return staging_key(uuid.uuid4(), uuid.uuid4(), uuid.uuid4())


@pytest.fixture
def no_caps() -> Capabilities:
    return Capabilities()
