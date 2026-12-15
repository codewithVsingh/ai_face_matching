"""Media helpers: type sniffing, privacy-safe derivatives, capture time."""

from __future__ import annotations

import io
from datetime import datetime

from PIL import Image


def sniff_image_type(head: bytes) -> str | None:
    """Content type from magic bytes (never trust the filename or client Content-Type)."""
    if head.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if head.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return "image/webp"
    return None


def make_derivative(
    im: Image.Image,
    max_side: int,
    quality: int = 85,
    *,
    target_bytes: int | None = None,
    min_quality: int = 70,
) -> bytes:
    """Downscaled JPEG rebuilt from pixels only: EXIF (GPS, camera serial, ...) is NOT carried over.
    The colour profile is kept so colours stay right. Progressive JPEGs use a soft byte
    budget: lower quality in bounded steps, never below the quality floor just to hit
    an arbitrary size. Detailed photos/large colour profiles may exceed that target.
    The source image and the immutable uploaded original are not modified.
    """
    if max_side < 1 or not 1 <= quality <= 95 or not 1 <= min_quality <= 95:
        raise ValueError("Invalid derivative dimensions or quality")
    if target_bytes is not None and target_bytes < 1:
        raise ValueError("Derivative target must be positive")
    out = im.convert("RGB")
    out.thumbnail((max_side, max_side), Image.Resampling.LANCZOS)
    icc = im.info.get("icc_profile")
    save_kwargs = {"icc_profile": icc} if icc else {}
    floor = min(quality, min_quality)
    qualities = list(range(quality, floor - 1, -6))
    if qualities[-1] != floor:
        qualities.append(floor)
    for candidate in qualities:
        buf = io.BytesIO()
        out.save(buf, "JPEG", quality=candidate, optimize=True, progressive=True, **save_kwargs)
        result = buf.getvalue()
        if target_bytes is None or len(result) <= target_bytes:
            return result
    return result


def read_capture_time(data: bytes) -> datetime | None:
    """EXIF DateTimeOriginal (camera local time, no timezone), or None."""
    try:
        with Image.open(io.BytesIO(data)) as im:
            exif = im.getexif()
            raw = exif.get_ifd(0x8769).get(0x9003) or exif.get(
                0x0132
            )  # DateTimeOriginal / DateTime
        if not raw:
            return None
        return datetime.strptime(str(raw).strip(), "%Y:%m:%d %H:%M:%S")
    except Exception:  # noqa: BLE001 - metadata in arbitrary files must never crash processing
        return None
