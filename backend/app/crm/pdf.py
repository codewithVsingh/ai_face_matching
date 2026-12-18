"""22.7: a quotation, contract or invoice as a PDF (P19-9), built when asked and never stored.

Plain A4, the studio's name and logo, the client's details as they were when it was issued, the lines,
the totals, the text and the payment instructions. Latin text and ₹ are real PDF text (Noto Sans,
embedded). A line with Devanagari is drawn as a picture of the shaped letters (`app.typeset`), because
the PDF library cannot join them; it looks right but cannot be selected."""

from __future__ import annotations

import contextlib
import io
import re
from datetime import date

from PIL import Image
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas
from sqlalchemy.orm import Session

from app import typeset
from app.crm import docs as crmdocs
from app.crm import money
from app.models import CrmDoc, Organization

W, H = 595.27, 841.89  # A4 in points
MARGIN = 48
KIND = {"quote": "Quotation", "contract": "Contract", "invoice": "Invoice"}
_REGISTERED = False


def _fonts() -> None:
    global _REGISTERED
    if not _REGISTERED:
        pdfmetrics.registerFont(TTFont("NotoSans", str(typeset.FONT_DIR / "NotoSans-Regular.ttf")))
        pdfmetrics.registerFont(TTFont("NotoSans-Bold", str(typeset.FONT_DIR / "NotoSans-Bold.ttf")))
        _REGISTERED = True


def file_name(d: CrmDoc) -> str:
    base = re.sub(r"[^A-Za-z0-9._-]+", "-", d.number or KIND.get(d.kind, "document")).strip("-") or "document"
    return f"{base}.pdf"


def _plain(text: str) -> str:
    """Only what the page itself would show: no control characters."""
    return re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", "", text or "")


class _Page:
    def __init__(self, c: canvas.Canvas):
        self.c, self.y = c, H - MARGIN

    def width(self, text: str, size: float, bold: bool = False) -> float:
        if typeset.needs_shaping(text):
            return typeset.measure(text, size, bold)
        return pdfmetrics.stringWidth(text, "NotoSans-Bold" if bold else "NotoSans", size)

    def text(self, x: float, y: float, text: str, size: float = 10, *, bold: bool = False, right: bool = False) -> None:
        if not text:
            return
        w = self.width(text, size, bold)
        left = x - w if right else x
        if typeset.needs_shaping(text):
            scale = 4
            img = typeset.mask(text, int(size * scale), bold=bold)
            black = Image.new("RGB", img.size, (0, 0, 0))
            black.putalpha(img)
            buf = io.BytesIO()
            black.save(buf, "PNG")
            buf.seek(0)
            self.c.drawImage(ImageReader(buf), left - max(2, int(size * scale) // 8) / scale, y - size * 0.3, img.width / scale, img.height / scale, mask="auto")
        else:
            self.c.setFont("NotoSans-Bold" if bold else "NotoSans", size)
            self.c.drawString(left, y, text)

    def wrap(self, text: str, size: float, max_w: float, bold: bool = False) -> list[str]:
        lines: list[str] = []
        for para in _plain(text).split("\n"):
            cur = ""
            for word in para.split(" "):
                trial = f"{cur} {word}".strip()
                if cur and self.width(trial, size, bold) > max_w:
                    lines.append(cur)
                    cur = word
                else:
                    cur = trial
            lines.append(cur)
        return lines

    def need(self, space: float) -> None:
        if self.y - space < MARGIN:
            self.c.showPage()
            self.y = H - MARGIN

    def paragraph(self, text: str, size: float = 10, *, bold: bool = False, gap: float = 3, max_w: float = W - 2 * MARGIN) -> None:
        for ln in self.wrap(text, size, max_w, bold):
            self.need(size + gap)
            self.y -= size + gap
            self.text(MARGIN, self.y, ln, size, bold=bold)


def _day(d: date | None) -> str:
    return f"{d.day} {d.strftime('%B %Y')}" if d else ""


def build(db: Session, d: CrmDoc) -> bytes:
    _fonts()
    org = db.get(Organization, d.org_id)
    snap = d.client_snapshot or {}
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=(W, H), pageCompression=1)
    c.setTitle(_plain(f"{KIND.get(d.kind, 'Document')} {d.number or ''}".strip())[:120])
    c.setAuthor(_plain(org.name if org else "")[:120])
    p = _Page(c)

    top = p.y
    if org is not None and org.logo_data:
        with contextlib.suppress(Exception):  # a logo that cannot be read is left out, the rest is still made
            img = ImageReader(io.BytesIO(org.logo_data))
            iw, ih = img.getSize()
            h = 40.0
            w = min(h * iw / ih, 140)
            c.drawImage(img, MARGIN, top - h, w, h, mask="auto", preserveAspectRatio=True)
            p.y = top - h - 6
    p.y -= 14
    p.text(MARGIN, p.y, org.name if org else "", 16, bold=True)
    p.text(W - MARGIN, p.y, KIND.get(d.kind, "Document").upper(), 16, bold=True, right=True)
    p.y -= 16
    p.text(W - MARGIN, p.y, d.number or "", 11, right=True)
    p.y -= 28

    left_y = p.y
    p.text(MARGIN, p.y, "Billed to" if d.kind == "invoice" else "Prepared for", 8.5)
    p.y -= 13
    p.text(MARGIN, p.y, snap.get("name") or "", 11, bold=True)
    for extra in (snap.get("address"), f"Tax no.: {snap['tax_id']}" if snap.get("tax_id") else None):
        for ln in p.wrap(extra or "", 9.5, 250):
            if ln:
                p.y -= 12
                p.text(MARGIN, p.y, ln, 9.5)
    right_y = left_y
    for label, value in (("Issued", _day(d.issued_on)), ("Due" if d.kind == "invoice" else ("Valid until" if d.kind == "quote" else ""), _day(d.due_on))):
        if label and value:
            p.text(W - MARGIN - 160, right_y, label, 9)
            p.text(W - MARGIN, right_y, value, 9.5, right=True)
            right_y -= 13
    p.y = min(p.y, right_y) - 22

    p.paragraph(d.title, 12, bold=True, gap=4)
    p.y -= 16

    if d.lines:
        cols = {"desc": MARGIN, "qty": 340, "unit": 410, "tax": 458, "amt": W - MARGIN}
        p.need(30)
        p.text(cols["desc"], p.y, "Description", 8.5, bold=True)
        p.text(cols["qty"], p.y, "Qty", 8.5, bold=True, right=True)
        p.text(cols["unit"], p.y, "Price", 8.5, bold=True, right=True)
        p.text(cols["tax"], p.y, "Tax", 8.5, bold=True, right=True)
        p.text(cols["amt"], p.y, "Amount", 8.5, bold=True, right=True)
        p.y -= 5
        c.line(MARGIN, p.y, W - MARGIN, p.y)
        for ln in d.lines:
            desc = p.wrap(ln["description"], 9.5, 270)
            p.need(13 * len(desc) + 6)
            p.y -= 14
            first = p.y
            for i, part in enumerate(desc):
                p.text(cols["desc"], first - 12 * i, part, 9.5)
            p.text(cols["qty"], first, f"{ln['qty_x100'] / 100:g}", 9.5, right=True)
            p.text(cols["unit"], first, money.to_major_text(ln["unit_minor"], d.currency), 9.5, right=True)
            p.text(cols["tax"], first, f"{ln['tax_bp'] / 100:g}%" if ln["tax_bp"] else "", 9.5, right=True)
            p.text(cols["amt"], first, money.to_major_text(ln["net_minor"] + ln["tax_minor"], d.currency), 9.5, right=True)
            p.y = first - 12 * (len(desc) - 1) - 2
        p.y -= 6
        c.line(MARGIN, p.y, W - MARGIN, p.y)
        for label, minor, bold in (("Subtotal", d.subtotal_minor, False), ("Tax", d.tax_minor, False), ("Total", d.total_minor, True)):
            p.need(18)
            p.y -= 15
            p.text(cols["unit"] + 20, p.y, label, 10, bold=bold)
            p.text(cols["amt"], p.y, money.format_amount(minor, d.currency), 10, bold=bold, right=True)
        if d.kind == "invoice":
            paid = crmdocs.paid_of(db, d.id)
            if paid:
                p.y -= 15
                p.text(cols["unit"] + 20, p.y, "Paid", 10)
                p.text(cols["amt"], p.y, money.format_amount(paid, d.currency), 10, right=True)
                p.y -= 15
                p.text(cols["unit"] + 20, p.y, "Balance", 10, bold=True)
                p.text(cols["amt"], p.y, money.format_amount(d.total_minor - paid, d.currency), 10, bold=True, right=True)
        p.y -= 10

    if d.body:
        p.y -= 6
        p.paragraph(d.body, 9.5, gap=3)
    if d.kind == "invoice" and d.payment_instructions:
        p.y -= 10
        p.need(30)
        p.paragraph("How to pay", 10, bold=True)
        p.paragraph(d.payment_instructions, 9.5)
    if d.decision:
        p.y -= 10
        words = {"accepted": "Accepted", "declined": "Declined", "agreed": "Agreed"}[d.decision]
        who = f" by {d.decided_name}" if d.decided_name else ""
        when = f" on {_day(d.decided_at.date())}" if d.decided_at else ""
        p.paragraph(f"{words}{who}{when}. A typed name and a time, not a certified electronic signature.", 9)
    if d.text_sha256:
        p.y -= 6
        p.paragraph(f"Fingerprint of the text when it was issued: {d.text_sha256}", 7.5)
    c.showPage()
    c.save()
    return buf.getvalue()
