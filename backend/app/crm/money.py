"""Money arithmetic for quotations, contracts and invoices.

Everything is an integer: amounts in the currency's minor unit (paise, cents, yen), quantity in
hundredths, tax and discount in basis points (1 bp = 0.01 %). Rounding is half away from zero, done
once per line, so the same lines always give the same total and a total is always the sum of what is
printed on the lines."""

from __future__ import annotations

from dataclasses import dataclass

from app.models import CRM_CURRENCIES, MAX_CRM_LINES

MAX_AMOUNT = 10**12  # minor units; far above anything real, far below overflow
MAX_QTY_X100 = 10**7


class BadLines(ValueError):
    """The lines are not a valid set of lines."""


def decimals(currency: str) -> int:
    return CRM_CURRENCIES[currency]


def _div_round(numerator: int, denominator: int) -> int:
    """numerator / denominator, rounded half away from zero (denominator > 0)."""
    sign = -1 if numerator < 0 else 1
    return sign * ((abs(numerator) * 2 + denominator) // (2 * denominator))


@dataclass(frozen=True)
class Line:
    description: str
    qty_x100: int
    unit_minor: int
    discount_bp: int
    tax_bp: int
    net_minor: int
    tax_minor: int

    def as_json(self) -> dict:
        return {
            "description": self.description,
            "qty_x100": self.qty_x100,
            "unit_minor": self.unit_minor,
            "discount_bp": self.discount_bp,
            "tax_bp": self.tax_bp,
            "net_minor": self.net_minor,
            "tax_minor": self.tax_minor,
        }


@dataclass(frozen=True)
class Totals:
    lines: list[Line]
    subtotal_minor: int
    tax_minor: int
    total_minor: int


def line_amounts(qty_x100: int, unit_minor: int, discount_bp: int, tax_bp: int) -> tuple[int, int]:
    """(net, tax) of one line. net = qty x unit less the line discount; tax = net x rate."""
    gross = qty_x100 * unit_minor  # in 1/100 of a unit
    net = _div_round(gross * (10_000 - discount_bp), 100 * 10_000)
    tax = _div_round(net * tax_bp, 10_000)
    return net, tax


def _clean(text: str) -> str:
    return " ".join("".join(ch if ch >= " " and ch != "\x7f" else " " for ch in text).split())


def compute(raw_lines: list[dict]) -> Totals:
    """Validate and total a list of `{description, qty_x100, unit_minor, discount_bp, tax_bp}`.
    Raises `BadLines` with a plain message. A flat discount is a line with a negative unit price."""
    if not raw_lines:
        raise BadLines("Add at least one line")
    if len(raw_lines) > MAX_CRM_LINES:
        raise BadLines(f"At most {MAX_CRM_LINES} lines")
    lines: list[Line] = []
    for i, r in enumerate(raw_lines, 1):
        try:
            qty = int(r["qty_x100"])
            unit = int(r["unit_minor"])
            disc = int(r.get("discount_bp", 0))
            tax = int(r.get("tax_bp", 0))
        except (KeyError, TypeError, ValueError):
            raise BadLines(f"Line {i} is incomplete") from None
        desc = _clean(str(r.get("description", "")))[:200]
        if not desc:
            raise BadLines(f"Line {i} needs a description")
        if not 1 <= qty <= MAX_QTY_X100:
            raise BadLines(f"Line {i}: quantity must be above zero")
        if abs(unit) > MAX_AMOUNT:
            raise BadLines(f"Line {i}: the price is too large")
        if not 0 <= disc <= 10_000:
            raise BadLines(f"Line {i}: the discount must be between 0 and 100 %")
        if not 0 <= tax <= 10_000:
            raise BadLines(f"Line {i}: the tax rate must be between 0 and 100 %")
        net, tax_minor = line_amounts(qty, unit, disc, tax)
        lines.append(Line(desc, qty, unit, disc, tax, net, tax_minor))
    subtotal = sum(x.net_minor for x in lines)
    tax_total = sum(x.tax_minor for x in lines)
    total = subtotal + tax_total
    if total < 0:
        raise BadLines("The total cannot be below zero")
    if total > MAX_AMOUNT:
        raise BadLines("The total is too large")
    return Totals(lines, subtotal, tax_total, total)


def format_amount(minor: int, currency: str) -> str:
    """Plain text amount for notifications and CSV, e.g. `INR 1,234.50`. The portal formats its own."""
    d = decimals(currency)
    sign = "-" if minor < 0 else ""
    whole, frac = divmod(abs(minor), 10**d) if d else (abs(minor), 0)
    text = f"{whole:,}" + (f".{frac:0{d}d}" if d else "")
    return f"{sign}{currency} {text}"


def to_major_text(minor: int, currency: str) -> str:
    """Machine-friendly decimal text for CSV (`1234.50`), no thousands separator."""
    d = decimals(currency)
    sign = "-" if minor < 0 else ""
    whole, frac = divmod(abs(minor), 10**d) if d else (abs(minor), 0)
    return f"{sign}{whole}" + (f".{frac:0{d}d}" if d else "")
