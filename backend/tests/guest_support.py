"""Helpers for the guest-side tests: a scripted face engine and gallery builders.

The scripted engine reads "who is in the picture" from the IMAGE WIDTH, so tests can build photos
with exactly known faces without any model:

    width 90          no face
    width 80          one face that fails the quality gate
    width 100 + p     one face of person p              (embedding = unit vector e_p)
    width 300 + 10p+q two faces: person p and person q
    width 400 + d     one face whose cosine similarity to person 0 is d/100 (d = 0..99)
"""

from __future__ import annotations

import hashlib
from typing import ClassVar

import numpy as np

from app.faces.detector import DetectedFace
from app.faces.engine import FaceResult, SelfieRejected
from app.faces.quality import QualityResult
from tests.conftest import jpeg_bytes, upload

NO_FACE, LOW_QUALITY = 90, 80


def width_for(faces: list[int] | str | None) -> int:
    if faces is None or faces == []:
        return NO_FACE
    if faces == "lowq":
        return LOW_QUALITY
    assert isinstance(faces, list)
    if len(faces) == 1:
        return 100 + faces[0]
    assert len(faces) == 2
    return 300 + 10 * faces[0] + faces[1]


def width_for_similarity(cos_to_person0: float) -> int:
    return 400 + round(cos_to_person0 * 100)


def _vec(i: int) -> np.ndarray:
    v = np.zeros(128, np.float32)
    v[i] = 1.0
    return v


def _faces_for_width(w: int) -> list[np.ndarray | str]:
    if w == NO_FACE:
        return []
    if w == LOW_QUALITY:
        return ["lowq"]
    if 100 <= w < 200:
        return [_vec(w - 100)]
    if 300 <= w < 400:
        return [_vec((w - 300) // 10), _vec((w - 300) % 10)]
    if 400 <= w < 500:
        c = (w - 400) / 100
        v = np.zeros(128, np.float32)
        v[0], v[1] = c, np.sqrt(1 - c * c)
        return [v]
    raise AssertionError(f"unscripted image width {w}")


class ScriptedEngine:
    model_keys: ClassVar[dict[str, str]] = {"detector": "fake-det", "embedder": "fake-emb"}

    def __init__(self) -> None:
        self.selfie_calls = 0
        self.analyze_calls = 0

    def analyze(self, bgr):
        self.analyze_calls += 1
        out = []
        for i, f in enumerate(_faces_for_width(bgr.shape[1])):
            face = DetectedFace(150 * i, 10, 80 - 5 * i, 90, np.zeros((5, 2)), 0.95)
            if isinstance(f, str):
                q = QualityResult(False, ("blurry",), {"face_px": 80.0})
                out.append(FaceResult(face, q, None))
            else:
                out.append(FaceResult(face, QualityResult(True, (), {"face_px": 80.0}), f))
        return out

    def embed_selfie(self, bgr) -> np.ndarray:
        self.selfie_calls += 1
        results = self.analyze(bgr)
        if not results:
            raise SelfieRejected("no_face", "No face found. Please retake the selfie.")
        if len(results) > 1:
            raise SelfieRejected("multiple_faces", "More than one face found.")
        if results[0].embedding is None:
            raise SelfieRejected("low_quality", "Face not clear enough.")
        return results[0].embedding


_seed = iter(range(10_000, 10**9))


def photo_bytes(faces: list[int] | str | None = None, width: int | None = None) -> bytes:
    return jpeg_bytes(next(_seed), size=(width or width_for(faces), 48))


def add_photo(client, event_id: str, faces=None, *, width: int | None = None, **form) -> str:
    r = upload(client, event_id, photo_bytes(faces, width), **form)
    assert r.status_code == 201, r.text
    return r.json()["id"]


def create_grant(client, event_id: str, **body) -> dict:
    r = client.post(f"/api/events/{event_id}/grants", json={"kind": "invite", **body})
    assert r.status_code == 201, r.text
    return r.json()


def enter(guest_client, grant_or_token, password: str | None = None):
    token = grant_or_token["token"] if isinstance(grant_or_token, dict) else grant_or_token
    body = {"token": token, **({"password": password} if password else {})}
    return guest_client.post("/api/guest/enter", json=body)


def selfie(client, faces=None, *, width: int | None = None, consent=True, **params):
    q = {"consent": "true" if consent else "false", "notice_version": "2026-12-v1", **params}
    return client.post(
        "/api/guest/search",
        params=q,
        content=photo_bytes(faces, width),
        headers={"Content-Type": "image/jpeg"},
    )


def sha(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()
