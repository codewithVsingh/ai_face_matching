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


def make_derivative(im: Image.Image, max_side: int, quality: int = 85) -> bytes:
    """Downscaled JPEG rebuilt from pixels only: EXIF (GPS, camera serial, ...) is NOT carried over.
    The colour profile is kept so colours stay right."""
    out = im.convert("RGB")
    out.thumbnail((max_side, max_side), Image.Resampling.LANCZOS)
    buf = io.BytesIO()
    icc = im.info.get("icc_profile")
    save_kwargs = {"icc_profile": icc} if icc else {}
    out.save(buf, "JPEG", quality=quality, optimize=True, **save_kwargs)
    return buf.getvalue()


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
