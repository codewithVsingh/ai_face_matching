"""Small brand images (Phase 18 sponsors; the workspace logo uses the same rules).

Whatever the host uploads is decoded, shrunk and re-encoded as a plain PNG, so no metadata, no
embedded surprises and no external reference ever reaches a guest. A file that is not a single-frame
PNG, JPEG or WebP, or that is absurdly large, is refused."""

from __future__ import annotations

import io

from PIL import Image, ImageOps, UnidentifiedImageError

from app.config import get_settings

LOGO_FORMATS = {"PNG", "JPEG", "WEBP"}
SPONSOR_LOGO_EDGE = 256


class BadLogo(ValueError):
    """The upload is not a usable logo."""


def process_logo(raw: bytes, *, max_edge: int = SPONSOR_LOGO_EDGE, allow_ico: bool = False) -> bytes:
    allowed = LOGO_FORMATS | {"ICO"} if allow_ico else LOGO_FORMATS
    try:
        with Image.open(io.BytesIO(raw)) as im:
            if im.format not in allowed:
                raise BadLogo("format")
            if im.format != "ICO" and getattr(im, "n_frames", 1) != 1:
                raise BadLogo("format")
            if im.width * im.height > get_settings().max_decoded_pixels:
                raise BadLogo("size")
            im = ImageOps.exif_transpose(im).convert("RGBA")
            im.thumbnail((max_edge, max_edge))
            out = io.BytesIO()
            im.save(out, "PNG", optimize=True)
            return out.getvalue()
    except (UnidentifiedImageError, ValueError, OSError, Image.DecompressionBombError):
        raise BadLogo("unreadable") from None
