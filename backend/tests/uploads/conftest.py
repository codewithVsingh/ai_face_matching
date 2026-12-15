"""Fixtures for the Phase 6 direct-upload suite.

The WHOLE app (API, worker, exports) runs against a registry whose default provider is the
disposable local S3-compatible store, with the legacy local-disk provider next to it - exactly the
mixed state a real deployment is in after switching the default. Everything skips, with a reason,
when that store is not running (a skip is never a pass)."""

from __future__ import annotations

import pytest

from app.storage.local import LocalDiskStorage
from app.storage.registry import StorageRegistry
from tests.storage.conftest import (  # noqa: F401  (fixtures re-used from the contract suite)
    s3_base_cfg,
    s3_store,
    s3_versioned_store,
)


@pytest.fixture
def local_disk(tmp_path) -> LocalDiskStorage:
    return LocalDiskStorage(tmp_path / "disk")


@pytest.fixture
def registry(local_disk, s3_store) -> StorageRegistry:  # noqa: F811
    return StorageRegistry({"local": local_disk, "local_s3": s3_store}, default="local_s3")


@pytest.fixture
def storage(registry):
    """Overrides the harness fixture of the same name: every client, worker and export in this
    directory talks to the registry, never to a bare local disk."""
    return registry
