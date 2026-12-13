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


def load_bgr(source: str | Path | bytes) -> np.ndarray:
    """Decode an image to an OpenCV-style BGR uint8 array, upright per EXIF."""
    try:
        fp = io.BytesIO(source) if isinstance(source, bytes) else str(source)
        with Image.open(fp) as im:
            w, h = im.size
            if w * h > MAX_PIXELS:
                raise ImageRejected(f"image too large: {w}x{h}")
            im = ImageOps.exif_transpose(im)
            rgb = np.asarray(im.convert("RGB"))
    except ImageRejected:
        raise
    except Exception as exc:  # corrupt / unsupported
        raise ImageRejected(f"cannot decode image: {exc}") from exc
    return np.ascontiguousarray(rgb[:, :, ::-1])
