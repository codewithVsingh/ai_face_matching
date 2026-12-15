import io

import numpy as np
import pytest
from PIL import Image

from app.faces.imaging import load_pil
from app.media import make_derivative
from app.watermark import apply_watermark
from tests.conftest import jpeg_bytes


def test_lightweight_progressive_copies_preserve_original_dimensions_and_metadata_boundary():
    exif = Image.Exif()
    exif[0x010F] = "Private camera metadata"
    original = jpeg_bytes(7, size=(2200, 1500), exif=exif)
    image = load_pil(original)
    pixels = image.tobytes()
    for size, quality, target in [(480, 76, 60 * 1024), (1920, 82, 400 * 1024)]:
        blob = make_derivative(image, size, quality, target_bytes=target)
        with Image.open(io.BytesIO(blob)) as result:
            assert max(result.size) == size
            assert result.info.get("progressive") or result.info.get("progression")
            assert not result.getexif()
        assert b"Private camera metadata" not in blob
        assert len(blob) < len(original)
    assert image.size == (2200, 1500) and image.tobytes() == pixels
    assert Image.open(io.BytesIO(original)).getexif()[0x010F] == "Private camera metadata"


def test_soft_budget_has_bounded_retries_and_a_quality_floor(monkeypatch):
    source = Image.fromarray(
        np.random.default_rng(8).integers(0, 256, (240, 320, 3), dtype=np.uint8)
    )
    save = Image.Image.save
    qualities = []

    def recorded_save(self, *args, **kwargs):
        qualities.append(kwargs.get("quality"))
        return save(self, *args, **kwargs)

    monkeypatch.setattr(Image.Image, "save", recorded_save)
    result = make_derivative(source, 480, 82, target_bytes=1, min_quality=72)
    assert qualities == [82, 76, 72]
    assert len(result) > 1  # quality wins over an impossible byte promise
    assert Image.open(io.BytesIO(result)).size == (320, 240)  # never upscaled


def test_watermarked_delivery_remains_progressive_with_no_exif():
    source = jpeg_bytes(6, size=(800, 600))
    result = apply_watermark(source, "Sample studio")
    with Image.open(io.BytesIO(result)) as image:
        assert image.size == (800, 600)
        assert image.info.get("progressive") or image.info.get("progression")
        assert not image.getexif()


@pytest.mark.parametrize(
    "kwargs",
    [{"max_side": 0}, {"max_side": 480, "quality": 100}, {"max_side": 480, "target_bytes": 0}],
)
def test_invalid_encoding_settings_fail_explicitly(kwargs):
    with pytest.raises(ValueError):
        make_derivative(Image.new("RGB", (20, 20)), **kwargs)
