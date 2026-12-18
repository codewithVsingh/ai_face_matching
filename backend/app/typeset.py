"""Draws text that needs real shaping (Devanagari: vowel signs that move, letters that join) as a mask.

Pillow in this build has no shaping engine, so a Hindi or Marathi name would come out with its marks in
the wrong places. This module shapes each run with HarfBuzz (`uharfbuzz`, MIT) and draws the glyph
outlines itself (`fontTools`, MIT) from the bundled Noto fonts (SIL Open Font License, see
`app/fonts/OFL.txt`). Latin and ₹ use Noto Sans, Devanagari uses Noto Sans Devanagari; a line that
mixes them is split into runs. Used for the photo watermark and for names in a PDF."""

from __future__ import annotations

import functools
from pathlib import Path

import uharfbuzz as hb
from fontTools.pens.basePen import BasePen
from fontTools.ttLib import TTFont
from PIL import Image, ImageDraw

FONT_DIR = Path(__file__).parent / "fonts"
_FILES = {
    ("latin", False): "NotoSans-Regular.ttf",
    ("latin", True): "NotoSans-Bold.ttf",
    ("deva", False): "NotoSansDevanagari-Regular.ttf",
    ("deva", True): "NotoSansDevanagari-Bold.ttf",
}
_SS = 4  # drawn four times larger, then reduced: smooth edges without a rasteriser library


def is_deva(ch: str) -> bool:
    o = ord(ch)
    return 0x0900 <= o <= 0x097F or 0xA8E0 <= o <= 0xA8FF or ch in "\u200c\u200d"


def needs_shaping(text: str) -> bool:
    return any(is_deva(c) for c in text)


def drawable(ch: str) -> bool:
    """A character the bundled fonts can draw (Latin with accents, digits, punctuation, ₹, Devanagari)."""
    o = ord(ch)
    return 0x20 <= o <= 0x24F or is_deva(ch) or ch in "©®™–—‘’“”•·₹"


def runs(text: str) -> list[tuple[str, str]]:
    """Split into ("latin" | "deva", text). Spaces and punctuation go with the run before them."""
    out: list[list[str]] = []
    for ch in text:
        script = "deva" if is_deva(ch) else "latin"
        neutral = ch.isspace() or ch in ".,;:!?-–—()[]/"
        if out and (out[-1][0] == script or (neutral and out)):
            out[-1][1] += ch
        else:
            out.append([script, ch])
    return [(s, t) for s, t in out]


class _Face:
    def __init__(self, path: Path):
        data = path.read_bytes()
        self.hb_font = hb.Font(hb.Face(data))
        self.tt = TTFont(path)
        self.upem = self.tt["head"].unitsPerEm
        self.glyphs = self.tt.getGlyphSet()
        self.order = self.tt.getGlyphOrder()
        self.asc = self.tt["hhea"].ascent
        self.desc = self.tt["hhea"].descent
        self.cache: dict[int, list[list[tuple[float, float]]]] = {}


@functools.lru_cache(maxsize=8)
def _face(script: str, bold: bool) -> _Face:
    return _Face(FONT_DIR / _FILES[(script, bold)])


class _Flatten(BasePen):
    """Outline -> closed polygons (curves cut into short straight pieces)."""

    def __init__(self, glyphs):
        super().__init__(glyphs)
        self.contours: list[list[tuple[float, float]]] = []
        self._cur: list[tuple[float, float]] = []

    def _moveTo(self, pt):
        self._cur = [pt]

    def _lineTo(self, pt):
        self._cur.append(pt)

    def _curveToOne(self, p1, p2, p3):
        p0 = self._cur[-1]
        for i in range(1, 9):
            t = i / 8
            mt = 1 - t
            self._cur.append((
                mt**3 * p0[0] + 3 * mt * mt * t * p1[0] + 3 * mt * t * t * p2[0] + t**3 * p3[0],
                mt**3 * p0[1] + 3 * mt * mt * t * p1[1] + 3 * mt * t * t * p2[1] + t**3 * p3[1],
            ))

    def _qCurveToOne(self, p1, p2):
        p0 = self._cur[-1]
        for i in range(1, 7):
            t = i / 6
            mt = 1 - t
            self._cur.append((mt * mt * p0[0] + 2 * mt * t * p1[0] + t * t * p2[0], mt * mt * p0[1] + 2 * mt * t * p1[1] + t * t * p2[1]))

    def _closePath(self):
        if len(self._cur) > 2:
            self.contours.append(self._cur)
        self._cur = []

    _endPath = _closePath


def _outline(face: _Face, gid: int) -> list[list[tuple[float, float]]]:
    if gid not in face.cache:
        pen = _Flatten(face.glyphs)
        face.glyphs[face.order[gid]].draw(pen)
        face.cache[gid] = pen.contours
    return face.cache[gid]


def _area(poly: list[tuple[float, float]]) -> float:
    return sum(x0 * y1 - x1 * y0 for (x0, y0), (x1, y1) in zip(poly, poly[1:] + poly[:1], strict=True)) / 2


def _shape(face: _Face, text: str) -> list[tuple[int, float, float, float]]:
    buf = hb.Buffer()
    buf.add_str(text)
    buf.guess_segment_properties()
    hb.shape(face.hb_font, buf, {"kern": True, "liga": True})
    return [(i.codepoint, p.x_offset, p.y_offset, p.x_advance) for i, p in zip(buf.glyph_infos, buf.glyph_positions, strict=True)]


def measure(text: str, size_px: float, bold: bool = False) -> float:
    total = 0.0
    for script, part in runs(text):
        face = _face(script, bold)
        total += sum(a for *_x, a in _shape(face, part)) * size_px / face.upem
    return total


def mask(text: str, size_px: int, *, bold: bool = False) -> Image.Image:
    """A grey-level picture of `text` (white on black, 255 = ink) with a small margin, `size_px` tall letters."""
    scale = size_px * _SS
    pad = max(2, size_px // 8) * _SS
    width = int(measure(text, scale, bold)) + 2 * pad + 2
    asc = max(_face(s, bold).asc for s, _ in runs(text) or [("latin", " ")]) * scale / _face("latin", bold).upem
    desc = max(-_face(s, bold).desc for s, _ in runs(text) or [("latin", " ")]) * scale / _face("latin", bold).upem
    height = int(asc + desc) + 2 * pad + 2
    big = Image.new("L", (max(width, 1), max(height, 1)), 0)
    draw = ImageDraw.Draw(big)
    pen_x, base = float(pad), pad + asc
    for script, part in runs(text):
        face = _face(script, bold)
        k = scale / face.upem
        for gid, xo, yo, adv in _shape(face, part):
            polys = [[(pen_x + (x + xo) * k, base - (y + yo) * k) for x, y in c] for c in _outline(face, gid)]
            # TrueType: outer outlines run clockwise (seen with y up), holes the other way. After the flip to
            # picture coordinates an outer outline has a positive area. Ink first, then the holes carved out.
            for p in polys:
                if _area(p) > 0:
                    draw.polygon(p, fill=255)
            for p in polys:
                if _area(p) < 0:
                    draw.polygon(p, fill=0)
            pen_x += adv * k
    return big.resize((max(1, big.width // _SS), max(1, big.height // _SS)), Image.Resampling.LANCZOS)
