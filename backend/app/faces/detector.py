"""Face detection (YuNet via OpenCV). Adapted from the opencv_zoo YuNet wrapper (MIT)."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

import cv2
import numpy as np

from app.faces.registry import DEFAULT_DETECTOR, ModelSpec, ensure_model


@dataclass(frozen=True)
class DetectedFace:
    """A face in ORIGINAL image coordinates."""

    x: int
    y: int
    w: int
    h: int
    landmarks: (
        np.ndarray
    )  # (5, 2): right eye, left eye, nose, right mouth, left mouth (image coords)
    score: float

    @property
    def size_px(self) -> int:
        return min(self.w, self.h)

    @property
    def area(self) -> int:
        return self.w * self.h

    def as_row(self) -> np.ndarray:
        """OpenCV `FaceDetectorYN` row layout (1, 15), required by FaceRecognizerSF.alignCrop."""
        row = np.concatenate(
            [[self.x, self.y, self.w, self.h], self.landmarks.reshape(-1), [self.score]]
        )
        return row.astype(np.float32)[None, :]


class Detector(Protocol):
    spec: ModelSpec

    def detect(self, image_bgr: np.ndarray) -> list[DetectedFace]: ...


class YuNetDetector:
    """Multi-scale YuNet.

    YuNet only finds faces of roughly 10-300 px *in the image it is given*. Event photos contain
    both tiny background faces and huge close-ups (a 1,700 px face was missed by a single-scale
    pass), so we run an image pyramid: the first level has its longest side capped at `max_side`,
    each next level halves it, down to `min_side`. Detections from all levels are mapped back to
    ORIGINAL coordinates (alignment/embedding use full-resolution pixels), then merged with NMS
    and a containment rule that drops a smaller box lying inside a stronger, larger one."""

    def __init__(
        self,
        spec: ModelSpec = DEFAULT_DETECTOR,
        model_file: Path | None = None,
        score_threshold: float = 0.7,
        nms_threshold: float = 0.3,
        top_k: int = 5000,
        max_side: int = 1920,
        min_side: int = 320,
        containment: float = 0.7,
    ) -> None:
        self.spec = spec
        self.max_side = max_side
        self.min_side = min_side
        self.score_threshold = score_threshold
        self.nms_threshold = nms_threshold
        self.containment = containment
        path = model_file or ensure_model(spec)
        self._model = cv2.FaceDetectorYN.create(
            str(path), "", (320, 320), score_threshold, nms_threshold, top_k
        )

    def _scales(self, h: int, w: int) -> list[float]:
        longest = max(h, w)
        scale = min(1.0, self.max_side / longest)
        scales = [scale]
        while longest * scale / 2 >= self.min_side:
            scale /= 2
            scales.append(scale)
        return scales

    def detect(self, image_bgr: np.ndarray) -> list[DetectedFace]:
        h, w = image_bgr.shape[:2]
        found: list[DetectedFace] = []
        for scale in self._scales(h, w):
            found.extend(self._detect_at(image_bgr, scale, h, w))
        return self._merge(found)

    def _merge(self, faces: list[DetectedFace]) -> list[DetectedFace]:
        if len(faces) < 2:
            return faces
        boxes = [[f.x, f.y, f.w, f.h] for f in faces]
        scores = [f.score for f in faces]
        keep = cv2.dnn.NMSBoxes(boxes, scores, self.score_threshold, self.nms_threshold)
        kept = sorted((faces[int(i)] for i in np.array(keep).reshape(-1)), key=lambda f: -f.score)
        final: list[DetectedFace] = []
        for f in kept:
            if any(self._inside(f, g) for g in final if g.area > f.area):
                continue
            final.append(f)
        final.sort(key=lambda f: f.area, reverse=True)
        return final

    def _inside(self, small: DetectedFace, big: DetectedFace) -> bool:
        ix = max(0, min(small.x + small.w, big.x + big.w) - max(small.x, big.x))
        iy = max(0, min(small.y + small.h, big.y + big.h) - max(small.y, big.y))
        return ix * iy >= self.containment * small.area

    def _detect_at(self, image_bgr: np.ndarray, scale: float, h: int, w: int) -> list[DetectedFace]:
        small = (
            cv2.resize(
                image_bgr, (round(w * scale), round(h * scale)), interpolation=cv2.INTER_AREA
            )
            if scale < 1.0
            else image_bgr
        )
        sh, sw = small.shape[:2]
        self._model.setInputSize((sw, sh))
        _, rows = self._model.detect(small)
        if rows is None:
            return []
        faces: list[DetectedFace] = []
        for row in rows:
            score = float(row[14])
            # box + landmarks back to original pixels (actual ratio: resized dims are rounded)
            geom = row[:14].astype(np.float64) * np.array([w / sw, h / sh] * 7)
            x, y, bw, bh = (float(v) for v in geom[:4])
            # clamp to the image; YuNet can return boxes slightly outside it
            x0, y0 = max(0, round(x)), max(0, round(y))
            x1, y1 = min(w, round(x + bw)), min(h, round(y + bh))
            if x1 <= x0 or y1 <= y0:
                continue
            faces.append(
                DetectedFace(
                    x=x0,
                    y=y0,
                    w=x1 - x0,
                    h=y1 - y0,
                    landmarks=geom[4:14].reshape(5, 2),
                    score=score,
                )
            )
        faces.sort(key=lambda f: f.area, reverse=True)
        return faces
