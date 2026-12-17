"""What the platform accepts as a photo, and what it learns from one.

Ordinary file validation and metadata only: no faces, no identities. A file is accepted only if its
BYTES say it is a JPEG, PNG or WebP (never because of its name or the browser's Content-Type) and
it stays inside the pixel / frame budget. Everything else is refused with a stable, safe code that
the portal can show; the code never contains file content or EXIF values.

Policy table (also in docs/architecture/STORAGE_ARCHITECTURE.md):

    JPEG, PNG, WebP        supported (decoded for real by Pillow)
    HEIC / HEIF            REFUSED explicitly (no decoder shipped: licence + platform review pending)
    Camera RAW             REFUSED explicitly (compatibility assessment only in Phase 6)
    animated WebP / APNG   REFUSED (one still frame per photo)
    SVG, archives, EXE...  REFUSED (not an image we decode; never accepted by extension)
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from PIL import Image, UnidentifiedImageError

ALLOWED_TYPES = {"image/jpeg": "JPEG", "image/png": "PNG", "image/webp": "WEBP"}
FORMAT_TO_TYPE = {v: k for k, v in ALLOWED_TYPES.items()}

# stable code -> message the portal may show to the photographer
MESSAGES = {
    "unsupported_format": "Only JPEG, PNG and WebP photos are supported.",
    "heic_unsupported": "HEIC/HEIF photos are not accepted here. Export them as JPEG, or use the desktop uploader, which converts them on your computer when it can.",
    "raw_unsupported": "Camera RAW files are not accepted here. Export them as JPEG, or use the desktop uploader, which sends the preview image stored inside the RAW file.",
    "type_mismatch": "The file is not the type its name says it is.",
    "empty_file": "The file is empty.",
    "corrupt_image": "The file is damaged or is not a readable image.",
    "too_many_pixels": "The image has more pixels than the platform accepts.",
    "animated_unsupported": "Animated images are not supported. Upload a still photo.",
    "size_mismatch": "The upload did not match the size that was announced. Try again.",
    "digest_mismatch": "The upload was corrupted in transit. Try again.",
    "too_large": "The file is larger than the allowed size.",
    "processing_error": "The photo could not be processed. It can be retried.",
    "duplicate_in_trash": "This photo is already in this event's trash. Restore it from the trash instead.",
    "album_not_found": "The album or folder this photo was meant for no longer exists.",
    "invalid_path": "The folder path is not valid.",
}


class Rejected(ValueError):
    """The input is not a photo we accept. `code` is stable and safe to show."""

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code

    @property
    def message(self) -> str:
        return MESSAGES.get(self.code, MESSAGES["corrupt_image"])


_RAW_EXT = {
    ".cr2",
    ".cr3",
    ".nef",
    ".nrw",
    ".arw",
    ".srf",
    ".sr2",
    ".dng",
    ".orf",
    ".rw2",
    ".raf",
    ".pef",
    ".raw",
    ".rwl",
    ".3fr",
    ".erf",
    ".kdc",
    ".mrw",
    ".x3f",
}
_HEIC_BRANDS = {b"heic", b"heix", b"hevc", b"hevx", b"heim", b"heis", b"mif1", b"msf1", b"heif"}


def sniff(head: bytes) -> str | None:
    """Content type of a SUPPORTED photo from its first bytes, else None."""
    if head.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if head.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return "image/webp"
    return None


def classify_unsupported(head: bytes, filename: str = "", declared_type: str = "") -> str:
    """Why a file is not accepted, as a stable code (HEIC and RAW get their own honest message)."""
    ext = Path(filename).suffix.lower()
    if head[4:8] == b"ftyp" and head[8:12] in _HEIC_BRANDS:
        return "heic_unsupported"
    if ext in (".heic", ".heif") or declared_type in ("image/heic", "image/heif"):
        return "heic_unsupported"
    if (
        head[:4] in (b"II*\x00", b"MM\x00*")  # TIFF container: CR2, NEF, ARW, DNG, ...
        and ext in _RAW_EXT
        or head[4:12] == b"ftypcrx "  # CR3
        or head[:15] == b"FUJIFILMCCD-RAW"
        or head[:4] == b"IIRO"
        or ext in _RAW_EXT
    ):
        return "raw_unsupported"
    return "unsupported_format"


def check_declared(content_type: str, filename: str) -> None:
    """Early, name/type based refusal at upload initiation (HEIC/RAW get their honest message).
    Never an acceptance test: the bytes are checked again at verification."""
    if content_type in ALLOWED_TYPES:
        return
    raise Rejected(classify_unsupported(b"", filename, content_type))


@dataclass(frozen=True)
class ImageFacts:
    format: str  # "JPEG" | "PNG" | "WEBP"
    content_type: str
    width: int
    height: int
    exif_orientation: int | None
    camera_make: str | None
    camera_model: str | None
    captured_at: datetime | None  # camera-local wall clock; the offset is unknown unless stated


def _clean_text(value, limit: int = 64) -> str | None:
    if not isinstance(value, str):
        return None
    cleaned = "".join(ch for ch in value if ch.isprintable()).strip()
    return cleaned[:limit] or None


def _read_exif(im: Image.Image) -> tuple[int | None, str | None, str | None, datetime | None]:
    """The ONLY fields we keep from EXIF: orientation, make, model, capture time. Anything that can
    fail on a hostile file is caught: malformed metadata means 'unknown', never a crash."""
    try:
        exif = im.getexif()
        orientation = exif.get(0x0112)
        orientation = (
            orientation if isinstance(orientation, int) and 1 <= orientation <= 8 else None
        )
        make, model = _clean_text(exif.get(0x010F)), _clean_text(exif.get(0x0110))
        raw = exif.get_ifd(0x8769).get(0x9003) or exif.get(0x0132)
        captured = None
        if raw:
            try:
                captured = datetime.strptime(str(raw).strip(), "%Y:%m:%d %H:%M:%S")
            except ValueError:
                captured = None
        return orientation, make, model, captured
    except Exception:  # noqa: BLE001 - metadata in arbitrary files must never crash validation
        return None, None, None, None


def _structure_ok(path: Path, content_type: str) -> bool:
    """Cheap truncation check without decoding every pixel (the worker does the full decode)."""
    size = path.stat().st_size
    with path.open("rb") as f:
        if content_type == "image/png":
            f.seek(max(0, size - 12))
            return f.read(12)[4:8] == b"IEND"
        if content_type == "image/webp":
            f.seek(4)
            riff = int.from_bytes(f.read(4), "little")
            return riff + 8 <= size  # RIFF length must fit the file (a truncated upload does not)
        f.seek(max(0, size - 65536))  # JPEG: an EOI marker must exist near the end
        return b"\xff\xd9" in f.read()


def inspect_file(path: Path, max_pixels: int, max_frames: int = 1) -> ImageFacts:
    """Validate a staged file and return allow-listed facts. Raises Rejected with a stable code.

    Bounded: only headers are parsed here (Pillow decodes lazily), so a decompression bomb is
    refused on its declared dimensions BEFORE any pixel is decoded."""
    size = path.stat().st_size
    if size == 0:
        raise Rejected("empty_file")
    with path.open("rb") as f:
        head = f.read(32)
    sniffed = sniff(head)
    if sniffed is None:
        raise Rejected(classify_unsupported(head, path.name))
    if not _structure_ok(path, sniffed):
        raise Rejected("corrupt_image")
    try:
        with Image.open(path) as im:
            fmt = im.format or ""
            width, height = im.size
            frames = getattr(im, "n_frames", 1)
            if FORMAT_TO_TYPE.get(fmt) != sniffed:
                raise Rejected("type_mismatch")
            if width < 1 or height < 1 or width * height > max_pixels:
                raise Rejected("too_many_pixels")
            if frames > max_frames:
                raise Rejected("animated_unsupported")
            orientation, make, model, captured = _read_exif(im)
    except Rejected:
        raise
    except (UnidentifiedImageError, OSError, SyntaxError, ValueError, Image.DecompressionBombError):
        raise Rejected("corrupt_image") from None
    return ImageFacts(fmt, sniffed, width, height, orientation, make, model, captured)


def inspect_bytes(data: bytes, max_pixels: int, max_frames: int = 1) -> ImageFacts:
    """Same as `inspect_file` for in-memory bytes (tests and the legacy upload path)."""
    import tempfile

    with tempfile.TemporaryDirectory() as d:
        p = Path(d) / "probe"
        p.write_bytes(data)
        return inspect_file(p, max_pixels, max_frames)


__all__ = [
    "ALLOWED_TYPES",
    "MESSAGES",
    "ImageFacts",
    "Rejected",
    "check_declared",
    "classify_unsupported",
    "inspect_bytes",
    "inspect_file",
    "sniff",
]
