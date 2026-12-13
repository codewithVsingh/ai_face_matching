"""Shared fixtures for face tests.

Tests that need the real models skip with a hint if `afm models download` has not been run.
Tests that need photos use the labelled sample set shipped with the CompreFace reference repo
(local only, never copied into this repo); set AFM_SAMPLE_IMAGES_DIR to point elsewhere.
"""

import os
from pathlib import Path

import pytest

from app.config import REPO_ROOT
from app.faces import registry

DEFAULT_SAMPLES = (
    REPO_ROOT.parent / "reference_repos" / "CompreFace" / "embedding-calculator" / "sample_images"
)

# Ground truth taken from that repo's annotations.py: file -> number of faces
FACE_COUNTS = {
    "001_A.jpg": 1,
    "005_A.jpg": 1,  # ~1,700 px face: regression test for the multi-scale detector
    "007_B.jpg": 1,
    "012_4.jpg": 4,
    "016_8.jpg": 8,
    "017_0.jpg": 0,
}
PERSON_A = ["001_A.jpg", "003_A.jpg", "004_A.jpg"]
PERSON_B = "007_B.jpg"
PERSON_C = "009_C.jpg"


@pytest.fixture(scope="session")
def engine():
    from app.faces.engine import FaceEngine

    for spec in (registry.DEFAULT_DETECTOR, registry.DEFAULT_EMBEDDER):
        try:
            registry.ensure_model(spec)
        except FileNotFoundError:
            pytest.skip("models missing - run: afm models download")
    return FaceEngine()


@pytest.fixture(scope="session")
def samples() -> Path:
    path = Path(os.environ.get("AFM_SAMPLE_IMAGES_DIR", DEFAULT_SAMPLES))
    if not (path / "001_A.jpg").exists():
        pytest.skip(f"sample images not found at {path} (set AFM_SAMPLE_IMAGES_DIR)")
    return path
