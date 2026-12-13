"""Pinned model registry.

Every model we run is described here with its source commit, SHA-256 and license so an
embedding can always be traced back to the exact artifact that produced it (see
PhotoPrism's lesson: never compare embeddings across models/versions).
"""

from __future__ import annotations

import hashlib
import os
import tempfile
import urllib.request
from dataclasses import dataclass
from functools import cache
from pathlib import Path

from app.config import get_settings

# opencv_zoo commit the hashes below were taken from (also in reference_repos/REFERENCE_PINS.txt)
OPENCV_ZOO_COMMIT = "48b10fa505aeb51fbd127fc60a5c660040e823b7"
_MEDIA = "https://media.githubusercontent.com/media/opencv/opencv_zoo"


@dataclass(frozen=True)
class ModelSpec:
    key: str  # stable identifier stored next to every embedding, e.g. "sface-2021dec"
    role: str  # "detector" | "embedder"
    filename: str
    repo_path: str  # path inside opencv_zoo
    sha256: str
    license: str
    dim: int | None = None  # embedding dimension for embedders

    @property
    def url(self) -> str:
        return f"{_MEDIA}/{OPENCV_ZOO_COMMIT}/{self.repo_path}"


YUNET_2026MAY = ModelSpec(
    key="yunet-2026may",
    role="detector",
    filename="face_detection_yunet_2026may.onnx",
    repo_path="models/face_detection_yunet/face_detection_yunet_2026may.onnx",
    sha256="ebafce4e3c118d6554634be5c27ab333b4c047a9a8c3faf1d7cf93101c22f0f0",
    license="MIT",
)
YUNET_2023MAR = ModelSpec(
    key="yunet-2023mar",
    role="detector",
    filename="face_detection_yunet_2023mar.onnx",
    repo_path="models/face_detection_yunet/face_detection_yunet_2023mar.onnx",
    sha256="8f2383e4dd3cfbb4553ea8718107fc0423210dc964f9f4280604804ed2552fa4",
    license="MIT",
)
SFACE_2021DEC = ModelSpec(
    key="sface-2021dec",
    role="embedder",
    filename="face_recognition_sface_2021dec.onnx",
    repo_path="models/face_recognition_sface/face_recognition_sface_2021dec.onnx",
    sha256="0ba9fbfa01b5270c96627c4ef784da859931e02f04419c829e83484087c34e79",
    license="Apache-2.0",
    dim=128,
)

ALL_MODELS: dict[str, ModelSpec] = {m.key: m for m in (YUNET_2026MAY, YUNET_2023MAR, SFACE_2021DEC)}
DEFAULT_DETECTOR = YUNET_2026MAY
DEFAULT_EMBEDDER = SFACE_2021DEC


class ModelIntegrityError(RuntimeError):
    pass


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def model_path(spec: ModelSpec, models_dir: Path | None = None) -> Path:
    return (models_dir or get_settings().models_dir) / spec.filename


def download(spec: ModelSpec, models_dir: Path | None = None, force: bool = False) -> Path:
    """Download `spec` into the models dir, verifying SHA-256 before it becomes visible."""
    dest = model_path(spec, models_dir)
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists() and not force and _sha256(dest) == spec.sha256:
        return dest
    fd, tmp_name = tempfile.mkstemp(dir=dest.parent, suffix=".part")
    os.close(fd)
    tmp = Path(tmp_name)
    try:
        with urllib.request.urlopen(spec.url, timeout=120) as resp, tmp.open("wb") as out:
            while chunk := resp.read(1 << 20):
                out.write(chunk)
        got = _sha256(tmp)
        if got != spec.sha256:
            raise ModelIntegrityError(
                f"{spec.key}: SHA-256 mismatch (expected {spec.sha256}, got {got})"
            )
        tmp.replace(dest)
    finally:
        tmp.unlink(missing_ok=True)
    return dest


@cache
def _verified(path_str: str, sha256: str) -> bool:
    return _sha256(Path(path_str)) == sha256


def ensure_model(spec: ModelSpec, models_dir: Path | None = None) -> Path:
    """Return the local path of a verified model, or raise with a fix-it hint."""
    path = model_path(spec, models_dir)
    if not path.exists():
        raise FileNotFoundError(f"{path} is missing. Run: afm models download")
    if not _verified(str(path), spec.sha256):
        raise ModelIntegrityError(f"{path} does not match pinned SHA-256 for {spec.key}")
    return path
