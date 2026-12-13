"""End-to-end checks on real models and the labelled sample photos."""

import numpy as np
import pytest

from app.faces.embedder import SFACE_ZOO_COSINE_THRESHOLD as THRESH
from app.faces.engine import SelfieRejected
from app.faces.imaging import load_bgr
from tests.faces.conftest import FACE_COUNTS, PERSON_A, PERSON_B, PERSON_C


@pytest.mark.parametrize("name,expected", FACE_COUNTS.items())
def test_detects_the_annotated_number_of_faces(engine, samples, name, expected):
    faces = engine.detector.detect(load_bgr(samples / name))
    # extra background faces are possible; missing an annotated face is not
    assert len(faces) >= expected
    if expected == 0:
        assert faces == []


def test_huge_close_up_face_is_found(engine, samples):
    """Single-scale detection missed this ~1,700 px face; the pyramid must not."""
    faces = engine.detector.detect(load_bgr(samples / "005_A.jpg"))
    assert faces and faces[0].size_px > 1000


def test_embeddings_are_unit_norm_128d(engine, samples):
    best = engine.analyze_path(samples / "001_A.jpg")[0]
    assert best.embedding is not None
    assert best.embedding.shape == (128,) and best.embedding.dtype == np.float32
    assert np.linalg.norm(best.embedding) == pytest.approx(1.0, abs=1e-5)


def _emb(engine, samples, name):
    return engine.embed_selfie(load_bgr(samples / name))


def test_same_person_scores_above_threshold_and_different_people_below(engine, samples):
    a = [_emb(engine, samples, n) for n in PERSON_A]
    b, c = _emb(engine, samples, PERSON_B), _emb(engine, samples, PERSON_C)
    genuine = [float(a[i] @ a[j]) for i in range(3) for j in range(i + 1, 3)]
    impostor = [float(x @ y) for x in a for y in (b, c)] + [float(b @ c)]
    assert min(genuine) > THRESH
    assert max(impostor) < THRESH
    assert min(genuine) > max(impostor)


def test_selfie_with_no_face_is_rejected(engine, samples):
    with pytest.raises(SelfieRejected) as exc:
        engine.embed_selfie(load_bgr(samples / "017_0.jpg"))
    assert exc.value.reason == "no_face"


def test_group_photo_is_not_accepted_as_a_selfie(engine, samples):
    with pytest.raises(SelfieRejected) as exc:
        engine.embed_selfie(load_bgr(samples / "016_8.jpg"))
    assert exc.value.reason in {"multiple_faces", "low_quality"}


def test_blank_image_has_no_face(engine):
    blank = np.full((400, 400, 3), 255, np.uint8)
    with pytest.raises(SelfieRejected) as exc:
        engine.embed_selfie(blank)
    assert exc.value.reason == "no_face"
