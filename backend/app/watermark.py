"""Text watermark for guest-facing previews and web-size downloads.

The stamp is laid over a stored derivative at request time, so changing the text takes effect
immediately and nothing is baked into the files in storage. Originals are never stamped.
Stamped results are kept in a small in-memory cache (bounded by bytes) so a gallery page does
not re-encode the same files over and over.
"""

from __future__ import annotations

import hashlib
import io
import threading
from collections import OrderedDict

from PIL import Image, ImageDraw, ImageFont

from app.config import get_settings
from app.media import make_derivative
from app.models import MAX_WATERMARK_CHARS

# Characters the built-in font can draw: Latin letters with accents, digits, common punctuation
# and the symbols photographers actually use (© ® ™ – — quotes).
_EXTRA = set("©®™–—‘’“”•·")


def validate_text(raw: str) -> str:
    """Normalise watermark text or raise ValueError with a message safe to show the user."""
    text = " ".join(raw.split())  # collapse whitespace, no line breaks
    if not text:
        raise ValueError("Watermark text cannot be empty.")
    if len(text) > MAX_WATERMARK_CHARS:
        raise ValueError(f"Watermark text can be at most {MAX_WATERMARK_CHARS} characters.")
    for ch in text:
        if not (0x20 <= ord(ch) <= 0x24F or ch in _EXTRA):
            raise ValueError(
                "Use letters, digits and common punctuation. Other scripts can't be drawn yet."
            )
    return text


def _tile(text: str, font_px: int) -> Image.Image:
    font = ImageFont.load_default(size=font_px)
    left, top, right, bottom = font.getbbox(text)
    pad = max(4, font_px // 4)
    layer = Image.new("RGBA", (right - left + 2 * pad, bottom - top + 2 * pad), (0, 0, 0, 0))
    draw = ImageDraw.Draw(layer)
    at = (pad - left, pad - top)
    draw.text(
        (at[0] + 1, at[1] + 1), text, font=font, fill=(0, 0, 0, 110)
    )  # shadow: readable on white
    draw.text(at, text, font=font, fill=(255, 255, 255, 150))  # and on black
    return layer.rotate(28, expand=True, resample=Image.Resampling.BICUBIC)


def apply_watermark(jpeg: bytes, text: str, *, quality: int | None = None) -> bytes:
    """The picture with `text` repeated diagonally across it (JPEG in, JPEG out, profile kept)."""
    with Image.open(io.BytesIO(jpeg)) as im:
        icc = im.info.get("icc_profile")
        base = im.convert("RGBA")
    width, height = base.size
    tile = _tile(text, font_px=max(14, min(width, height) // 14))
    overlay = Image.new("RGBA", base.size, (0, 0, 0, 0))
    # rotated text leaves empty corners in its box, so boxes may overlap without the text colliding
    step_x, step_y = int(tile.width * 0.95), int(tile.height * 0.62)
    for row, y in enumerate(range(-tile.height // 2, height, step_y)):
        shift = (step_x // 2) if row % 2 else 0  # brick pattern: no clean gaps to crop through
        for x in range(-shift, width, step_x):
            overlay.alpha_composite(
                tile, dest=(max(x, 0), max(y, 0)), source=(max(-x, 0), max(-y, 0))
            )
    out = Image.alpha_composite(base, overlay).convert("RGB")
    if icc:
        out.info["icc_profile"] = icc
    settings = get_settings()
    thumbnail = max(width, height) <= settings.thumb_px
    return make_derivative(
        out,
        max(width, height),
        quality
        if quality is not None
        else settings.thumb_quality
        if thumbnail
        else settings.preview_quality,
        target_bytes=settings.thumb_target_bytes if thumbnail else settings.preview_target_bytes,
        min_quality=70 if thumbnail else 72,
    )


class _Cache:
    """Least-recently-used cache bounded by the total size of the stored bytes."""

    def __init__(self, max_bytes: int) -> None:
        self.max_bytes = max_bytes
        self._items: OrderedDict[str, bytes] = OrderedDict()
        self._size = 0
        self._lock = threading.Lock()

    def get(self, key: str) -> bytes | None:
        with self._lock:
            value = self._items.get(key)
            if value is not None:
                self._items.move_to_end(key)
            return value

    def put(self, key: str, value: bytes) -> None:
        if len(value) > self.max_bytes:
            return
        with self._lock:
            old = self._items.pop(key, None)
            if old is not None:
                self._size -= len(old)
            self._items[key] = value
            self._size += len(value)
            while self._size > self.max_bytes:
                _, dropped = self._items.popitem(last=False)
                self._size -= len(dropped)

    def clear(self) -> None:
        with self._lock:
            self._items.clear()
            self._size = 0


cache = _Cache(max_bytes=64 * 1024 * 1024)


def watermarked(object_sha256: str, jpeg_loader, text: str) -> bytes:
    """Stamped bytes for one stored derivative. `object_sha256` identifies the exact file, so a
    regenerated derivative (new hash) can never be served from a stale cache entry."""
    key = f"{object_sha256}:{hashlib.sha256(text.encode()).hexdigest()[:16]}"
    hit = cache.get(key)
    if hit is not None:
        return hit
    stamped = apply_watermark(jpeg_loader(), text)
    cache.put(key, stamped)
    return stamped
