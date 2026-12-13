"""Lossless metadata removal: everything identifying goes, the picture does not change."""

from __future__ import annotations

import functools
import io
import random
import struct
import zlib

import pytest
from PIL import Image, ImageCms

from app import mediastrip
from app.mediastrip import StripError, _strip_webp, strip_metadata

SECRETS = [
    b"ACME-Cameras",
    b"BODY-SERIAL-12345",
    b"secret comment",
    b"xmp-author-jane",
    b"IPTC-caption",
]


def _picture() -> Image.Image:
    rnd = random.Random(7)
    im = Image.new("RGB", (64, 48))
    im.putdata([(rnd.randrange(256), (x * 4) % 256, (x // 64 * 5) % 256) for x in range(64 * 48)])
    return im


def _exif(orientation: int = 6) -> bytes:
    exif = Image.Exif()
    exif[0x010F] = "ACME-Cameras"  # make
    exif[0x0112] = orientation
    exif.get_ifd(0x8769)[0xA431] = "BODY-SERIAL-12345"  # camera body serial number
    gps = exif.get_ifd(0x8825)
    gps[1], gps[2], gps[3], gps[4] = "N", (12.0, 58.0, 0.0), "E", (77.0, 35.0, 0.0)
    return exif.tobytes()


@functools.cache  # the profile header holds a creation time: build it once or two calls can differ
def _icc() -> bytes:
    return ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes()


def _app_segment(marker: int, payload: bytes) -> bytes:
    return b"\xff" + bytes([marker]) + struct.pack(">H", len(payload) + 2) + payload


def _jpeg(orientation: int = 6, progressive: bool = False, extras: bool = True) -> bytes:
    buf = io.BytesIO()
    kwargs: dict = {"quality": 90, "progressive": progressive, "icc_profile": _icc()}
    if orientation:
        kwargs["exif"] = _exif(orientation)
    if extras:
        kwargs["comment"] = b"secret comment"
    _picture().save(buf, "JPEG", **kwargs)
    data = buf.getvalue()
    if extras:  # XMP and IPTC blocks Pillow cannot write itself: splice them in right after SOI
        xmp = _app_segment(
            0xE1, b"http://ns.adobe.com/xap/1.0/\x00<x:xmpmeta>xmp-author-jane</x:xmpmeta>"
        )
        iptc = _app_segment(0xED, b"Photoshop 3.0\x008BIM IPTC-caption")
        data = data[:2] + xmp + iptc + data[2:]
    return data


def _pixels(data: bytes) -> tuple:
    with Image.open(io.BytesIO(data)) as im:
        im.load()
        return im.format, im.size, im.mode, im.tobytes()


def _assert_clean(out: bytes) -> None:
    for secret in SECRETS:
        assert secret not in out, secret
    exif = Image.open(io.BytesIO(out)).getexif()
    assert not exif.get_ifd(0x8825), "GPS survived"
    assert set(exif.keys()) <= {0x0112}, f"EXIF tags survived: {sorted(exif.keys())}"


# ---------------------------------------------------------------- JPEG


@pytest.mark.parametrize("progressive", [False, True])
def test_jpeg_loses_every_identifying_block_but_not_a_pixel(progressive):
    original = _jpeg(progressive=progressive)
    assert all(s in original for s in SECRETS)  # the fixture really carries them
    out = strip_metadata(original)
    _assert_clean(out)
    assert _pixels(out) == _pixels(original)  # same decoded picture, bit for bit
    assert len(out) < len(original)


def test_jpeg_keeps_the_colour_profile():
    out = strip_metadata(_jpeg())
    assert Image.open(io.BytesIO(out)).info.get("icc_profile") == _icc()


@pytest.mark.parametrize("orientation", [3, 6, 8])
def test_jpeg_keeps_only_the_orientation_so_photos_do_not_turn_sideways(orientation):
    out = strip_metadata(_jpeg(orientation=orientation))
    assert Image.open(io.BytesIO(out)).getexif().get(0x0112) == orientation
    _assert_clean(out)


def test_upright_jpeg_gets_no_exif_block_at_all():
    out = strip_metadata(_jpeg(orientation=1))
    assert b"Exif" not in out
    assert len(Image.open(io.BytesIO(out)).getexif()) == 0


def test_jpeg_without_metadata_is_unchanged_in_content():
    original = _jpeg(orientation=0, extras=False)
    # (the file still has an ICC profile, which is deliberately kept)
    assert _pixels(strip_metadata(original)) == _pixels(original)


def test_jpeg_data_after_the_end_marker_is_dropped():
    """Motion photos append a video after the picture; it must not travel with the download."""
    original = _jpeg() + b"MOTIONVIDEO" * 500
    out = strip_metadata(original)
    assert b"MOTIONVIDEO" not in out
    assert out.endswith(b"\xff\xd9")


def test_jpeg_embedded_thumbnail_goes_with_exif():
    thumb = io.BytesIO()
    Image.new("RGB", (8, 8), "red").save(thumb, "JPEG")
    jfxx = _app_segment(0xE0, b"JFXX\x00\x10" + thumb.getvalue())
    original = _jpeg()
    data = original[:2] + jfxx + original[2:]
    out = strip_metadata(data)
    assert b"JFXX" not in out


def test_truncated_or_corrupt_jpeg_is_refused_never_half_cleaned():
    original = _jpeg()
    for cut in range(2, len(original) - 2, max(1, len(original) // 60)):
        with pytest.raises(StripError):
            strip_metadata(original[:cut])
    with pytest.raises(StripError):  # a bad segment length
        strip_metadata(original[:2] + b"\xff\xe1\xff\xff" + original[2:])


def test_garbage_and_unknown_types_are_refused():
    for blob in (
        b"",
        b"not an image at all",
        b"GIF89a" + b"\x00" * 64,
        random.Random(1).randbytes(500),
    ):
        with pytest.raises(StripError):
            strip_metadata(blob)


# ---------------------------------------------------------------- PNG


def _png_chunks(data: bytes) -> list[bytes]:
    out, i = [], 8
    while i < len(data):
        (length,) = struct.unpack(">I", data[i : i + 4])
        out.append(data[i + 4 : i + 8])
        i += 12 + length
    return out


def _png(orientation: int = 6) -> bytes:
    from PIL.PngImagePlugin import PngInfo

    info = PngInfo()
    info.add_text("Author", "xmp-author-jane")
    info.add_text("Comment", "secret comment")
    info.add_itxt("Description", "IPTC-caption", lang="en")
    buf = io.BytesIO()
    kwargs = {"pnginfo": info, "icc_profile": _icc()}
    if orientation:
        kwargs["exif"] = _exif(orientation)
    _picture().save(buf, "PNG", **kwargs)
    data = buf.getvalue()
    # a modification-time chunk (tIME) right after IHDR
    time_chunk = struct.pack(">I", 7) + b"tIME" + struct.pack(">HBBBBB", 2026, 12, 14, 1, 2, 3)
    time_chunk += struct.pack(">I", zlib.crc32(time_chunk[4:]))
    return data[:33] + time_chunk + data[33:]


def test_png_drops_text_time_and_exif_but_keeps_pixels_and_profile():
    original = _png(orientation=0)
    assert {b"tEXt", b"iTXt", b"tIME"} <= set(_png_chunks(original))
    out = strip_metadata(original)
    kinds = set(_png_chunks(out))
    assert not kinds & {b"tEXt", b"zTXt", b"iTXt", b"tIME", b"eXIf"}
    assert {b"IHDR", b"IDAT", b"IEND", b"iCCP"} <= kinds
    for secret in SECRETS:
        assert secret not in out
    assert _pixels(out) == _pixels(original)


def test_png_keeps_only_the_orientation():
    out = strip_metadata(_png(orientation=6))
    assert Image.open(io.BytesIO(out)).getexif().get(0x0112) == 6
    _assert_clean(out)


def test_png_trailing_data_and_unknown_critical_chunks():
    original = _png(orientation=0)
    assert b"TRAILER" not in strip_metadata(original + b"TRAILER" * 50)
    crit = struct.pack(">I", 0) + b"ABCD" + struct.pack(">I", zlib.crc32(b"ABCD"))
    with pytest.raises(StripError):
        strip_metadata(original[:33] + crit + original[33:])


def test_truncated_png_is_refused():
    original = _png()
    for cut in range(9, len(original) - 1, max(1, len(original) // 40)):
        with pytest.raises(StripError):
            strip_metadata(original[:cut])


# ---------------------------------------------------------------- WebP


def _riff_chunks(data: bytes) -> list[bytes]:
    out, i = [], 12
    while i < len(data):
        (size,) = struct.unpack("<I", data[i + 4 : i + 8])
        out.append(data[i : i + 4])
        i += 8 + size + (size % 2)
    return out


def _webp(orientation: int = 6) -> bytes:
    buf = io.BytesIO()
    kwargs: dict = {"lossless": True, "xmp": b"<x:xmpmeta>xmp-author-jane</x:xmpmeta>"}
    if orientation:
        kwargs["exif"] = _exif(orientation)
    _picture().save(buf, "WEBP", **kwargs)
    return buf.getvalue()


def test_webp_drops_exif_and_xmp_chunks_but_not_a_pixel():
    original = _webp(orientation=0)
    assert b"XMP " in _riff_chunks(original)
    out = strip_metadata(original)
    kinds = _riff_chunks(out)
    assert b"XMP " not in kinds and b"EXIF" not in kinds
    for secret in SECRETS:
        assert secret not in out
    assert _pixels(out) == _pixels(original)


def test_webp_keeps_only_the_orientation():
    out = strip_metadata(_webp(orientation=8))
    assert Image.open(io.BytesIO(out)).getexif().get(0x0112) == 8
    _assert_clean(out)
    assert _riff_chunks(out).count(b"EXIF") == 1


def test_simple_webp_is_promoted_just_enough_to_carry_the_orientation():
    buf = io.BytesIO()
    _picture().save(buf, "WEBP", lossless=True)
    simple = buf.getvalue()
    assert b"VP8X" not in _riff_chunks(simple)
    out = _strip_webp(simple, 6)
    assert _riff_chunks(out)[0] == b"VP8X"
    assert Image.open(io.BytesIO(out)).getexif().get(0x0112) == 6
    assert _pixels(out)[3] == _pixels(simple)[3]


def test_truncated_webp_is_refused():
    original = _webp()
    for cut in range(13, len(original) - 1, max(1, len(original) // 40)):
        with pytest.raises(StripError):
            strip_metadata(original[:cut])


# ---------------------------------------------------------------- the self-check


def test_a_result_that_no_longer_decodes_is_never_returned(monkeypatch):
    """If a format walker ever produced a broken file, the download must fail, not serve it."""
    original = _jpeg()
    monkeypatch.setattr(mediastrip, "_strip_jpeg", lambda data, orientation: data[: len(data) // 2])
    with pytest.raises(StripError):
        strip_metadata(original)


def test_a_result_that_changed_the_picture_is_never_returned(monkeypatch):
    original = _jpeg()
    other = io.BytesIO()
    Image.new("RGB", (10, 10), "blue").save(other, "JPEG")
    monkeypatch.setattr(mediastrip, "_strip_jpeg", lambda data, orientation: other.getvalue())
    with pytest.raises(StripError):
        strip_metadata(original)
