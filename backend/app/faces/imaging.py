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


def load_pil(source: str | Path | bytes) -> Image.Image:
    """Decode to an upright RGB PIL image (EXIF orientation applied, metadata not carried over)."""
    try:
        fp = io.BytesIO(source) if isinstance(source, bytes) else str(source)
        with Image.open(fp) as im:
            w, h = im.size
            if w * h > MAX_PIXELS:
                raise ImageRejected(f"image too large: {w}x{h}")
            icc = im.info.get("icc_profile")
            rgb = ImageOps.exif_transpose(im).convert("RGB")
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
