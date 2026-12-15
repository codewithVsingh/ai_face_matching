"""Small guards that keep one request or job from exhausting the machine (Phase 7)."""

from __future__ import annotations

import shutil
import tempfile

from app.config import get_settings


class ScratchSpaceLow(RuntimeError):
    """Not enough free disk in the scratch directory. Retryable: space may come back."""


def ensure_scratch_space(needed: int) -> None:
    """Raise ScratchSpaceLow unless `needed` bytes (plus the configured reserve) are free."""
    free = shutil.disk_usage(tempfile.gettempdir()).free
    if free - max(needed, 0) < get_settings().scratch_min_free_bytes:
        raise ScratchSpaceLow("scratch disk space is low")
