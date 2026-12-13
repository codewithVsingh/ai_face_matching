import io

import pytest
from PIL import Image

from app.faces import imaging, registry


def test_every_model_is_pinned_to_a_commit_and_sha256():
    for spec in registry.ALL_MODELS.values():
        assert len(spec.sha256) == 64 and int(spec.sha256, 16) >= 0
        assert registry.OPENCV_ZOO_COMMIT in spec.url
        assert spec.license


def test_embedder_declares_dimension():
    assert registry.DEFAULT_EMBEDDER.dim == 128


def test_missing_model_gives_actionable_error(tmp_path):
    with pytest.raises(FileNotFoundError, match="afm models download"):
        registry.ensure_model(registry.DEFAULT_EMBEDDER, tmp_path)


def test_tampered_model_is_rejected(tmp_path):
    (tmp_path / registry.DEFAULT_EMBEDDER.filename).write_bytes(b"not the real model")
    with pytest.raises(registry.ModelIntegrityError):
        registry.ensure_model(registry.DEFAULT_EMBEDDER, tmp_path)


def _jpeg(size, orientation=None) -> bytes:
    im = Image.new("RGB", size, (200, 30, 30))
    exif = Image.Exif()
    if orientation:
        exif[0x0112] = orientation
    buf = io.BytesIO()
    im.save(buf, "JPEG", exif=exif)
    return buf.getvalue()


def test_exif_orientation_is_applied():
    # stored 40x20 but tagged "rotate 90": the upright image is 20 wide, 40 tall
    arr = imaging.load_bgr(_jpeg((40, 20), orientation=6))
    assert arr.shape[:2] == (40, 20)


def test_returns_bgr_uint8():
    arr = imaging.load_bgr(_jpeg((8, 8)))
    assert arr.dtype.name == "uint8" and arr.shape == (8, 8, 3)
    assert arr[0, 0, 2] > arr[0, 0, 0]  # red image -> R channel (index 2 in BGR) is largest


def test_garbage_is_rejected():
    with pytest.raises(imaging.ImageRejected):
        imaging.load_bgr(b"definitely not an image")


def test_pixel_budget_is_enforced(monkeypatch):
    monkeypatch.setattr(imaging, "MAX_PIXELS", 100)
    with pytest.raises(imaging.ImageRejected, match="too large"):
        imaging.load_bgr(_jpeg((20, 20)))
