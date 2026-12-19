"""Text and logo overlay for guest-facing previews and web-size downloads.

The stamp is laid over a stored derivative at request time, so changing the text, its position or the
logo takes effect immediately and nothing is baked into the files in storage. Originals are never
stamped. Stamped results are kept in a small in-memory cache (bounded by bytes) so a gallery page does
not re-encode the same files over and over; the cache key includes the WHOLE overlay (text, position,
strength and the logo's own hash), so a change can never be answered with a stale stamp.

Phase 18: a `Spec` describes a stamp. The plain-text spec with the default values draws exactly what
the platform always drew (tiled, same strength), byte for byte.
"""

from __future__ import annotations

import hashlib
import io
import threading
from collections import OrderedDict
from dataclasses import dataclass

from PIL import Image, ImageDraw, ImageFont

from app import typeset
from app.config import get_settings
from app.media import make_derivative
from app.models import MAX_WATERMARK_CHARS

# Characters the built-in font can draw: Latin letters with accents, digits, common punctuation
# and the symbols photographers actually use (© ® ™ – — quotes).
_EXTRA = set("©®™–—‘’“”•·₹")  # ₹ and Devanagari are drawn by `app.typeset`


def validate_text(raw: str) -> str:
    """Normalise watermark text or raise ValueError with a message safe to show the user."""
    text = " ".join(raw.split())  # collapse whitespace, no line breaks
    if not text:
        raise ValueError("Watermark text cannot be empty.")
    if len(text) > MAX_WATERMARK_CHARS:
        raise ValueError(f"Watermark text can be at most {MAX_WATERMARK_CHARS} characters.")
    for ch in text:
        if not (0x20 <= ord(ch) <= 0x24F or ch in _EXTRA or typeset.is_deva(ch)):
            raise ValueError(
                "Use letters (Latin or Devanagari), digits and common punctuation. Other scripts can't be drawn yet."
            )
    return text


# Phase 18: how strong the text is when nobody chose (150 of 255, as always) and its other settings
DEFAULT_TEXT_OPACITY = 59  # percent; 59 % of 255 = 150
# Phase 26: any of the nine grid spots, tiled across the picture, or a soft band along the bottom edge
TEXT_POSITIONS = (
    "tiled",
    "center",
    "top_left",
    "top_center",
    "top_right",
    "middle_left",
    "middle_right",
    "bottom_left",
    "bottom_center",
    "bottom_right",
    "band",
)
LOGO_POSITIONS = (
    "top_left",
    "top_center",
    "top_right",
    "middle_left",
    "center",
    "middle_right",
    "bottom_left",
    "bottom_center",
    "bottom_right",
)


@dataclass(frozen=True)
class Spec:
    """Everything that decides what the stamp looks like. `text` may be empty when only a logo is used."""

    text: str | None = None
    text_position: str = "tiled"
    text_opacity: int = DEFAULT_TEXT_OPACITY
    logo: bytes | None = None  # PNG, already re-encoded by the sponsor / workspace logo pipeline
    logo_sha256: str | None = None
    logo_position: str = "bottom_right"
    logo_opacity: int = 85
    logo_scale: int = 18
    padding: int | None = None  # % of the shorter side kept free at the edge; None = automatic

    def key(self) -> str:
        """A short fingerprint of the whole overlay: part of the cache key."""
        raw = "|".join(
            str(x)
            for x in (
                self.text,
                self.text_position,
                self.text_opacity,
                self.logo_sha256 if self.logo else None,
                self.logo_position,
                self.logo_opacity,
                self.logo_scale,
                self.padding,
            )
        )
        return hashlib.sha256(raw.encode()).hexdigest()[:16]

    @property
    def active(self) -> bool:
        return bool(self.text) or bool(self.logo)


def _alpha(opacity: int) -> int:
    return max(0, min(255, round(opacity * 255 / 100)))


def _shaped_tile(text: str, font_px: int, alpha: int) -> Image.Image:
    """The same look as `_tile`'s text (white with a soft dark shadow), for text Pillow cannot lay out."""
    ink = typeset.mask(text, font_px)
    layer = Image.new("RGBA", (ink.width + 2, ink.height + 2), (0, 0, 0, 0))
    shadow = round(alpha * 110 / 150)
    shade = Image.new("RGBA", ink.size, (0, 0, 0, 0))
    shade.putalpha(ink.point(lambda v: v * shadow // 255))
    layer.alpha_composite(shade, dest=(1, 1))
    light = Image.new("RGBA", ink.size, (255, 255, 255, 0))
    light.putalpha(ink.point(lambda v: v * alpha // 255))
    layer.alpha_composite(light, dest=(0, 0))
    return layer


def _tile(text: str, font_px: int, alpha: int = 150, rotate: float | None = 28) -> Image.Image:
    if typeset.needs_shaping(text) or "₹" in text:
        layer = _shaped_tile(text, font_px, alpha)
        if rotate is None:
            return layer
        return layer.rotate(rotate, expand=True, resample=Image.Resampling.BICUBIC)
    font = ImageFont.load_default(size=font_px)
    left, top, right, bottom = font.getbbox(text)
    pad = max(4, font_px // 4)
    layer = Image.new("RGBA", (right - left + 2 * pad, bottom - top + 2 * pad), (0, 0, 0, 0))
    draw = ImageDraw.Draw(layer)
    at = (pad - left, pad - top)
    shadow = round(alpha * 110 / 150)  # the shadow keeps its old proportion to the text
    draw.text(
        (at[0] + 1, at[1] + 1), text, font=font, fill=(0, 0, 0, shadow)
    )  # shadow: readable on white
    draw.text(at, text, font=font, fill=(255, 255, 255, alpha))  # and on black
    if rotate is None:
        return layer
    return layer.rotate(rotate, expand=True, resample=Image.Resampling.BICUBIC)


def _anchor(position: str, size: tuple[int, int], tile: tuple[int, int], margin: int) -> tuple[int, int]:
    """Top-left corner of a `tile`-sized box placed at one of the nine grid spots."""
    (w, h), (tw, th) = size, tile
    col = "left" if position.endswith("left") else "right" if position.endswith("right") else "center"
    row = "top" if position.startswith("top") else "bottom" if position.startswith("bottom") else "middle"
    x = margin if col == "left" else w - tw - margin if col == "right" else (w - tw) // 2
    y = margin if row == "top" else h - th - margin if row == "bottom" else (h - th) // 2
    return max(0, x), max(0, y)


def _margin(spec: Spec, size: tuple[int, int], automatic: int) -> int:
    """The gap to the edge: the photographer's padding, else the automatic one every stamp had."""
    if spec.padding is None:
        return automatic
    return round(min(size) * spec.padding / 100)


def _paste(overlay: Image.Image, layer: Image.Image, at: tuple[int, int]) -> None:
    overlay.alpha_composite(layer, dest=at, source=(0, 0))


def _draw_band(overlay: Image.Image, spec: Spec) -> None:
    """A soft dark strip along the bottom edge with the text centred in it (readable on any photo)."""
    assert spec.text
    width, height = overlay.size
    strip = min(height, max(28, min(width, height) // 11))
    shade = round(_alpha(spec.text_opacity) * 0.7)
    ImageDraw.Draw(overlay).rectangle((0, height - strip, width, height), fill=(0, 0, 0, shade))
    tile = _tile(spec.text, font_px=max(12, strip * 55 // 100), alpha=235, rotate=None)
    room = max(1, width - 2 * max(6, strip // 3))
    if tile.width > room or tile.height > strip:  # never wider than the strip
        scale = min(room / tile.width, strip / tile.height)
        tile = tile.resize((max(1, int(tile.width * scale)), max(1, int(tile.height * scale))))
    _paste(overlay, tile, ((width - tile.width) // 2, height - strip + (strip - tile.height) // 2))


def _draw_text(overlay: Image.Image, spec: Spec) -> None:
    width, height = overlay.size
    alpha = _alpha(spec.text_opacity)
    assert spec.text
    if spec.text_position == "band":
        _draw_band(overlay, spec)
        return
    if spec.text_position == "tiled":
        tile = _tile(spec.text, font_px=max(14, min(width, height) // 14), alpha=alpha)
        # rotated text leaves empty corners in its box, so boxes may overlap without the text colliding
        step_x, step_y = int(tile.width * 0.95), int(tile.height * 0.62)
        for row, y in enumerate(range(-tile.height // 2, height, step_y)):
            shift = (step_x // 2) if row % 2 else 0  # brick pattern: no clean gaps to crop through
            for x in range(-shift, width, step_x):
                overlay.alpha_composite(
                    tile, dest=(max(x, 0), max(y, 0)), source=(max(-x, 0), max(-y, 0))
                )
        return
    if spec.text_position == "center":
        tile = _tile(spec.text, font_px=max(16, min(width, height) // 9), alpha=alpha)
        at = _anchor("center", overlay.size, tile.size, 0)
    else:  # one line of text in a corner
        tile = _tile(spec.text, font_px=max(12, min(width, height) // 24), alpha=alpha, rotate=None)
        at = _anchor(
            spec.text_position,
            overlay.size,
            tile.size,
            _margin(spec, overlay.size, max(6, min(width, height) // 50)),
        )
    if tile.width > width or tile.height > height:  # never wider than the picture
        scale = min(width / tile.width, height / tile.height)
        tile = tile.resize((max(1, int(tile.width * scale)), max(1, int(tile.height * scale))))
        at = _anchor(spec.text_position, overlay.size, tile.size, 0)
    _paste(overlay, tile, at)


def _draw_logo(overlay: Image.Image, spec: Spec) -> None:
    assert spec.logo
    width, height = overlay.size
    try:
        with Image.open(io.BytesIO(spec.logo)) as raw:
            logo = raw.convert("RGBA")
    except (OSError, ValueError):  # a damaged logo is skipped, never a reason to fail the photo
        return
    target_w = max(8, round(width * spec.logo_scale / 100))
    target_w = min(target_w, width)
    target_h = max(1, round(logo.height * target_w / logo.width))
    if target_h > height * 0.4:
        target_h = max(1, int(height * 0.4))
        target_w = max(1, round(logo.width * target_h / logo.height))
    logo = logo.resize((target_w, target_h), Image.Resampling.LANCZOS)
    mult = _alpha(spec.logo_opacity) / 255
    logo.putalpha(logo.getchannel("A").point(lambda a: round(a * mult)))
    at = _anchor(
        spec.logo_position,
        overlay.size,
        logo.size,
        _margin(spec, overlay.size, max(8, min(width, height) // 40)),
    )
    _paste(overlay, logo, at)


def apply_overlay(jpeg: bytes, spec: Spec, *, quality: int | None = None) -> bytes:
    """The picture with the overlay described by `spec` (JPEG in, JPEG out, profile kept)."""
    with Image.open(io.BytesIO(jpeg)) as im:
        icc = im.info.get("icc_profile")
        base = im.convert("RGBA")
    width, height = base.size
    overlay = Image.new("RGBA", base.size, (0, 0, 0, 0))
    if spec.text:
        _draw_text(overlay, spec)
    if spec.logo:
        _draw_logo(overlay, spec)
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


def apply_watermark(jpeg: bytes, text: str, *, quality: int | None = None) -> bytes:
    """The picture with `text` repeated diagonally across it (JPEG in, JPEG out, profile kept)."""
    return apply_overlay(jpeg, Spec(text=text), quality=quality)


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


def watermarked(object_sha256: str, jpeg_loader, stamp: str | Spec) -> bytes:
    """Stamped bytes for one stored derivative. `object_sha256` identifies the exact file, so a
    regenerated derivative (new hash) can never be served from a stale cache entry; `stamp` is the
    event's text or its whole overlay, and any change to either gives a different cache key."""
    spec = Spec(text=stamp) if isinstance(stamp, str) else stamp
    key = f"{object_sha256}:{spec.key()}"
    hit = cache.get(key)
    if hit is not None:
        return hit
    stamped = apply_overlay(jpeg_loader(), spec)
    cache.put(key, stamped)
    return stamped
