"""FaceEngine: detect -> quality gate -> embed, behind swappable detector/embedder."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import numpy as np

from app.faces.detector import DetectedFace, Detector, YuNetDetector
from app.faces.embedder import Embedder, SFaceEmbedder
from app.faces.imaging import load_bgr
from app.faces.quality import QualityConfig, QualityResult, assess


@dataclass(frozen=True)
class FaceResult:
    face: DetectedFace
    quality: QualityResult
    embedding: np.ndarray | None  # (dim,) float32, L2-normalised; None when quality failed


class SelfieRejected(ValueError):
    """The selfie cannot be used; `reason` is safe to show the user."""

    def __init__(self, reason: str, message: str) -> None:
        super().__init__(message)
        self.reason = reason


class FaceEngine:
    def __init__(
        self,
        detector: Detector | None = None,
        embedder: Embedder | None = None,
        quality: QualityConfig | None = None,
    ) -> None:
        self.detector = detector or YuNetDetector()
        self.embedder = embedder or SFaceEmbedder()
        self.quality = quality or QualityConfig()

    @property
    def model_keys(self) -> dict[str, str]:
        return {"detector": self.detector.spec.key, "embedder": self.embedder.spec.key}

    def analyze(self, image_bgr: np.ndarray, embed_low_quality: bool = False) -> list[FaceResult]:
        """All faces in the image, largest first. Faces failing the quality gate get no
        embedding unless `embed_low_quality` (useful for diagnostics only)."""
        results: list[FaceResult] = []
        for face in self.detector.detect(image_bgr):
            aligned = self.embedder.aligned_crop(image_bgr, face)
            q = assess(face, aligned, self.quality)
            emb = self.embedder.embed(image_bgr, face) if (q.ok or embed_low_quality) else None
            results.append(FaceResult(face=face, quality=q, embedding=emb))
        return results

    def analyze_path(self, path: str | Path, **kw) -> list[FaceResult]:
        return self.analyze(load_bgr(path), **kw)

    def embed_selfie(self, image_bgr: np.ndarray) -> np.ndarray:
        """Embedding for a guest selfie, or SelfieRejected with an actionable reason.

        Exactly one dominant face is required: with a second face of comparable size we cannot
        know whose photos the guest wants, so we ask for a new selfie instead of guessing."""
        results = self.analyze(image_bgr)
        if not results:
            raise SelfieRejected("no_face", "No face found. Please retake the selfie.")
        best = results[0]
        if len(results) > 1 and results[1].face.area >= 0.5 * best.face.area:
            raise SelfieRejected(
                "multiple_faces", "More than one face found. Please take a selfie of just you."
            )
        if best.embedding is None:
            raise SelfieRejected(
                "low_quality",
                "Face not clear enough (" + ", ".join(best.quality.reasons) + "). Please retake.",
            )
        return best.embedding
