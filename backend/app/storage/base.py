"""Storage contract: errors, key rules, capabilities and the adapter Protocols.

Storage providers hold BYTES only. Who may see them is decided by the database (tenant, event,
asset state), never by a bucket name or an object key. Keys are opaque and built only from UUIDs and
random tokens generated here: user-supplied filenames, folder names or paths never reach this layer,
so there is nothing to traverse.

Two key shapes exist:

* legacy (Phases 2-5, kept readable forever): ``org/event/asset/kind.ext`` and ``org/event/exports/id.zip``
* v1 (Phase 6):  ``v1/<org>/<event>/<asset>/<kind>/<token>``  (canonical, immutable)
                 ``v1/staging/<org>/<event>/<session>/<token>`` (browser-writable, never served)

Originals are immutable by policy: ``put_file``/``put_bytes`` refuse to overwrite unless the caller
says it is a regenerable derivative.
"""

from __future__ import annotations

import re
import secrets
import uuid
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path
from typing import BinaryIO, Protocol, runtime_checkable

_UUID = r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}"
_TOKEN = r"[0-9a-f]{32}"
KEY_RE = re.compile(
    rf"^{_UUID}/{_UUID}/(?:{_UUID}/(?:original|thumb|preview)\.(?:jpg|png|webp)|exports/{_UUID}\.zip)$"
)
V1_KEY_RE = re.compile(rf"^v1/{_UUID}/{_UUID}/{_UUID}/(?:original|thumb|preview)/{_TOKEN}$")
STAGING_KEY_RE = re.compile(rf"^v1/staging/{_UUID}/{_UUID}/{_UUID}/{_TOKEN}$")

# The only prefixes cleanup tools may ever list or delete (see storage_ops).
MANAGED_PREFIXES = ("v1/",)

EXT_FOR_TYPE = {"image/jpeg": "jpg", "image/png": "png", "image/webp": "webp"}


def is_valid_key(key: str) -> bool:
    return bool(KEY_RE.match(key) or V1_KEY_RE.match(key) or STAGING_KEY_RE.match(key))


# ---- errors -------------------------------------------------------------------------------------
class StorageError(RuntimeError):
    """Base class. `code` is a stable, safe string; `retryable` says whether trying again can help."""

    code = "storage_error"
    retryable = False

    def __init__(self, message: str = "", *, request_id: str | None = None) -> None:
        super().__init__(message or self.code)
        self.request_id = request_id


class AlreadyExists(StorageError):
    code = "already_exists"


class ObjectNotFound(StorageError):
    code = "not_found"


class AccessDenied(StorageError):
    code = "access_denied"


class UnsupportedCapability(StorageError):
    code = "unsupported_capability"


class Throttled(StorageError):
    code = "throttled"
    retryable = True


class StorageTimeout(StorageError):
    code = "timeout"
    retryable = True


class TransientStorageError(StorageError):
    code = "transient"
    retryable = True


class Conflict(StorageError):
    code = "conflict"


class ChecksumMismatch(StorageError):
    code = "checksum_mismatch"


class QuotaExceeded(StorageError):
    code = "provider_quota"


class PermanentStorageError(StorageError):
    code = "permanent"


class ProviderUnavailable(StorageError):
    """Unknown, disabled or unconfigured provider. Fails closed: never fall back to another one."""

    code = "provider_unavailable"


# ---- keys ---------------------------------------------------------------------------------------
def object_key(
    org_id: uuid.UUID, event_id: uuid.UUID, asset_id: uuid.UUID, kind: str, ext: str
) -> str:
    """Legacy key (still used by the local-disk provider and by existing objects)."""
    key = f"{org_id}/{event_id}/{asset_id}/{kind}.{ext}"
    if not KEY_RE.match(key):
        raise StorageError(f"invalid storage key: {key!r}")
    return key


def export_key(org_id: uuid.UUID, event_id: uuid.UUID, export_id: uuid.UUID) -> str:
    key = f"{org_id}/{event_id}/exports/{export_id}.zip"
    if not KEY_RE.match(key):
        raise StorageError(f"invalid storage key: {key!r}")
    return key


def new_token() -> str:
    return secrets.token_hex(16)


def canonical_key(
    org_id: uuid.UUID, event_id: uuid.UUID, asset_id: uuid.UUID, kind: str, token: str | None = None
) -> str:
    """Server-only canonical key. A browser never gets a URL for one of these."""
    key = f"v1/{org_id}/{event_id}/{asset_id}/{kind}/{token or new_token()}"
    if not V1_KEY_RE.match(key):
        raise StorageError(f"invalid storage key: {key!r}")
    return key


def staging_key(
    org_id: uuid.UUID, event_id: uuid.UUID, session_id: uuid.UUID, token: str | None = None
) -> str:
    key = f"v1/staging/{org_id}/{event_id}/{session_id}/{token or new_token()}"
    if not STAGING_KEY_RE.match(key):
        raise StorageError(f"invalid storage key: {key!r}")
    return key


# ---- data carried across the contract -----------------------------------------------------------
@dataclass(frozen=True)
class Capabilities:
    """What a provider can do. Unsupported operations fail explicitly (UnsupportedCapability);
    nothing silently downgrades security."""

    multipart: bool = False
    presigned_put: bool = False
    presigned_get: bool = False
    range_get: bool = True
    server_side_copy: bool = False
    checksum_algorithms: tuple[str, ...] = ()
    encryption_at_rest: str | None = None
    cors_management: bool = False
    versioning: bool = False
    lifecycle_rules: bool = False

    def as_dict(self) -> dict:
        return asdict(self)

    def without(self, names: set[str]) -> Capabilities:
        """A copy with the named capabilities switched off (config can only REMOVE capabilities)."""
        values = self.as_dict()
        for n in names:
            if n in values and isinstance(values[n], bool):
                values[n] = False
            elif n in values and n == "checksum_algorithms":
                values[n] = ()
        values["checksum_algorithms"] = tuple(values["checksum_algorithms"])
        return Capabilities(**values)


@dataclass(frozen=True)
class ObjectMeta:
    key: str
    size: int
    content_type: str | None = None
    etag: str | None = None  # opaque: for multipart objects it is NOT a digest of the bytes
    version_id: str | None = None
    checksum_sha256: str | None = None  # base64 as reported by the provider; None if unsupported
    last_modified: datetime | None = None
    request_id: str | None = None


@dataclass(frozen=True)
class PartInfo:
    part_number: int
    size: int
    etag: str


@dataclass(frozen=True)
class MultipartUpload:
    key: str
    upload_id: str
    initiated: datetime | None = None


@dataclass(frozen=True)
class ListPage:
    keys: list[ObjectMeta] = field(default_factory=list)
    next_token: str | None = None


@dataclass(frozen=True)
class DeleteResult:
    deleted: int  # objects/versions removed
    markers: int = 0  # delete markers removed


# ---- adapter protocols --------------------------------------------------------------------------
@runtime_checkable
class StorageAdapter(Protocol):
    """What every part of the app that already holds a key relies on (Phases 2-5)."""

    name: str

    def put_file(self, key: str, src: Path) -> None:
        """Move `src` into storage at `key`. Raises AlreadyExists (originals are immutable)."""

    def put_bytes(self, key: str, data: bytes, *, overwrite: bool = False) -> None: ...

    def open(self, key: str) -> BinaryIO: ...

    def read_bytes(self, key: str) -> bytes: ...

    def exists(self, key: str) -> bool: ...

    def delete(self, key: str) -> None: ...


class ObjectStore(StorageAdapter, Protocol):
    """The Phase 6 contract (everything a direct-to-storage upload and a lifecycle job needs)."""

    capabilities: Capabilities
    bucket: str | None

    def stat(self, key: str) -> ObjectMeta: ...

    def iter_chunks(
        self, key: str, *, start: int = 0, end: int | None = None, chunk: int = 1 << 20
    ): ...

    def put_stream(
        self,
        key: str,
        fileobj: BinaryIO,
        length: int,
        content_type: str,
        *,
        overwrite: bool = False,
        sha256_hex: str | None = None,
    ) -> ObjectMeta: ...

    def copy(self, src_key: str, dst_key: str) -> ObjectMeta: ...

    def list_objects(
        self, prefix: str, *, limit: int = 1000, token: str | None = None
    ) -> ListPage: ...

    def delete_all_versions(self, key: str) -> DeleteResult: ...

    # signed URLs (browser-facing); the authorization decision is made by the caller, per request
    def presign_get(self, key: str, ttl: int, *, filename: str | None = None) -> str: ...

    def presign_put(self, key: str, ttl: int, *, content_length: int, content_type: str) -> str: ...

    # multipart
    def create_multipart(self, key: str, content_type: str) -> str: ...

    def presign_part(
        self, key: str, upload_id: str, part_number: int, ttl: int, *, content_length: int
    ) -> str: ...

    def list_parts(self, key: str, upload_id: str) -> list[PartInfo]: ...

    def complete_multipart(self, key: str, upload_id: str, parts: list[PartInfo]) -> ObjectMeta: ...

    def abort_multipart(self, key: str, upload_id: str) -> None: ...

    def list_multipart_uploads(self, prefix: str) -> list[MultipartUpload]: ...
