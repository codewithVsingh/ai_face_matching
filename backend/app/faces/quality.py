"""Face quality gate: decide whether a detected face is good enough to embed/match.

The research requires abstaining (asking for a new selfie / not auto-delivering) rather than
guessing on poor faces. The numeric defaults below are conservative STARTING POINTS, not tuned
values: scripts/eval_faces.py prints the metric distributions so they can be calibrated on real,
consented data.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import cv2
import numpy as np

from app.faces.detector import DetectedFace


@dataclass(frozen=True)
class QualityConfig:
    min_face_px: int = 60  # smaller side of the box in ORIGINAL pixels; SFace aligns to 112x112
    min_det_score: float = 0.8
    max_yaw_ratio: float = 0.5  # landmark-based head-turn proxy, 0 = frontal
    min_sharpness: float = 15.0  # variance of Laplacian on the 112x112 aligned crop (untuned)


@dataclass(frozen=True)
class QualityResult:
    ok: bool
    reasons: tuple[str, ...] = ()
    metrics: dict[str, float] = field(default_factory=dict)


def yaw_ratio(landmarks: np.ndarray) -> float:
    """Horizontal offset of the nose from the eye midpoint, relative to the inter-eye distance.

    ~0 for a frontal face, grows as the head turns. Landmark order: right eye, left eye, nose,
    right mouth corner, left mouth corner (image coordinates)."""
    right_eye, left_eye, nose = landmarks[0], landmarks[1], landmarks[2]
    eye_dist = float(np.linalg.norm(left_eye - right_eye))
    if eye_dist < 1e-6:
        return float("inf")
    mid_x = (right_eye[0] + left_eye[0]) / 2.0
    return abs(float(nose[0]) - float(mid_x)) / eye_dist


def sharpness(aligned_bgr: np.ndarray) -> float:
    gray = cv2.cvtColor(aligned_bgr, cv2.COLOR_BGR2GRAY)
    return float(cv2.Laplacian(gray, cv2.CV_64F).var())


def assess(
    face: DetectedFace, aligned_bgr: np.ndarray | None, cfg: QualityConfig = QualityConfig()
) -> QualityResult:
    reasons: list[str] = []
    metrics = {
        "face_px": float(face.size_px),
        "det_score": float(face.score),
        "yaw_ratio": yaw_ratio(face.landmarks),
    }
    if face.size_px < cfg.min_face_px:
        reasons.append("too_small")
    if face.score < cfg.min_det_score:
        reasons.append("low_confidence")
    if metrics["yaw_ratio"] > cfg.max_yaw_ratio:
        reasons.append("head_turned")
    if aligned_bgr is not None:
        metrics["sharpness"] = sharpness(aligned_bgr)
        if metrics["sharpness"] < cfg.min_sharpness:
            reasons.append("blurry")
    return QualityResult(ok=not reasons, reasons=tuple(reasons), metrics=metrics)
