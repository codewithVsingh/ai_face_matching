"""Face boxes and eye points from the pinned YuNet model (MIT), used ONLY to judge a photo's
quality on this computer. No identity is computed: there is no SFace, no embedding, nothing stored
about a person, and nothing leaves the computer."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass

import cv2
import numpy as np

from eventlens_desktop import paths

YUNET_FILE = "face_detection_yunet_2026may.onnx"
YUNET_SHA256 = "ebafce4e3c118d6554634be5c27ab333b4c047a9a8c3faf1d7cf93101c22f0f0"


@dataclass(frozen=True)
class Face:
    x: int
    y: int
    w: int
    h: int
    landmarks: np.ndarray  # (5, 2): right eye, left eye, nose, right mouth, left mouth (image coords)
    score: float


class YuNet:
    def __init__(self, model_file=None, score_threshold: float = 0.7):
        path = model_file or paths.models_dir() / YUNET_FILE
        if not path.exists():
            raise FileNotFoundError("The YuNet model file is missing.")
        if hashlib.sha256(path.read_bytes()).hexdigest() != YUNET_SHA256 and model_file is None:
            raise ValueError("The YuNet model file does not match the pinned checksum.")
        self._model = cv2.FaceDetectorYN.create(str(path), "", (320, 320), score_threshold, 0.3, 500)

    def detect(self, bgr: np.ndarray) -> list[Face]:
        h, w = bgr.shape[:2]
        self._model.setInputSize((w, h))
        _, rows = self._model.detect(bgr)
        out: list[Face] = []
        for r in rows if rows is not None else []:
            x, y, bw, bh = (int(round(float(v))) for v in r[:4])
            out.append(Face(max(0, x), max(0, y), bw, bh, r[4:14].reshape(5, 2).astype(np.float64), float(r[14])))
        return sorted(out, key=lambda f: -f.w * f.h)


def load_default() -> YuNet | None:
    """The detector, or None when the model file is not available (faces are then 'not assessed')."""
    try:
        return YuNet()
    except Exception:  # noqa: BLE001
        return None
