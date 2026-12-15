"""Provider registry: which adapter holds which stored object.

Every stored object records the provider id (and bucket) it was written to (`storage_object.backend`
/ `.bucket`). Reads ALWAYS go to that provider, whatever the current default is: changing the
default only changes where NEW objects are written. An unknown, disabled or unconfigured provider
fails closed (ProviderUnavailable); nothing ever falls back to another provider or bucket.
"""

from __future__ import annotations

from collections.abc import Iterable
from pathlib import Path
from typing import BinaryIO

from app.storage.base import ObjectStore, ProviderUnavailable, StorageAdapter, StorageError


class StorageRegistry:
    """Also usable wherever a plain StorageAdapter was accepted (Phases 2-5): the write methods and
    `name` act on the DEFAULT provider; code that reads an existing object must use `for_backend`."""

    def __init__(
        self,
        adapters: dict[str, ObjectStore],
        default: str,
        disabled: Iterable[str] = (),
    ) -> None:
        self._adapters = dict(adapters)
        self._disabled = set(disabled)
        if default not in self._adapters or default in self._disabled:
            raise ProviderUnavailable(f"default storage provider {default!r} is not available")
        self.default = default

    # ---- routing ----------------------------------------------------------------------------
    @property
    def providers(self) -> list[str]:
        return sorted(p for p in self._adapters if p not in self._disabled)

    def for_backend(self, backend: str, bucket: str | None = None) -> ObjectStore:
        adapter = self._adapters.get(backend)
        if adapter is None or backend in self._disabled:
            raise ProviderUnavailable(f"storage provider {backend!r} is not available")
        if bucket is not None and adapter.bucket is not None and adapter.bucket != bucket:
            # the provider id now points at another bucket: refuse rather than guess
            raise ProviderUnavailable(f"provider {backend!r} no longer serves bucket {bucket!r}")
        return adapter

    def for_object(self, obj) -> ObjectStore:
        return self.for_backend(obj.backend, getattr(obj, "bucket", None))

    @property
    def default_adapter(self) -> ObjectStore:
        return self.for_backend(self.default)

    # ---- StorageAdapter surface: writes of NEW objects go to the default provider ------------
    @property
    def name(self) -> str:
        return self.default

    @property
    def bucket(self) -> str | None:
        return self.default_adapter.bucket

    def put_file(self, key: str, src: Path) -> None:
        self.default_adapter.put_file(key, src)

    def put_bytes(self, key: str, data: bytes, *, overwrite: bool = False) -> None:
        self.default_adapter.put_bytes(key, data, overwrite=overwrite)

    def open(self, key: str) -> BinaryIO:
        return self.default_adapter.open(key)

    def read_bytes(self, key: str) -> bytes:
        return self.default_adapter.read_bytes(key)

    def exists(self, key: str) -> bool:
        return self.default_adapter.exists(key)

    def delete(self, key: str) -> None:
        self.default_adapter.delete(key)


def resolve(storage: StorageAdapter | StorageRegistry, backend: str, bucket: str | None = None):
    """The adapter that holds objects recorded as `backend`.

    Accepts a registry (production) or one bare adapter (unit tests): a bare adapter serves only the
    backend name it was built for and refuses every other one, so a stray row cannot be read from
    the wrong place."""
    if isinstance(storage, StorageRegistry):
        return storage.for_backend(backend, bucket)
    if getattr(storage, "name", None) == backend:
        return storage
    raise ProviderUnavailable(f"storage provider {backend!r} is not available")


def resolve_obj(storage, obj):
    return resolve(storage, obj.backend, getattr(obj, "bucket", None))


__all__ = ["StorageError", "StorageRegistry", "resolve", "resolve_obj"]
