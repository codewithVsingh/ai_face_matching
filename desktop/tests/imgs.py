"""Synthetic test images (no real photographs, no real faces)."""

from __future__ import annotations

import io
import random
from pathlib import Path

import numpy as np
from PIL import Image, ImageFilter


def textured(seed: int = 0, size=(640, 480)) -> Image.Image:
    """A detailed, sharp image: coloured blocks plus noise (unique per seed)."""
    rnd = np.random.default_rng(seed)
    base = rnd.integers(0, 256, (size[1] // 16 + 1, size[0] // 16 + 1, 3), dtype=np.uint8)
    img = Image.fromarray(base).resize(size, Image.Resampling.NEAREST)
    noise = rnd.integers(-30, 30, (size[1], size[0], 3))
    arr = np.clip(np.asarray(img).astype(int) + noise, 0, 255).astype(np.uint8)
    return Image.fromarray(arr)


def jpeg(seed: int = 0, size=(640, 480), quality: int = 90) -> bytes:
    buf = io.BytesIO()
    textured(seed, size).save(buf, "JPEG", quality=quality)
    return buf.getvalue()


def blurred(seed: int = 0, size=(640, 480), radius: float = 8.0) -> bytes:
    buf = io.BytesIO()
    textured(seed, size).filter(ImageFilter.GaussianBlur(radius)).save(buf, "JPEG", quality=90)
    return buf.getvalue()


def write(path: Path, data: bytes, mtime: float | None = None) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    if mtime is not None:
        import os

        os.utime(path, (mtime, mtime))
    return path


def fake_raw(preview: bytes, thumb: bytes | None = None, seed: int = 1) -> bytes:
    """Bytes shaped like a camera RAW: a TIFF-ish header, sensor-looking noise, a small thumbnail and
    a larger preview JPEG stored inside. (Not a real RAW; enough for the extraction code.)"""
    rnd = random.Random(seed)
    junk = lambda n: bytes(rnd.randrange(0, 0xF0) for _ in range(n))  # noqa: E731 - no 0xFF bytes
    return b"II*\x00\x08\x00\x00\x00" + junk(2000) + (thumb or b"") + junk(500) + preview + junk(3000)
