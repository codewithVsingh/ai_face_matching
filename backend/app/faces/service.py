"""Process-wide face engine for the API (selfie search).

OpenCV's YuNet detector keeps per-instance state (its input size is reset for every pyramid
scale), so one engine instance must not run two detections at the same time. Requests therefore
take ENGINE_LOCK: searches are serialised inside one API process. That is fine for a single-box
deployment; to scale, run more API processes (each loads its own engine) or move search inference
into a dedicated service. `get_engine` is a FastAPI dependency so tests can swap in a fake.
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable

import numpy as np
from fastapi import HTTPException, status

from app.faces.engine import FaceEngine

log = logging.getLogger("afm.faces")

ENGINE_LOCK = threading.Lock()
_engine: FaceEngine | None = None
_init_lock = threading.Lock()


def get_engine() -> FaceEngine:
    global _engine
    if _engine is None:
        with _init_lock:
            if _engine is None:
                try:
                    _engine = FaceEngine()  # loads (and hash-verifies) the ONNX models once
                except Exception:
                    log.exception("face engine could not be initialised")
                    raise HTTPException(
                        status.HTTP_503_SERVICE_UNAVAILABLE,
                        "Face search is temporarily unavailable",
                    ) from None
    return _engine


def engine_provider() -> Callable[[], FaceEngine]:
    """FastAPI dependency handing endpoints the *function* that returns the engine, so models are
    only loaded once a request has passed authentication, consent and rate limits. Tests override
    this dependency to supply a fake engine."""
    return get_engine


def embed_selfie(engine: FaceEngine, image_bgr: np.ndarray) -> np.ndarray:
    with ENGINE_LOCK:
        return engine.embed_selfie(image_bgr)
