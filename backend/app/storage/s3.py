"""One S3-API adapter for every S3-compatible provider (local store, IDrive e2, Backblaze B2).

Provider differences live in configuration (endpoint, region, addressing style, capabilities), not
in three copies of this code. The SDK is boto3; its "standard" retry mode already retries throttling
and transient failures with exponential backoff and jitter, and only for requests that are safe to
repeat; errors that survive that are normalised here into the contract's error classes.

Signed URLs are generated with the endpoint the BROWSER will call (`public_endpoint`), and are
never rewritten afterwards: the host is part of the signature.

Integrity: newer SDKs add a default CRC checksum to every upload which several S3-compatible
providers reject. We therefore use the SDK's "when_required" mode and do the integrity work
ourselves: the server computes SHA-256 of the verified bytes (see app.uploads) and, where the
provider supports it, sends/reads the SHA-256 checksum header.
"""

from __future__ import annotations

import base64
import logging
import re
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any, BinaryIO

import boto3
from boto3.s3.transfer import TransferConfig
from botocore.config import Config
from botocore.exceptions import (
    BotoCoreError,
    ConnectTimeoutError,
    EndpointConnectionError,
    ReadTimeoutError,
)
from botocore.exceptions import ClientError as BotoClientError

from app import profiling
from app.storage.base import (
    AccessDenied,
    AlreadyExists,
    Capabilities,
    ChecksumMismatch,
    Conflict,
    DeleteResult,
    ListPage,
    MultipartUpload,
    ObjectMeta,
    ObjectNotFound,
    PartInfo,
    PermanentStorageError,
    QuotaExceeded,
    StorageError,
    StorageTimeout,
    Throttled,
    TransientStorageError,
    UnsupportedCapability,
    is_valid_key,
)

log = logging.getLogger("afm.storage.s3")
_SAFE_REQUEST_ID = re.compile(r"[^A-Za-z0-9_.:\-]")
_SINGLE_PUT_MAX = 64 * 1024 * 1024
_COPY_SINGLE_MAX = 4 * 1024**3  # copy_object is limited to 5 GiB; stay well under


@dataclass(frozen=True)
class S3Config:
    provider_id: str
    endpoint: str
    region: str
    bucket: str
    access_key_id: str
    secret_access_key: str = ""
    public_endpoint: str | None = None  # what the browser calls; defaults to `endpoint`
    addressing: str = "path"  # "path" | "virtual"
    timeout_seconds: int = 30
    max_attempts: int = 4
    # Backblaze B2 keeps every upload as a version even when the S3 versioning API says nothing:
    # a plain delete only hides the object, so deletion must always enumerate versions.
    always_versioned: bool = False

    def __repr__(self) -> str:  # never print credentials
        return f"S3Config({self.provider_id}, {self.endpoint}, bucket={self.bucket})"


def _sanitize_request_id(value: Any) -> str | None:
    if not value:
        return None
    return _SAFE_REQUEST_ID.sub("", str(value))[:64] or None


def translate_error(exc: Exception) -> StorageError:
    """Map an SDK exception onto the contract's error classes (no provider detail leaks out)."""
    if isinstance(exc, StorageError):
        return exc
    if isinstance(exc, ReadTimeoutError | ConnectTimeoutError):
        return StorageTimeout("storage request timed out")
    if isinstance(exc, EndpointConnectionError):
        return TransientStorageError("storage endpoint unreachable")
    if isinstance(exc, BotoClientError):
        err = exc.response.get("Error", {})
        meta = exc.response.get("ResponseMetadata", {})
        code = str(err.get("Code", ""))
        status = int(meta.get("HTTPStatusCode", 0) or 0)
        rid = _sanitize_request_id(meta.get("RequestId"))
        if code in {"NoSuchKey", "NoSuchUpload", "NotFound", "NoSuchBucket"} or status == 404:
            return ObjectNotFound(code or "not found", request_id=rid)
        if code in {
            "AccessDenied",
            "InvalidAccessKeyId",
            "SignatureDoesNotMatch",
            "AllAccessDisabled",
        } or status in (401, 403):
            return AccessDenied(code or "access denied", request_id=rid)
        if code in {
            "SlowDown",
            "Throttling",
            "ThrottlingException",
            "RequestLimitExceeded",
            "TooManyRequests",
        } or status in (429,):
            return Throttled(code or "throttled", request_id=rid)
        if code in {"RequestTimeout", "RequestTimeTooSkewed"} or status in (408, 504):
            return StorageTimeout(code or "timeout", request_id=rid)
        if code in {
            "BadDigest",
            "InvalidDigest",
            "XAmzContentSHA256Mismatch",
            "XAmzContentChecksumMismatch",
            "InvalidChecksum",
        }:
            return ChecksumMismatch(code, request_id=rid)
        if code in {"EntityTooLarge", "QuotaExceeded", "StorageLimitExceeded", "TooManyBuckets"}:
            return QuotaExceeded(code, request_id=rid)
        if code in {
            "PreconditionFailed",
            "ConditionalRequestConflict",
            "OperationAborted",
            "BucketAlreadyOwnedByYou",
        } or status in (409, 412):
            return Conflict(code or "conflict", request_id=rid)
        if (
            code
            in {"NotImplemented", "MethodNotAllowed", "XNotImplemented", "UnsupportedOperation"}
            or status == 501
        ):
            return UnsupportedCapability(code or "not implemented", request_id=rid)
        if status >= 500:
            return TransientStorageError(code or f"server error {status}", request_id=rid)
        return PermanentStorageError(code or f"error {status}", request_id=rid)
    if isinstance(exc, BotoCoreError):
        return TransientStorageError(type(exc).__name__)
    return PermanentStorageError(type(exc).__name__)


def _etag(value: str | None) -> str | None:
    return value.strip('"') if value else None


def _guard(fn):
    def wrapper(self, *a, **kw):
        try:
            return fn(self, *a, **kw)
        except StorageError:
            raise
        except Exception as exc:
            raise translate_error(exc) from exc

    wrapper.__name__ = fn.__name__
    wrapper.__doc__ = fn.__doc__
    return wrapper


class S3Storage:
    def __init__(self, cfg: S3Config, capabilities: Capabilities) -> None:
        self.cfg = cfg
        self.name = cfg.provider_id
        self.bucket = cfg.bucket
        self.capabilities = capabilities
        sdk = Config(
            signature_version="s3v4",
            s3={"addressing_style": cfg.addressing},
            retries={"mode": "standard", "max_attempts": cfg.max_attempts},
            connect_timeout=min(10, cfg.timeout_seconds),
            read_timeout=cfg.timeout_seconds,
            request_checksum_calculation="when_required",
            response_checksum_validation="when_required",
            user_agent_extra="afm-storage/1",
        )

        def client(endpoint: str):
            return boto3.client(
                "s3",
                endpoint_url=endpoint,
                region_name=cfg.region,
                aws_access_key_id=cfg.access_key_id,
                aws_secret_access_key=cfg.secret_access_key,
                config=sdk,
            )

        self._c = client(cfg.endpoint)
        profiling.hook_s3_client(self._c)  # no-op unless AFM_PROFILE=1
        # a signed URL is valid only for the exact host the browser calls, so sign with that host
        self._signer = (
            client(cfg.public_endpoint)
            if cfg.public_endpoint and cfg.public_endpoint != cfg.endpoint
            else self._c
        )
        self._versioning: str | None = None

    # ---- helpers ----------------------------------------------------------------------------
    def _check(self, key: str) -> str:
        if not is_valid_key(key):
            raise PermanentStorageError(f"invalid storage key: {key!r}")
        return key

    def _need(self, flag: str, what: str) -> None:
        if not getattr(self.capabilities, flag):
            raise UnsupportedCapability(f"{what} is not enabled for provider {self.name}")

    # ---- legacy adapter surface (Phases 2-5 call sites) -------------------------------------
    @_guard
    def exists(self, key: str) -> bool:
        try:
            self._c.head_object(Bucket=self.bucket, Key=self._check(key))
            return True
        except BotoClientError as exc:
            if isinstance(translate_error(exc), ObjectNotFound):
                return False
            raise

    @_guard
    def put_file(self, key: str, src: Path) -> None:
        self._check(key)
        if self.exists(key):
            raise AlreadyExists(key)
        if profiling.ENABLED:  # s3transfer sends from its own threads: count here instead
            profiling.count("s3_requests")
            profiling.count("s3_PutObject")
            profiling.count("s3_bytes_out", Path(src).stat().st_size)
        self._c.upload_file(
            str(src),
            self.bucket,
            key,
            Config=TransferConfig(multipart_threshold=_SINGLE_PUT_MAX, max_concurrency=2),
        )
        Path(src).unlink(missing_ok=True)  # "move" semantics, like the local provider

    @_guard
    def put_bytes(self, key: str, data: bytes, *, overwrite: bool = False) -> None:
        self._check(key)
        if not overwrite and self.exists(key):
            raise AlreadyExists(key)
        self._c.put_object(Bucket=self.bucket, Key=key, Body=data)

    @_guard
    def open(self, key: str) -> BinaryIO:
        return self._c.get_object(Bucket=self.bucket, Key=self._check(key))["Body"]

    @_guard
    def read_bytes(self, key: str) -> bytes:
        body = self._c.get_object(Bucket=self.bucket, Key=self._check(key))["Body"]
        try:
            return body.read()
        finally:
            body.close()

    @_guard
    def delete(self, key: str) -> None:
        self.delete_all_versions(key)

    # ---- Phase 6 contract -------------------------------------------------------------------
    def _meta(self, key: str, head: dict) -> ObjectMeta:
        return ObjectMeta(
            key=key,
            size=int(head.get("ContentLength", 0)),
            content_type=head.get("ContentType"),
            etag=_etag(head.get("ETag")),
            version_id=head.get("VersionId"),
            checksum_sha256=head.get("ChecksumSHA256"),
            last_modified=head.get("LastModified"),
            request_id=_sanitize_request_id(head.get("ResponseMetadata", {}).get("RequestId")),
        )

    @_guard
    def stat(self, key: str) -> ObjectMeta:
        extra: dict[str, Any] = {}
        if "sha256" in self.capabilities.checksum_algorithms:
            extra["ChecksumMode"] = "ENABLED"
        head = self._c.head_object(Bucket=self.bucket, Key=self._check(key), **extra)
        return self._meta(key, head)

    def iter_chunks(
        self, key: str, *, start: int = 0, end: int | None = None, chunk: int = 1 << 20
    ) -> Iterator[bytes]:
        """Stream an object. The request is made now (so a missing object fails at once, as a
        normalised error); errors that happen mid-stream are normalised too."""
        extra: dict[str, Any] = {}
        if start or end is not None:
            self._need("range_get", "ranged read")
            extra["Range"] = f"bytes={start}-{'' if end is None else end}"
        try:
            body = self._c.get_object(Bucket=self.bucket, Key=self._check(key), **extra)["Body"]
        except StorageError:
            raise
        except Exception as exc:
            raise translate_error(exc) from exc

        def gen() -> Iterator[bytes]:
            try:
                yield from body.iter_chunks(chunk)
            except Exception as exc:
                raise translate_error(exc) from exc
            finally:
                body.close()

        return gen()

    @_guard
    def put_stream(
        self,
        key: str,
        fileobj: BinaryIO,
        length: int,
        content_type: str,
        *,
        overwrite: bool = False,
        sha256_hex: str | None = None,
    ) -> ObjectMeta:
        """Upload `length` bytes. With `sha256_hex` and a provider that supports the SHA-256
        checksum header, the PROVIDER verifies the digest while storing (a mismatch is refused)."""
        self._check(key)
        if not overwrite and self.exists(key):
            raise AlreadyExists(key)
        if length <= _SINGLE_PUT_MAX:
            extra: dict[str, Any] = {}
            if sha256_hex and "sha256" in self.capabilities.checksum_algorithms:
                extra["ChecksumSHA256"] = sha256_b64(sha256_hex)
            self._c.put_object(
                Bucket=self.bucket,
                Key=key,
                Body=fileobj,
                ContentLength=length,
                ContentType=content_type,
                **extra,
            )
        else:
            self._c.upload_fileobj(
                fileobj,
                self.bucket,
                key,
                ExtraArgs={"ContentType": content_type},
                Config=TransferConfig(multipart_threshold=_SINGLE_PUT_MAX, max_concurrency=2),
            )
        return self.stat(key)

    @_guard
    def copy(self, src_key: str, dst_key: str) -> ObjectMeta:
        self._need("server_side_copy", "server-side copy")
        self._check(src_key), self._check(dst_key)
        if self.exists(dst_key):
            raise AlreadyExists(dst_key)
        src = self.stat(src_key)
        source = {"Bucket": self.bucket, "Key": src_key}
        if src.size <= _COPY_SINGLE_MAX:
            self._c.copy_object(
                Bucket=self.bucket, Key=dst_key, CopySource=source, MetadataDirective="COPY"
            )
        else:
            self._c.copy(source, self.bucket, dst_key)
        return self.stat(dst_key)

    @_guard
    def list_objects(self, prefix: str, *, limit: int = 1000, token: str | None = None) -> ListPage:
        args: dict[str, Any] = {
            "Bucket": self.bucket,
            "Prefix": prefix,
            "MaxKeys": min(limit, 1000),
        }
        if token:
            args["ContinuationToken"] = token
        res = self._c.list_objects_v2(**args)
        metas = [
            ObjectMeta(
                key=o["Key"],
                size=int(o["Size"]),
                etag=_etag(o.get("ETag")),
                last_modified=o.get("LastModified"),
            )
            for o in res.get("Contents", [])
        ]
        return ListPage(keys=metas, next_token=res.get("NextContinuationToken"))

    def _versioning_status(self) -> str | None:
        if self.cfg.always_versioned:
            return "Enabled"
        if self._versioning is None:
            try:
                self._versioning = self._c.get_bucket_versioning(Bucket=self.bucket).get(
                    "Status", ""
                )
            except BotoClientError:
                self._versioning = ""  # provider without the API: treat as unversioned
        return self._versioning or None

    @_guard
    def delete_all_versions(self, key: str) -> DeleteResult:
        """Remove the object AND every old version / delete marker. A delete marker alone does not
        erase old versions, so on a versioned bucket we enumerate and delete them all."""
        self._check(key)
        if not self._versioning_status():
            existed = self.exists(key)
            self._c.delete_object(Bucket=self.bucket, Key=key)
            return DeleteResult(deleted=1 if existed else 0)
        deleted = markers = 0
        key_marker = vid_marker = None
        while True:
            args: dict[str, Any] = {"Bucket": self.bucket, "Prefix": key}
            if key_marker:
                args["KeyMarker"], args["VersionIdMarker"] = key_marker, vid_marker
            res = self._c.list_object_versions(**args)
            targets = [
                {"Key": v["Key"], "VersionId": v["VersionId"]}
                for v in (*res.get("Versions", []), *res.get("DeleteMarkers", []))
                if v["Key"] == key
            ]
            markers += sum(1 for v in res.get("DeleteMarkers", []) if v["Key"] == key)
            deleted += sum(1 for v in res.get("Versions", []) if v["Key"] == key)
            if targets:
                self._c.delete_objects(
                    Bucket=self.bucket, Delete={"Objects": targets, "Quiet": True}
                )
            if not res.get("IsTruncated"):
                break
            key_marker, vid_marker = res.get("NextKeyMarker"), res.get("NextVersionIdMarker")
        return DeleteResult(deleted=deleted, markers=markers)

    # ---- signed URLs ------------------------------------------------------------------------
    @_guard
    def presign_get(self, key: str, ttl: int, *, filename: str | None = None) -> str:
        self._need("presigned_get", "signed download URLs")
        params: dict[str, Any] = {"Bucket": self.bucket, "Key": self._check(key)}
        if filename:
            safe = filename.replace('"', "").replace("\\", "")[:200]
            params["ResponseContentDisposition"] = (
                f'attachment; filename="{safe.encode("ascii", "replace").decode()}"'
            )
        return self._signer.generate_presigned_url("get_object", Params=params, ExpiresIn=ttl)

    @_guard
    def presign_put(self, key: str, ttl: int, *, content_length: int, content_type: str) -> str:
        """Length and type are part of the signature: a PUT with other values is refused (proved
        by the contract tests for providers that were live-tested)."""
        self._need("presigned_put", "signed upload URLs")
        return self._signer.generate_presigned_url(
            "put_object",
            Params={
                "Bucket": self.bucket,
                "Key": self._check(key),
                "ContentLength": content_length,
                "ContentType": content_type,
            },
            ExpiresIn=ttl,
        )

    # ---- multipart --------------------------------------------------------------------------
    @_guard
    def create_multipart(self, key: str, content_type: str) -> str:
        self._need("multipart", "multipart upload")
        res = self._c.create_multipart_upload(
            Bucket=self.bucket, Key=self._check(key), ContentType=content_type
        )
        return res["UploadId"]

    @_guard
    def presign_part(
        self, key: str, upload_id: str, part_number: int, ttl: int, *, content_length: int
    ) -> str:
        self._need("multipart", "multipart upload")
        if not 1 <= part_number <= 10_000:
            raise PermanentStorageError("part number out of range")
        return self._signer.generate_presigned_url(
            "upload_part",
            Params={
                "Bucket": self.bucket,
                "Key": self._check(key),
                "UploadId": upload_id,
                "PartNumber": part_number,
                "ContentLength": content_length,
            },
            ExpiresIn=ttl,
        )

    @_guard
    def list_parts(self, key: str, upload_id: str) -> list[PartInfo]:
        self._need("multipart", "multipart upload")
        parts: list[PartInfo] = []
        marker = 0
        while True:
            res = self._c.list_parts(
                Bucket=self.bucket,
                Key=self._check(key),
                UploadId=upload_id,
                PartNumberMarker=marker,
                MaxParts=1000,
            )
            parts += [
                PartInfo(int(p["PartNumber"]), int(p["Size"]), _etag(p["ETag"]) or "")
                for p in res.get("Parts", [])
            ]
            if not res.get("IsTruncated"):
                return parts
            marker = int(res["NextPartNumberMarker"])

    @_guard
    def complete_multipart(self, key: str, upload_id: str, parts: list[PartInfo]) -> ObjectMeta:
        self._need("multipart", "multipart upload")
        ordered = sorted(parts, key=lambda p: p.part_number)
        self._c.complete_multipart_upload(
            Bucket=self.bucket,
            Key=self._check(key),
            UploadId=upload_id,
            MultipartUpload={
                "Parts": [{"PartNumber": p.part_number, "ETag": f'"{p.etag}"'} for p in ordered]
            },
        )
        # an HTTP 200 is not proof: the completion body can carry an error, so look at the object
        return self.stat(key)

    @_guard
    def abort_multipart(self, key: str, upload_id: str) -> None:
        self._need("multipart", "multipart upload")
        try:
            self._c.abort_multipart_upload(
                Bucket=self.bucket, Key=self._check(key), UploadId=upload_id
            )
        except BotoClientError as exc:
            if not isinstance(translate_error(exc), ObjectNotFound):
                raise  # an already-gone upload is the goal state, not an error

    @_guard
    def list_multipart_uploads(self, prefix: str) -> list[MultipartUpload]:
        self._need("multipart", "multipart upload")
        out: list[MultipartUpload] = []
        key_marker = upload_marker = None
        while True:
            # No server-side Prefix: the local store only honours a prefix equal to the whole key
            # (found by the contract suite), so we page through everything and filter here. The
            # filter is also what keeps a cleanup inside the managed namespace.
            args: dict[str, Any] = {"Bucket": self.bucket, "MaxUploads": 1000}
            if key_marker:
                args["KeyMarker"], args["UploadIdMarker"] = key_marker, upload_marker
            res = self._c.list_multipart_uploads(**args)
            out += [
                MultipartUpload(u["Key"], u["UploadId"], u.get("Initiated"))
                for u in res.get("Uploads", [])
                if u["Key"].startswith(prefix)
            ]
            if not res.get("IsTruncated"):
                return out
            key_marker, upload_marker = res.get("NextKeyMarker"), res.get("NextUploadIdMarker")

    # ---- admin / probes (never called from request handlers) ---------------------------------
    @_guard
    def probe(self) -> dict[str, Any]:
        """Cheap reachability + configuration facts for the setup/certification scripts."""
        self._c.head_bucket(Bucket=self.bucket)
        return {"reachable": True, "versioning": self._versioning_status() or "off"}


def sha256_b64(hex_digest: str) -> str:
    return base64.b64encode(bytes.fromhex(hex_digest)).decode()


__all__ = ["S3Config", "S3Storage", "sha256_b64", "translate_error"]
