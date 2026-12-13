"""Lossless metadata removal for original files that are handed to guests (D4).

A guest who may download "the original" gets the photographer's exact pixels, but not the
photographer's GPS position, camera serial number, editing history, embedded thumbnails, comments
or any other metadata block. The file is NOT decoded and re-encoded: the metadata blocks are cut
out of the container, so image quality is untouched and the result is deterministic.

Rules shared by all formats
* Allow-list, not block-list: only blocks known to be needed to render the picture are kept
  (colour profile, JFIF/Adobe markers, PNG gamma/transparency, WebP alpha/animation).
* The EXIF *Orientation* value is kept, because without it phone photos appear rotated. It is
  re-written as a tiny EXIF block that contains nothing else.
* Fail closed: anything that does not parse exactly as expected raises `StripError`, and the
  caller must then refuse to serve the original rather than serve it with its metadata.
* Whatever follows the end of the image (e.g. the video appended to a "motion photo") is dropped.
"""

from __future__ import annotations

import io
import struct
import zlib

from PIL import Image

from app.media import sniff_image_type


class StripError(ValueError):
    """The file could not be cleaned with certainty."""


_ORIENTATION = 0x0112


def _orientation(data: bytes) -> int:
    """EXIF orientation 2-8 (1 = upright, which needs no block)."""
    try:
        with Image.open(io.BytesIO(data)) as im:
            value = im.getexif().get(_ORIENTATION, 1)
    except Exception:  # noqa: BLE001 - unreadable metadata just means "no orientation"
        return 1
    return value if isinstance(value, int) and 2 <= value <= 8 else 1


def _tiff_with_orientation_only(orientation: int) -> bytes:
    """Little-endian TIFF structure holding exactly one tag: Orientation."""
    header = b"II*\x00" + struct.pack("<I", 8)  # byte order, magic 42, offset of first IFD
    entry = struct.pack("<HHIHH", _ORIENTATION, 3, 1, orientation, 0)  # tag, SHORT, count, value
    return header + struct.pack("<H", 1) + entry + struct.pack("<I", 0)  # one entry, no next IFD


# ---------------------------------------------------------------- JPEG


def _strip_jpeg(data: bytes, orientation: int) -> bytes:
    n = len(data)
    if data[:2] != b"\xff\xd8":
        raise StripError("not a JPEG")
    parts: list[bytes] = []
    i = 2
    ended = False
    while i < n:
        if data[i] != 0xFF:
            raise StripError("JPEG marker expected")
        start = i
        while i < n and data[i] == 0xFF:  # fill bytes may precede a marker code
            i += 1
        if i >= n:
            raise StripError("truncated JPEG")
        marker = data[i]
        i += 1
        if marker == 0xD9:  # EOI: everything after it is not part of the picture
            ended = True
            break
        if marker == 0x01 or 0xD0 <= marker <= 0xD8:  # standalone markers carry no length
            parts.append(data[start:i])
            continue
        if i + 2 > n:
            raise StripError("truncated JPEG segment")
        (length,) = struct.unpack(">H", data[i : i + 2])
        end = i + length
        if length < 2 or end > n:
            raise StripError("bad JPEG segment length")
        payload = data[i + 2 : end]
        if marker == 0xDA:  # start of scan: copy the compressed data up to the next real marker
            j = end
            while j < n:
                if data[j] != 0xFF:
                    j += 1
                elif j + 1 >= n:
                    raise StripError("truncated JPEG scan")
                elif data[j + 1] == 0x00 or 0xD0 <= data[j + 1] <= 0xD7:
                    j += 2  # stuffed byte / restart marker inside the scan
                elif data[j + 1] == 0xFF:
                    j += 1  # fill byte before a marker
                else:
                    break
            parts.append(data[start:j])
            i = j
            continue
        if _keep_jpeg_segment(marker, payload):
            parts.append(data[start:end])
        i = end
    if not ended:
        raise StripError("JPEG has no end marker")
    parts.append(b"\xff\xd9")

    if orientation != 1:
        exif = b"Exif\x00\x00" + _tiff_with_orientation_only(orientation)
        block = b"\xff\xe1" + struct.pack(">H", len(exif) + 2) + exif
        # JFIF, when present, must stay the first segment
        at = 1 if parts and parts[0][:2] == b"\xff\xe0" else 0
        parts.insert(at, block)
    return b"\xff\xd8" + b"".join(parts)


def _keep_jpeg_segment(marker: int, payload: bytes) -> bool:
    if marker == 0xE0:  # JFIF yes, JFXX (embedded thumbnail) no
        return not payload.startswith(b"JFXX\x00")
    if marker == 0xE2:  # colour profile yes, multi-picture / FlashPix data no
        return payload.startswith(b"ICC_PROFILE\x00")
    if marker == 0xEE:  # Adobe: colour transform flag, needed to decode CMYK/YCCK correctly
        return True
    if 0xE1 <= marker <= 0xEF:  # EXIF + XMP (E1), IPTC/Photoshop (ED), vendor data, ...
        return False
    return marker != 0xFE  # comments out, every structural segment stays


# ---------------------------------------------------------------- PNG

_PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
_PNG_KEEP = {
    b"IHDR", b"PLTE", b"IDAT", b"IEND",  # critical
    b"tRNS", b"gAMA", b"cHRM", b"sRGB", b"iCCP", b"sBIT", b"bKGD", b"hIST", b"pHYs",
    b"cICP", b"mDCV", b"cLLI",  # colour / transparency / HDR description
    b"acTL", b"fcTL", b"fdAT",  # animation (APNG)
}  # fmt: skip


def _png_chunk(kind: bytes, body: bytes) -> bytes:
    return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body))


def _strip_png(data: bytes, orientation: int) -> bytes:
    if data[:8] != _PNG_SIGNATURE:
        raise StripError("not a PNG")
    out = [_PNG_SIGNATURE]
    i, n = 8, len(data)
    seen_ihdr = seen_idat = ended = False
    while i < n:
        if i + 8 > n:
            raise StripError("truncated PNG chunk header")
        (length,) = struct.unpack(">I", data[i : i + 4])
        kind = data[i + 4 : i + 8]
        end = i + 8 + length + 4
        if length > 0x7FFFFFFF or end > n:
            raise StripError("bad PNG chunk length")
        if kind == b"IHDR":
            seen_ihdr = True
        elif not seen_ihdr:
            raise StripError("PNG must start with IHDR")
        if kind == b"IDAT":
            seen_idat = True
        if kind in _PNG_KEEP:
            out.append(data[i:end])
            if kind == b"IHDR" and orientation != 1:
                out.append(_png_chunk(b"eXIf", _tiff_with_orientation_only(orientation)))
        elif kind[0:1].isupper():  # unknown *critical* chunk: we cannot know what it means
            raise StripError(f"unknown critical PNG chunk {kind!r}")
        if kind == b"IEND":
            ended = True
            break  # anything after IEND is not part of the picture
        i = end
    if not (seen_ihdr and seen_idat and ended):
        raise StripError("incomplete PNG")
    return b"".join(out)


# ---------------------------------------------------------------- WebP

_WEBP_KEEP = {b"VP8 ", b"VP8L", b"VP8X", b"ALPH", b"ANIM", b"ANMF", b"ICCP"}
_VP8X_EXIF, _VP8X_XMP, _VP8X_ALPHA = 0x08, 0x04, 0x10


def _webp_chunk(kind: bytes, body: bytes) -> bytes:
    pad = b"\x00" if len(body) % 2 else b""
    return kind + struct.pack("<I", len(body)) + body + pad


def _strip_webp(data: bytes, orientation: int) -> bytes:
    if len(data) < 12 or data[:4] != b"RIFF" or data[8:12] != b"WEBP":
        raise StripError("not a WebP")
    (declared,) = struct.unpack("<I", data[4:8])
    stop = min(len(data), 8 + declared)
    if declared < 4 or 8 + declared > len(data):
        raise StripError("bad RIFF size")
    chunks: list[tuple[bytes, bytes]] = []
    i = 12
    while i < stop:
        if i + 8 > stop:
            raise StripError("truncated WebP chunk header")
        kind = data[i : i + 4]
        (size,) = struct.unpack("<I", data[i + 4 : i + 8])
        body_end = i + 8 + size
        if body_end > stop:
            raise StripError("bad WebP chunk length")
        if kind in _WEBP_KEEP:
            chunks.append((kind, data[i + 8 : body_end]))
        i = body_end + (size % 2)
    kinds = [k for k, _ in chunks]
    if not ({b"VP8 ", b"VP8L", b"ANMF"} & set(kinds)):
        raise StripError("WebP has no image data")

    vp8x = next((idx for idx, (k, _) in enumerate(chunks) if k == b"VP8X"), None)
    if vp8x is not None:
        flags_body = bytearray(chunks[vp8x][1])
        if len(flags_body) != 10:
            raise StripError("bad VP8X chunk")
        flags_body[0] &= ~(_VP8X_EXIF | _VP8X_XMP) & 0xFF
        if orientation != 1:
            flags_body[0] |= _VP8X_EXIF
        chunks[vp8x] = (b"VP8X", bytes(flags_body))
    elif orientation != 1:
        # a "simple" file has no room for metadata: promote it to the extended layout
        try:
            with Image.open(io.BytesIO(data)) as im:
                width, height = im.size
                alpha = "A" in im.getbands()
        except Exception as exc:
            raise StripError("cannot read WebP size") from exc
        flags = _VP8X_EXIF | (_VP8X_ALPHA if alpha else 0)
        body = (
            bytes([flags, 0, 0, 0])
            + (width - 1).to_bytes(3, "little")
            + (height - 1).to_bytes(3, "little")
        )
        chunks.insert(0, (b"VP8X", body))
    if orientation != 1:
        chunks.append((b"EXIF", _tiff_with_orientation_only(orientation)))

    payload = b"WEBP" + b"".join(_webp_chunk(k, b) for k, b in chunks)
    return b"RIFF" + struct.pack("<I", len(payload)) + payload


# ---------------------------------------------------------------- entry point


def strip_metadata(data: bytes) -> bytes:
    """Return `data` without metadata, pixel-for-pixel identical. Raises StripError if unsure."""
    kind = sniff_image_type(data[:16])
    if kind is None:
        raise StripError("unsupported file type")
    orientation = _orientation(data)
    cleaned = {
        "image/jpeg": _strip_jpeg,
        "image/png": _strip_png,
        "image/webp": _strip_webp,
    }[kind](data, orientation)
    _verify(data, cleaned)
    return cleaned


def _verify(original: bytes, cleaned: bytes) -> None:
    """The cleaned file must still be a valid picture of the same size and format."""
    try:
        with Image.open(io.BytesIO(original)) as a, Image.open(io.BytesIO(cleaned)) as b:
            same = (a.format, a.size, a.mode) == (b.format, b.size, b.mode)
            b.load()
    except Exception as exc:
        raise StripError("cleaned file does not decode") from exc
    if not same:
        raise StripError("cleaned file differs from the original")
