"""Per-photo measurements. Plain image maths on a downsized copy; the original file is only read.

Every threshold that turns a number into a verdict lives in decide.py and is adjustable. The numbers
here are measurements, not judgements."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

from eventlens_desktop import formats

ANALYSIS_SIDE = 1024  # sharpness is compared at this size so photos of any resolution are comparable
MIN_EYE_DISTANCE_PX = 20  # below this the eyes are too few pixels to say anything
MAX_YAW = 0.45  # a head turned further than this hides an eye: not assessed
MIN_FACE_FRACTION = 0.06  # faces narrower than this share of the width are background: ignored


@dataclass
class Measures:
    width: int = 0
    height: int = 0
    taken: float | None = None
    sharp: float = 0.0  # Laplacian variance, 90th percentile over a 4x4 grid of tiles (higher = sharper)
    face_sharp: float | None = None  # same on the main face crop (112 px), None without a usable face
    dark: float = 0.0  # share of pixels that are nearly black
    bright: float = 0.0  # share of pixels that are nearly white
    mean_luma: float = 0.0
    faces: int = 0
    eye_open: float | None = None  # lowest eye-openness score among assessed faces; None = not assessed
    eyes_note: str = ""
    phash: str = ""
    extra: dict = field(default_factory=dict)


def gray_of(im: Image.Image) -> np.ndarray:
    return cv2.cvtColor(np.asarray(im.convert("RGB")), cv2.COLOR_RGB2GRAY)


def tile_sharpness(gray: np.ndarray) -> float:
    """Sharpness of the sharpest tiles: a portrait with a blurred background is still sharp where it
    matters, a shaken photo is soft everywhere."""
    h, w = gray.shape
    scale = ANALYSIS_SIDE / max(h, w)
    if scale < 1:
        gray = cv2.resize(gray, (round(w * scale), round(h * scale)), interpolation=cv2.INTER_AREA)
        h, w = gray.shape
    lap = cv2.Laplacian(gray, cv2.CV_64F)
    vals = []
    for r in range(4):
        for c in range(4):
            t = lap[r * h // 4 : (r + 1) * h // 4, c * w // 4 : (c + 1) * w // 4]
            if t.size:
                vals.append(float(t.var()))
    return float(np.percentile(vals, 90)) if vals else 0.0


def crop_sharpness(gray: np.ndarray, x: int, y: int, w: int, h: int) -> float | None:
    H, W = gray.shape
    x0, y0, x1, y1 = max(0, x), max(0, y), min(W, x + w), min(H, y + h)
    if x1 - x0 < 24 or y1 - y0 < 24:
        return None
    crop = cv2.resize(gray[y0:y1, x0:x1], (112, 112), interpolation=cv2.INTER_AREA)
    return float(cv2.Laplacian(crop, cv2.CV_64F).var())


def phash(gray: np.ndarray) -> str:
    """64-bit perceptual hash (DCT of a 32x32 copy). Near-identical photos differ in few bits."""
    small = cv2.resize(gray, (32, 32), interpolation=cv2.INTER_AREA).astype(np.float32)
    dct = cv2.dct(small)[:8, :8].flatten()
    bits = dct[1:] > np.median(dct[1:])
    value = 0
    for b in np.concatenate([[False], bits]):
        value = (value << 1) | int(b)
    return f"{value:016x}"


def hamming(a: str, b: str) -> int:
    return (int(a, 16) ^ int(b, 16)).bit_count()


def eye_openness(gray: np.ndarray, landmarks: np.ndarray) -> float | None:
    """A rough 0..1+ score of how open the two eyes look (low = possibly closed). It measures the
    contrast inside a small window at each YuNet eye point: an open eye has a dark iris and a light
    white, a closed lid is smooth. It cannot see eyelids themselves, so it is a hint, not a fact:
    sunglasses, heavy shadow, squinting and glare confuse it. None when the face is too small or
    turned to judge."""
    right, left = landmarks[0], landmarks[1]
    d = float(np.linalg.norm(left - right))
    if d < MIN_EYE_DISTANCE_PX:
        return None
    nose = landmarks[2]
    if abs(float(nose[0]) - float((right[0] + left[0]) / 2)) / d > MAX_YAW:
        return None
    scores = []
    for cx, cy in (right, left):
        hw, hh = int(round(0.28 * d)), int(round(0.17 * d))
        x0, y0 = int(round(cx)) - hw, int(round(cy)) - hh
        crop = gray[max(0, y0) : y0 + 2 * hh, max(0, x0) : x0 + 2 * hw]
        if crop.size < 30:
            return None
        p10, p50, p90 = np.percentile(crop, [10, 50, 90])
        scores.append(float((p90 - p10) / (p50 + 8.0)))
    return min(scores)


def measure(path: Path, detector=None) -> Measures:
    im, full, taken = formats.open_for_analysis(path, max_side=1280)
    gray = gray_of(im)
    m = Measures(width=full[0], height=full[1], taken=taken)
    m.sharp = tile_sharpness(gray)
    m.mean_luma = float(gray.mean())
    m.dark = float((gray <= 16).mean())
    m.bright = float((gray >= 245).mean())
    m.phash = phash(gray)
    if detector is None:
        m.eyes_note = "Faces were not assessed (the face model is not available)."
        return m
    faces = detector.detect(cv2.cvtColor(np.asarray(im), cv2.COLOR_RGB2BGR))
    big = [f for f in faces if f.w >= MIN_FACE_FRACTION * gray.shape[1]]
    m.faces = len(big)
    if not big:
        m.eyes_note = "No prominent face."
        return m
    m.face_sharp = crop_sharpness(gray, big[0].x, big[0].y, big[0].w, big[0].h)
    opens = [s for s in (eye_openness(gray, f.landmarks) for f in big) if s is not None]
    if opens:
        m.eye_open = min(opens)
        m.eyes_note = f"{len(opens)} of {len(big)} face(s) assessed."
    else:
        m.eyes_note = "Faces too small or turned away to assess the eyes."
    return m
