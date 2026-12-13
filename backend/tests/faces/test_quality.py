import numpy as np

from app.faces.detector import DetectedFace
from app.faces.quality import QualityConfig, assess, yaw_ratio

# right eye, left eye, nose, right mouth, left mouth
FRONTAL = np.array([[40, 50], [80, 50], [60, 70], [45, 90], [75, 90]], dtype=float)
TURNED = np.array([[40, 50], [80, 50], [82, 70], [60, 90], [85, 90]], dtype=float)


def make_face(size=100, score=0.95, landmarks=FRONTAL) -> DetectedFace:
    return DetectedFace(x=0, y=0, w=size, h=size, landmarks=landmarks, score=score)


def test_yaw_ratio_frontal_is_near_zero_and_turned_is_large():
    assert yaw_ratio(FRONTAL) < 0.05
    assert yaw_ratio(TURNED) > 0.5


def test_good_face_passes_without_crop():
    q = assess(make_face(), None)
    assert q.ok and q.reasons == ()


def test_each_failure_reason_is_reported():
    cfg = QualityConfig()
    assert "too_small" in assess(make_face(size=cfg.min_face_px - 1), None, cfg).reasons
    assert "low_confidence" in assess(make_face(score=0.5), None, cfg).reasons
    assert "head_turned" in assess(make_face(landmarks=TURNED), None, cfg).reasons


def test_blur_is_detected_on_aligned_crop():
    sharp = (np.random.default_rng(0).integers(0, 255, (112, 112, 3))).astype(np.uint8)
    flat = np.full((112, 112, 3), 128, np.uint8)
    assert assess(make_face(), sharp).ok
    q = assess(make_face(), flat)
    assert not q.ok and "blurry" in q.reasons


def test_multiple_reasons_accumulate():
    q = assess(make_face(size=20, score=0.4), None)
    assert not q.ok and {"too_small", "low_confidence"} <= set(q.reasons)
