"""File-based face index for the Phase 1 CLI and evaluation.

Phase 2 replaces storage with PostgreSQL + pgvector (event-scoped); the search semantics
(cosine on L2-normalised vectors, best score per photo, model-version guard) stay the same.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

import numpy as np


class ModelMismatchError(RuntimeError):
    """Refuse to compare embeddings produced by different models (scores are meaningless)."""


@dataclass(frozen=True)
class PhotoHit:
    photo: str
    score: float  # best cosine similarity among that photo's faces
    face_box: tuple[int, int, int, int]  # x, y, w, h of the best-matching face


class FaceIndex:
    def __init__(self, models: dict[str, str], dim: int) -> None:
        self.models = models
        self.dim = dim
        self._vectors: list[np.ndarray] = []
        self._meta: list[dict] = []

    def __len__(self) -> int:
        return len(self._meta)

    def add(self, photo: str, box: tuple[int, int, int, int], embedding: np.ndarray) -> None:
        if embedding.shape != (self.dim,):
            raise ValueError(f"expected ({self.dim},), got {embedding.shape}")
        self._vectors.append(embedding.astype(np.float32))
        self._meta.append({"photo": photo, "box": list(box)})

    def search(
        self,
        query: np.ndarray,
        models: dict[str, str],
        threshold: float,
        top_k: int | None = None,
    ) -> list[PhotoHit]:
        """Photos containing a face with cosine >= threshold, best first (one hit per photo)."""
        if models != self.models:
            raise ModelMismatchError(f"index built with {self.models}, query uses {models}")
        if not self._vectors:
            return []
        sims = np.stack(self._vectors) @ query.astype(np.float32)
        best: dict[str, PhotoHit] = {}
        for i in np.flatnonzero(sims >= threshold):
            m = self._meta[int(i)]
            score = float(sims[i])
            cur = best.get(m["photo"])
            if cur is None or score > cur.score:
                best[m["photo"]] = PhotoHit(m["photo"], score, tuple(m["box"]))
        hits = sorted(best.values(), key=lambda h: h.score, reverse=True)
        return hits[:top_k] if top_k else hits

    def save(self, path: Path) -> None:
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        vecs = np.stack(self._vectors) if self._vectors else np.zeros((0, self.dim), np.float32)
        np.savez_compressed(path.with_suffix(".npz"), vectors=vecs)
        path.with_suffix(".json").write_text(
            json.dumps({"models": self.models, "dim": self.dim, "faces": self._meta}, indent=1),
            encoding="utf-8",
        )

    @classmethod
    def load(cls, path: Path) -> FaceIndex:
        path = Path(path)
        meta = json.loads(path.with_suffix(".json").read_text(encoding="utf-8"))
        idx = cls(meta["models"], meta["dim"])
        vecs = np.load(path.with_suffix(".npz"))["vectors"]
        idx._vectors = [v for v in vecs]
        idx._meta = meta["faces"]
        return idx
