"""Face embedding (SFace via OpenCV). Adapted from the opencv_zoo SFace wrapper (Apache-2.0)."""

from __future__ import annotations

from pathlib import Path
from typing import Protocol

import cv2
import numpy as np

from app.faces.detector import DetectedFace
from app.faces.registry import DEFAULT_EMBEDDER, ModelSpec, ensure_model

# opencv_zoo's documented SFace cosine decision threshold. This is a starting point from a
# pair-verification benchmark; it MUST be re-tuned on our own data (scripts/eval_faces.py)
# because 1:N search over an event gallery needs a much lower false-match rate.
SFACE_ZOO_COSINE_THRESHOLD = 0.363

# What guest search uses unless AFM_MATCH_THRESHOLD overrides it. Chosen by the owner on 2026-12-15
# after the Phase 12 labelled run (21 people, 210 faces; pair level): at 0.363 about 2.9% of
# different-person pairs matched and 1.4% of same-person pairs were missed; at 0.40 0.84% / 2.7%.
# A wrong person's photo is a worse failure than a missed one. Small, look-alike-biased sample.
DEFAULT_MATCH_THRESHOLD = 0.40


class Embedder(Protocol):
    spec: ModelSpec

    def embed(self, image_bgr: np.ndarray, face: DetectedFace) -> np.ndarray: ...

    def aligned_crop(self, image_bgr: np.ndarray, face: DetectedFace) -> np.ndarray: ...


class SFaceEmbedder:
    """Aligns a face from its 5 landmarks (on the full-resolution image) and returns a
    L2-normalised 128-d float32 vector, so cosine similarity == dot product and pgvector's
    cosine distance == 1 - dot."""

    def __init__(self, spec: ModelSpec = DEFAULT_EMBEDDER, model_file: Path | None = None) -> None:
        self.spec = spec
        path = model_file or ensure_model(spec)
        self._model = cv2.FaceRecognizerSF.create(str(path), "")

    def embed(self, image_bgr: np.ndarray, face: DetectedFace) -> np.ndarray:
        aligned = self._model.alignCrop(image_bgr, face.as_row())
        feat = self._model.feature(aligned).reshape(-1).astype(np.float32)
        norm = float(np.linalg.norm(feat))
        if norm == 0.0:
            raise ValueError("zero-norm embedding")
        return feat / norm

    def aligned_crop(self, image_bgr: np.ndarray, face: DetectedFace) -> np.ndarray:
        """112x112 aligned face (used for quality metrics and debugging)."""
        return self._model.alignCrop(image_bgr, face.as_row())
