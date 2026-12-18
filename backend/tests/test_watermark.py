"""The watermark stamper: what text is allowed, what the picture looks like, how it is cached."""

from __future__ import annotations

import io

import numpy as np
import pytest
from PIL import Image, ImageCms

from app import watermark
from app.models import MAX_WATERMARK_CHARS


def _jpeg(size=(640, 480), colour=(120, 160, 200), icc: bytes | None = None) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", size, colour).save(
        buf, "JPEG", quality=90, **({"icc_profile": icc} if icc else {})
    )
    return buf.getvalue()


def _px(data: bytes) -> np.ndarray:
    return np.asarray(Image.open(io.BytesIO(data)).convert("RGB"), dtype=np.int16)


@pytest.fixture(autouse=True)
def _fresh_cache():
    watermark.cache.clear()
    yield
    watermark.cache.clear()


# ---- the text ---------------------------------------------------------------------------------
@pytest.mark.parametrize(
    ("raw", "clean"),
    [
        ("  © Studio   Rao  2026 ", "© Studio Rao 2026"),
        ("Café Zoë – “Gala”", "Café Zoë – “Gala”"),
        ("a\tb\nc", "a b c"),
        ("x" * MAX_WATERMARK_CHARS, "x" * MAX_WATERMARK_CHARS),
    ],
)
def test_usable_text_is_tidied(raw, clean):
    assert watermark.validate_text(raw) == clean


@pytest.mark.parametrize(
    "raw",
    ["", "   \n\t", "x" * (MAX_WATERMARK_CHARS + 1), "தமிழ்", "名前",  # (Devanagari is drawable since 22.7; Tamil is not)
      "party \U0001f600", "a\x00b"],
)
def test_unusable_text_is_refused_with_a_message(raw):
    with pytest.raises(ValueError, match=r"\w"):
        watermark.validate_text(raw)


def test_length_is_counted_after_tidying():
    # 30 chars + lots of surplus whitespace is fine; it is the cleaned text that counts
    assert watermark.validate_text("ab " * 20 + " " * 100)


# ---- the picture ------------------------------------------------------------------------------
def test_stamping_keeps_format_and_size_but_changes_the_picture():
    src = _jpeg()
    out = watermark.apply_watermark(src, "© Studio")
    im = Image.open(io.BytesIO(out))
    assert im.format == "JPEG" and im.size == (640, 480)
    diff = np.abs(_px(out) - _px(src)).sum(axis=2)
    assert (diff > 30).mean() > 0.03  # visibly stamped, not a few stray pixels
    assert (diff > 30).mean() < 0.6  # but the photo is still mostly visible


def test_the_stamp_covers_the_whole_picture_so_it_cannot_be_cropped_away():
    out = _px(watermark.apply_watermark(_jpeg((900, 600)), "Studio"))
    base = _px(_jpeg((900, 600)))
    changed = np.abs(out - base).sum(axis=2) > 30
    h, w = changed.shape
    for y0 in range(0, h, h // 3):  # every 3x3 block of the picture holds some stamp
        for x0 in range(0, w, w // 3):
            assert changed[y0 : y0 + h // 3, x0 : x0 + w // 3].any(), (x0, y0)


def test_the_same_input_gives_the_same_output():
    src = _jpeg()
    assert watermark.apply_watermark(src, "Studio") == watermark.apply_watermark(src, "Studio")


def test_different_text_gives_a_different_picture():
    src = _jpeg()
    assert watermark.apply_watermark(src, "Studio A") != watermark.apply_watermark(src, "Studio B")


@pytest.mark.parametrize("size", [(48, 32), (100, 48), (1, 1), (4000, 300), (300, 4000)])
def test_any_picture_shape_works(size):
    out = watermark.apply_watermark(_jpeg(size), "© Studio")
    assert Image.open(io.BytesIO(out)).size == size


def test_the_colour_profile_survives():
    profile = ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes()
    out = watermark.apply_watermark(_jpeg(icc=profile), "Studio")
    assert Image.open(io.BytesIO(out)).info.get("icc_profile") == profile


def test_no_metadata_is_added():
    out = Image.open(io.BytesIO(watermark.apply_watermark(_jpeg(), "Studio")))
    assert len(out.getexif()) == 0


# ---- the cache --------------------------------------------------------------------------------
def test_a_file_is_stamped_once_per_text():
    calls = []

    def loader():
        calls.append(1)
        return _jpeg()

    a = watermark.watermarked("sha-1", loader, "Studio")
    b = watermark.watermarked("sha-1", loader, "Studio")
    assert a == b and len(calls) == 1
    watermark.watermarked("sha-1", loader, "Other text")  # new text: stamped again
    watermark.watermarked("sha-2", loader, "Studio")  # new file (regenerated derivative): too
    assert len(calls) == 3


def test_a_changed_file_is_never_served_from_a_stale_entry():
    first = watermark.watermarked("sha-old", lambda: _jpeg(colour=(10, 10, 10)), "Studio")
    second = watermark.watermarked("sha-new", lambda: _jpeg(colour=(240, 240, 240)), "Studio")
    assert _px(first).mean() < _px(second).mean()


def test_the_cache_stays_within_its_byte_budget_and_drops_the_oldest():
    c = watermark._Cache(max_bytes=100)
    c.put("a", b"x" * 40)
    c.put("b", b"x" * 40)
    assert c.get("a") is not None  # touching "a" makes "b" the oldest
    c.put("c", b"x" * 40)
    assert c.get("b") is None and c.get("a") is not None and c.get("c") is not None
    c.put("huge", b"x" * 101)  # larger than the whole budget: not kept, nothing evicted for it
    assert c.get("huge") is None and c.get("a") is not None
    assert c._size <= 100


# ---- 22.7: Devanagari text is drawn with real shaping ---------------------------------------------------
def test_devanagari_text_is_accepted_and_drawn():
    from app import watermark

    assert watermark.validate_text("  \u0938\u094d\u091f\u0942\u0921\u093f\u092f\u094b  \u20b9 ") == "\u0938\u094d\u091f\u0942\u0921\u093f\u092f\u094b \u20b9"
    for other in ("\u65e5\u672c\u8a9e", "\u041f\u0440\u0438\u0432\u0435\u0442"):  # Japanese, Cyrillic: still not drawable
        with pytest.raises(ValueError):
            watermark.validate_text(other)
    tile = watermark._tile("\u0938\u094d\u091f\u0942\u0921\u093f\u092f\u094b", 30)
    assert tile.getbbox() is not None and tile.width > 20
    # the joined letter is one shape: the same text typed as separate letters is wider
    from app import typeset

    joined = typeset.measure("\u0938\u094d\u091f", 40)
    apart = typeset.measure("\u0938", 40) + typeset.measure("\u094d", 40) + typeset.measure("\u091f", 40)
    assert joined < apart
