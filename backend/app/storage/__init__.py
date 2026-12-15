from functools import lru_cache

from app.storage.base import StorageAdapter
from app.storage.providers import build_registry
from app.storage.registry import StorageRegistry, resolve, resolve_obj


@lru_cache
def _registry() -> StorageRegistry:
    return build_registry()


def get_storage() -> StorageAdapter:
    """FastAPI dependency (overridden in tests). A registry: reads route by each object's provider."""
    return _registry()


__all__ = ["StorageRegistry", "build_registry", "get_storage", "resolve", "resolve_obj"]
