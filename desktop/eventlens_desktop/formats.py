"""What the desktop app can read, and how RAW / HEIC files become something the server accepts.

The server takes only JPEG, PNG and WebP. This module never changes that and never touches the
original file:

* JPEG / PNG / WebP are sent as they are.
* Camera RAW: when `rawpy` (LibRaw, LGPL-2.1, a separate DLL) is installed the sensor image is
  developed to a full-size JPEG on this computer (22.6); otherwise, or when that fails for a file,
  the JPEG preview that the camera stored INSIDE the RAW file is extracted (the largest one found).
  The preview is smaller than the sensor image, which the app says plainly. The RAW itself is never
  uploaded.
* HEIC / HEIF: decoded only when the `pillow_heif` package happens to be installed on this
  computer (the app does not bundle or require it: its wheel carries GPL code, an open licence
  decision). Otherwise the file is skipped with an honest message.

The converted copy goes to the app's own cache folder, never next to the original.
"""

from __future__ import annotations

import hashlib
import io
from dataclasses import dataclass
from pathlib import Path

from PIL import Image, ImageOps

from eventlens_desktop import paths

DIRECT_EXT = {".jpg", ".jpeg", ".png", ".webp"}
RAW_EXT = {
    ".cr2", ".cr3", ".crw", ".nef", ".nrw", ".arw", ".srf", ".sr2", ".dng", ".raf", ".orf",
    ".rw2", ".pef", ".srw", ".3fr", ".erf", ".kdc", ".mrw", ".rwl", ".x3f",
}  # fmt: skip
HEIC_EXT = {".heic", ".heif"}
MIN_PREVIEW_SIDE = 400  # a smaller embedded image is a thumbnail, not a photo

Image.MAX_IMAGE_PIXELS = 400_000_000  # decompression-bomb guard for local files too


class Unsupported(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code, self.message = code, message


def kind_of(path: str | Path) -> str | None:
    ext = Path(path).suffix.lower()
    if ext in DIRECT_EXT:
        return "direct"
    if ext in RAW_EXT:
        return "raw"
    if ext in HEIC_EXT:
        return "heic"
    return None


def heic_decoder_available() -> bool:
    try:
        import pillow_heif  # type: ignore[import-not-found]  # noqa: F401

        return True
    except Exception:  # noqa: BLE001
        return False


# ---- JPEG walking -------------------------------------------------------------------------------
def _jpeg_span(data: bytes, start: int) -> tuple[int, int, int] | None:
    """(end, width, height) of the JPEG that starts at `start`, by walking its segments; None when
    it is not a complete, plausible JPEG."""
    n = len(data)
    i = start + 2
    w = h = 0
    while i + 4 <= n:
        if data[i] != 0xFF:
            return None
        marker = data[i + 1]
        if marker == 0xFF:  # fill byte
            i += 1
            continue
        if marker == 0xD9:
            return (i + 2, w, h) if w and h else None
        if marker == 0xDA:  # start of scan: entropy-coded data until the next real marker
            seglen = int.from_bytes(data[i + 2 : i + 4], "big")
            i += 2 + seglen
            while i + 1 < n:
                j = data.find(b"\xff", i)
                if j < 0 or j + 1 >= n:
                    return None
                nxt = data[j + 1]
                if nxt == 0x00 or 0xD0 <= nxt <= 0xD7:
                    i = j + 2
                    continue
                i = j
                break
            else:
                return None
            continue
        if 0xD0 <= marker <= 0xD8 or marker == 0x01:
            i += 2
            continue
        seglen = int.from_bytes(data[i + 2 : i + 4], "big")
        if seglen < 2:
            return None
        if marker in (0xC0, 0xC1, 0xC2) and i + 9 <= n:
            h = int.from_bytes(data[i + 5 : i + 7], "big")
            w = int.from_bytes(data[i + 7 : i + 9], "big")
        i += 2 + seglen
    return None


def extract_embedded_jpeg(data: bytes) -> bytes | None:
    """The largest complete JPEG stored inside `data` (a RAW file), or None."""
    best: tuple[int, bytes] | None = None
    pos = 0
    for _ in range(256):  # a RAW holds a handful; the cap bounds the work on odd files
        s = data.find(b"\xff\xd8\xff", pos)
        if s < 0:
            break
        span = _jpeg_span(data, s)
        if span:
            end, w, h = span
            if best is None or w * h > best[0]:
                best = (w * h, data[s:end])
            pos = end
        else:
            pos = s + 3
    if best is None:
        return None
    blob = best[1]
    try:
        with Image.open(io.BytesIO(blob)) as im:
            im.verify()
    except Exception:  # noqa: BLE001
        return None
    return blob


def raw_preview(path: Path) -> bytes:
    data = path.read_bytes()
    blob = extract_embedded_jpeg(data)
    if blob is None:
        raise Unsupported("raw_no_preview", "No preview image could be found inside this RAW file.")
    with Image.open(io.BytesIO(blob)) as im:
        if max(im.size) < MIN_PREVIEW_SIDE:
            raise Unsupported("raw_preview_small", "The preview inside this RAW file is only a thumbnail.")
    return blob


def raw_decoder_available() -> bool:
    try:
        import rawpy  # type: ignore[import-not-found]  # noqa: F401

        return True
    except Exception:  # noqa: BLE001
        return False


def raw_full_wanted() -> bool:
    """Full-size development is on by default when the decoder is there; the person can switch it off."""
    from eventlens_desktop import store

    return raw_decoder_available() and bool(store.get_setting("raw_full", True))


def raw_developed(path: Path, quality: int = 92) -> bytes:
    """The RAW's sensor image developed to a JPEG (camera white balance, upright). Raises on any
    problem: the caller falls back to the embedded preview."""
    import rawpy  # type: ignore[import-not-found]

    with rawpy.imread(str(path)) as raw:
        rgb = raw.postprocess(use_camera_wb=True, output_bps=8)
    buf = io.BytesIO()
    Image.fromarray(rgb).save(buf, "JPEG", quality=quality)
    return buf.getvalue()


def _heic_image(path: Path) -> Image.Image:
    try:
        import pillow_heif  # type: ignore[import-not-found]
    except Exception:  # noqa: BLE001
        raise Unsupported(
            "heic_no_decoder",
            "HEIC photos cannot be read on this computer (no decoder is installed). "
            "Export them as JPEG first.",
        ) from None
    pillow_heif.register_heif_opener()
    return Image.open(path)


# ---- what the rest of the app uses --------------------------------------------------------------
@dataclass
class Prepared:
    path: Path  # the file whose bytes are uploaded
    filename: str  # the name the server shows
    content_type: str
    converted: bool
    note: str | None = None


def _cache_name(path: Path, size: int, mtime: float, variant: str = "") -> str:
    return hashlib.sha256(f"{path}|{size}|{mtime}|{variant}".encode()).hexdigest()[:24] + ".jpg"


def prepare(path: Path, size: int, mtime: float) -> Prepared:
    """The file to upload for `path`. Raises Unsupported with an honest message when there is none."""
    kind = kind_of(path)
    ext = path.suffix.lower()
    if kind == "direct":
        ctype = {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png", ".webp": "image/webp"}[ext]
        return Prepared(path, path.name, ctype, False)
    if kind is None:
        raise Unsupported("unsupported_format", "This kind of file is not a supported photo.")
    full = kind == "raw" and raw_full_wanted()
    out = paths.converted_dir() / _cache_name(path, size, mtime, "full" if full else "")
    note_full = "RAW: developed to a full-size JPEG on this computer; the RAW file itself is not uploaded."
    note_preview = "RAW: the preview image stored in the file is uploaded, not the RAW itself."
    if not out.exists():
        if kind == "raw":
            blob = None
            if full:
                try:
                    blob = raw_developed(path)
                except Exception:  # noqa: BLE001 - an unsupported camera or a damaged file: use the preview
                    out = paths.converted_dir() / _cache_name(path, size, mtime, "")
                    full = False
            if blob is None:
                if out.exists():
                    return Prepared(out, path.stem + ".jpg", "image/jpeg", True, note_preview)
                blob = raw_preview(path)
            tmp = out.with_suffix(".part")
            tmp.write_bytes(blob)
            tmp.replace(out)
            note = note_full if full else note_preview
        else:
            with _heic_image(path) as im:
                im = ImageOps.exif_transpose(im).convert("RGB")
                tmp = out.with_suffix(".part")
                im.save(tmp, "JPEG", quality=92, format="JPEG")
                tmp.replace(out)
            note = "HEIC: converted to JPEG on this computer before upload."
    else:
        note = (note_full if full else note_preview) if kind == "raw" else "HEIC: converted to JPEG on this computer before upload."
    return Prepared(out, path.stem + ".jpg", "image/jpeg", True, note)


def _taken(exif) -> float | None:
    from datetime import datetime

    try:
        raw = exif.get_ifd(0x8769).get(0x9003) or exif.get(0x0132)
        return datetime.strptime(str(raw)[:19], "%Y:%m:%d %H:%M:%S").timestamp() if raw else None
    except Exception:  # noqa: BLE001 - a missing or odd date is simply unknown
        return None


def open_for_analysis(
    path: Path, max_side: int = 1280
) -> tuple[Image.Image, tuple[int, int], float | None]:
    """A downsized, upright, RGB copy of a photo for culling, the photo's full (upright) size, and
    the time it was taken (EXIF, seconds since the epoch, local clock) when stored. Read-only."""
    kind = kind_of(path)
    if kind == "raw":
        im = Image.open(io.BytesIO(raw_preview(path)))
    elif kind == "heic":
        im = _heic_image(path)
    elif kind == "direct":
        im = Image.open(path)
    else:
        raise Unsupported("unsupported_format", "This kind of file is not a supported photo.")
    with im:
        full = im.size
        exif = im.getexif()
        if exif.get(0x0112, 1) in (5, 6, 7, 8):
            full = (full[1], full[0])
        taken = _taken(exif)
        if im.format == "JPEG":
            im.draft("RGB", (max_side, max_side))  # decode at reduced size: much faster
        im = ImageOps.exif_transpose(im)
        im.load()
        out = im.convert("RGB")
    out.thumbnail((max_side, max_side), Image.Resampling.LANCZOS)
    return out, full, taken
