import numpy as np
import pytest

from app.faces.index import FaceIndex, ModelMismatchError

MODELS = {"detector": "d1", "embedder": "e1"}


def unit(*v: float) -> np.ndarray:
    a = np.array(v, dtype=np.float32)
    return a / np.linalg.norm(a)


def make_index() -> FaceIndex:
    idx = FaceIndex(MODELS, dim=3)
    idx.add("a.jpg", (0, 0, 10, 10), unit(1, 0, 0))
    idx.add("b.jpg", (1, 1, 10, 10), unit(0.9, 0.1, 0))
    idx.add("b.jpg", (50, 50, 10, 10), unit(0, 1, 0))  # second face in the same photo
    idx.add("c.jpg", (2, 2, 10, 10), unit(0, 0, 1))
    return idx


def test_search_returns_one_hit_per_photo_best_first():
    hits = make_index().search(unit(1, 0, 0), MODELS, threshold=0.5)
    assert [h.photo for h in hits] == ["a.jpg", "b.jpg"]
    assert hits[0].score == pytest.approx(1.0)
    assert hits[1].face_box == (1, 1, 10, 10)  # the matching face, not the other one


def test_threshold_and_top_k_are_applied():
    idx = make_index()
    assert idx.search(unit(1, 0, 0), MODELS, threshold=0.999)[0].photo == "a.jpg"
    assert len(idx.search(unit(1, 0, 0), MODELS, threshold=0.5, top_k=1)) == 1
    assert idx.search(unit(1, 1, 1), MODELS, threshold=0.95) == []


def test_search_refuses_a_different_model():
    with pytest.raises(ModelMismatchError):
        make_index().search(unit(1, 0, 0), {"detector": "d1", "embedder": "OTHER"}, 0.5)


def test_wrong_dimension_is_rejected():
    with pytest.raises(ValueError):
        FaceIndex(MODELS, dim=3).add("x.jpg", (0, 0, 1, 1), unit(1, 0))


def test_save_load_roundtrip(tmp_path):
    idx = make_index()
    idx.save(tmp_path / "idx")
    loaded = FaceIndex.load(tmp_path / "idx")
    assert len(loaded) == len(idx) and loaded.models == MODELS
    assert [h.photo for h in loaded.search(unit(1, 0, 0), MODELS, 0.5)] == ["a.jpg", "b.jpg"]


def test_empty_index_returns_no_hits():
    assert FaceIndex(MODELS, dim=3).search(unit(1, 0, 0), MODELS, 0.1) == []
