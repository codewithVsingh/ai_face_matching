"""Local-disk provider ("local"): the Phase 2-5 default and the legacy migration source.

It cannot sign URLs or do multipart uploads (UnsupportedCapability), so direct-to-storage uploads
are only offered when the default provider is an S3-compatible one; the bounded proxy upload keeps
working here.
"""

from __future__ import annotations

import os
import shutil
import tempfile
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path
from typing import BinaryIO

from app.storage.base import (
    AlreadyExists,
    Capabilities,
    DeleteResult,
    ListPage,
    MultipartUpload,
    ObjectMeta,
    ObjectNotFound,
    PartInfo,
    StorageError,
    UnsupportedCapability,
    is_valid_key,
)


class LocalDiskStorage:
    name = "local"
    bucket = None
    capabilities = Capabilities(range_get=True, server_side_copy=True)

    def __init__(self, root: Path, name: str = "local") -> None:
        self.name = name
        self.root = Path(root).resolve()
        self.root.mkdir(parents=True, exist_ok=True)
        self.tmp_dir = self.root / ".tmp"
        self.tmp_dir.mkdir(exist_ok=True)

    def _path(self, key: str) -> Path:
        # strict allow-list first, then a resolved-path check as defence in depth
        if not is_valid_key(key):
            raise StorageError(f"invalid storage key: {key!r}")
        path = (self.root / key).resolve()
        if self.root not in path.parents:
            raise StorageError("key escapes storage root")
        return path

    # ---- legacy adapter surface -------------------------------------------------------------
    def put_file(self, key: str, src: Path) -> None:
        dest = self._path(key)
        dest.parent.mkdir(parents=True, exist_ok=True)
        if dest.exists():
            raise AlreadyExists(key)
        try:
            os.replace(src, dest)  # same filesystem: atomic rename
        except OSError:
            # different filesystem (e.g. system temp dir -> storage volume): copy, then rename
            fd, part_name = tempfile.mkstemp(dir=self.tmp_dir, suffix=".part")
            os.close(fd)
            try:
                shutil.copyfile(src, part_name)
                os.replace(part_name, dest)
            finally:
                Path(part_name).unlink(missing_ok=True)
            Path(src).unlink(missing_ok=True)

    def put_bytes(self, key: str, data: bytes, *, overwrite: bool = False) -> None:
        dest = self._path(key)
        dest.parent.mkdir(parents=True, exist_ok=True)
        if dest.exists() and not overwrite:
            raise AlreadyExists(key)
        fd, tmp_name = tempfile.mkstemp(dir=self.tmp_dir, suffix=".part")
        try:
            with os.fdopen(fd, "wb") as f:
                f.write(data)
            os.replace(tmp_name, dest)  # atomic: readers never see a half-written file
        finally:
            Path(tmp_name).unlink(missing_ok=True)

    def open(self, key: str) -> BinaryIO:
        try:
            return self._path(key).open("rb")
        except FileNotFoundError as exc:
            raise ObjectNotFound(key) from exc

    def read_bytes(self, key: str) -> bytes:
        try:
            return self._path(key).read_bytes()
        except FileNotFoundError as exc:
            raise ObjectNotFound(key) from exc

    def exists(self, key: str) -> bool:
        return self._path(key).exists()

    def delete(self, key: str) -> None:
        self._path(key).unlink(missing_ok=True)

    # ---- Phase 6 surface (what the filesystem can honestly do) -------------------------------
    def stat(self, key: str) -> ObjectMeta:
        p = self._path(key)
        try:
            st = p.stat()
        except FileNotFoundError as exc:
            raise ObjectNotFound(key) from exc
        return ObjectMeta(
            key=key, size=st.st_size, last_modified=datetime.fromtimestamp(st.st_mtime, UTC)
        )

    def iter_chunks(
        self, key: str, *, start: int = 0, end: int | None = None, chunk: int = 1 << 20
    ) -> Iterator[bytes]:
        with self.open(key) as f:
            f.seek(start)
            remaining = None if end is None else end - start + 1
            while remaining is None or remaining > 0:
                data = f.read(chunk if remaining is None else min(chunk, remaining))
                if not data:
                    return
                if remaining is not None:
                    remaining -= len(data)
                yield data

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
        dest = self._path(key)
        dest.parent.mkdir(parents=True, exist_ok=True)
        if dest.exists() and not overwrite:
            raise AlreadyExists(key)
        fd, tmp_name = tempfile.mkstemp(dir=self.tmp_dir, suffix=".part")
        try:
            with os.fdopen(fd, "wb") as out:
                shutil.copyfileobj(fileobj, out, 1 << 20)
            os.replace(tmp_name, dest)
        finally:
            Path(tmp_name).unlink(missing_ok=True)
        return self.stat(key)

    def copy(self, src_key: str, dst_key: str) -> ObjectMeta:
        src, dst = self._path(src_key), self._path(dst_key)
        if not src.exists():
            raise ObjectNotFound(src_key)
        if dst.exists():
            raise AlreadyExists(dst_key)
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src, dst)
        return self.stat(dst_key)

    def list_objects(self, prefix: str, *, limit: int = 1000, token: str | None = None) -> ListPage:
        base = self.root
        found = sorted(
            p.relative_to(base).as_posix()
            for p in base.rglob("*")
            if p.is_file()
            and ".tmp" not in p.relative_to(base).parts
            and p.relative_to(base).as_posix().startswith(prefix)
        )
        if token:
            found = [k for k in found if k > token]
        page, rest = found[:limit], found[limit:]
        metas = [self.stat(k) for k in page if is_valid_key(k)]
        return ListPage(keys=metas, next_token=page[-1] if rest else None)

    def delete_all_versions(self, key: str) -> DeleteResult:
        existed = self._path(key).exists()
        self.delete(key)
        return DeleteResult(deleted=1 if existed else 0)

    def _no(self, what: str):
        raise UnsupportedCapability(f"{what} is not available on the local-disk provider")

    def presign_get(self, key: str, ttl: int, *, filename: str | None = None) -> str:
        return self._no("signed URLs")

    def presign_put(self, key: str, ttl: int, *, content_length: int, content_type: str) -> str:
        return self._no("signed URLs")

    def create_multipart(self, key: str, content_type: str) -> str:
        return self._no("multipart upload")

    def presign_part(
        self, key: str, upload_id: str, part_number: int, ttl: int, *, content_length: int
    ) -> str:
        return self._no("multipart upload")

    def list_parts(self, key: str, upload_id: str) -> list[PartInfo]:
        return self._no("multipart upload")

    def complete_multipart(self, key: str, upload_id: str, parts: list[PartInfo]) -> ObjectMeta:
        return self._no("multipart upload")

    def abort_multipart(self, key: str, upload_id: str) -> None:
        return self._no("multipart upload")

    def list_multipart_uploads(self, prefix: str) -> list[MultipartUpload]:
        return []
