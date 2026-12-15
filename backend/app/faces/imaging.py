"""Safe image loading: EXIF orientation honoured, pixel budget enforced."""

from __future__ import annotations

import io
from pathlib import Path

import numpy as np
from PIL import Image, ImageOps

# Reject absurd images before decoding them fully (decompression-bomb defence).
MAX_PIXELS = 120_000_000


class ImageRejected(ValueError):
    """The input is not an image we are willing to process."""


def _flatten(im: Image.Image) -> Image.Image:
    """RGB for processing. A transparent PNG/WebP is placed on WHITE: a plain convert('RGB') would
    drop the alpha channel and turn every transparent pixel into black (or whatever colour hides
    under it), which makes a logo or screenshot look broken."""
    has_alpha = im.mode in ("RGBA", "LA", "PA") or (im.mode == "P" and "transparency" in im.info)
    if not has_alpha:
        return im.convert("RGB")
    rgba = im.convert("RGBA")
    background = Image.new("RGBA", rgba.size, (255, 255, 255, 255))
    return Image.alpha_composite(background, rgba).convert("RGB")


def load_pil(source: str | Path | bytes) -> Image.Image:
    """Decode to an upright RGB PIL image (EXIF orientation applied, metadata not carried over)."""
    try:
        fp = io.BytesIO(source) if isinstance(source, bytes) else str(source)
        with Image.open(fp) as im:
            w, h = im.size
            if w * h > MAX_PIXELS:
                raise ImageRejected(f"image too large: {w}x{h}")
            icc = im.info.get("icc_profile")
            rgb = _flatten(ImageOps.exif_transpose(im))
            rgb.load()
    except ImageRejected:
        raise
    except Exception as exc:  # corrupt / unsupported
        raise ImageRejected(f"cannot decode image: {exc}") from exc
    if icc:
        rgb.info["icc_profile"] = icc
    return rgb


def pil_to_bgr(im: Image.Image) -> np.ndarray:
    return np.ascontiguousarray(np.asarray(im.convert("RGB"))[:, :, ::-1])


def load_bgr(source: str | Path | bytes) -> np.ndarray:
    """Decode an image to an OpenCV-style BGR uint8 array, upright per EXIF."""
    return pil_to_bgr(load_pil(source))
