"""Phase 19: the arithmetic behind quotations, contracts and invoices (integers only, rounded once per
line, half away from zero) and the text forms used on documents and in CSV files."""

from __future__ import annotations

import pytest

from app.crm import docs as crmdocs
from app.crm import money


def L(**over):
    base = {"description": "Wedding coverage", "qty_x100": 100, "unit_minor": 0, "discount_bp": 0, "tax_bp": 0}
    return {**base, **over}


def test_a_plain_line_has_no_rounding_and_no_tax():
    t = money.compute([L(unit_minor=2500000)])
    assert (t.subtotal_minor, t.tax_minor, t.total_minor) == (2500000, 0, 2500000)


def test_discount_then_tax_per_line_and_rounding_is_half_away_from_zero():
    # 50,000.50 less 10 % = 45,000.45 ; 18 % of that is 8,100.081 -> 8,100.08
    t = money.compute([L(unit_minor=5000050, discount_bp=1000, tax_bp=1800)])
    line = t.lines[0]
    assert (line.net_minor, line.tax_minor) == (4500045, 810008)
    assert t.total_minor == 4500045 + 810008
    # 1.5 x 3.33 = 4.995 -> 5.00 (the half goes away from zero), tax 5 % of 500 = 25
    t = money.compute([L(qty_x100=150, unit_minor=333, tax_bp=500)])
    assert (t.lines[0].net_minor, t.lines[0].tax_minor) == (500, 25)


def test_the_total_is_always_the_sum_of_the_printed_lines():
    rows = [
        L(unit_minor=333, qty_x100=100, tax_bp=1800),
        L(unit_minor=333, qty_x100=100, tax_bp=1800),
        L(unit_minor=1001, qty_x100=33, discount_bp=250, tax_bp=1200),
    ]
    t = money.compute(rows)
    assert t.subtotal_minor == sum(x.net_minor for x in t.lines)
    assert t.tax_minor == sum(x.tax_minor for x in t.lines)  # tax is rounded per line, not on the total
    assert t.total_minor == t.subtotal_minor + t.tax_minor


def test_a_flat_discount_is_a_negative_line_and_the_total_cannot_go_below_zero():
    t = money.compute([L(unit_minor=100000), L(description="Early-booking discount", unit_minor=-10000)])
    assert t.total_minor == 90000
    with pytest.raises(money.BadLines, match="below zero"):
        money.compute([L(unit_minor=1000), L(description="Too generous", unit_minor=-2000)])


@pytest.mark.parametrize(
    ("rows", "message"),
    [
        ([], "at least one line"),
        ([L(description="  ")], "needs a description"),
        ([L(qty_x100=0)], "above zero"),
        ([L(discount_bp=10001)], "discount"),
        ([L(tax_bp=-1)], "tax rate"),
        ([L(unit_minor=10**13)], "too large"),
        ([{"description": "x"}], "incomplete"),
    ],
)
def test_bad_lines_are_refused_with_a_plain_message(rows, message):
    with pytest.raises(money.BadLines, match=message):
        money.compute(rows)


def test_line_count_is_capped():
    with pytest.raises(money.BadLines, match="At most"):
        money.compute([L(unit_minor=1)] * (money.MAX_CRM_LINES + 1))


def test_descriptions_are_cleaned_to_one_line():
    t = money.compute([L(description="  Two\n\tphotographers\x00  ", unit_minor=1)])
    assert t.lines[0].description == "Two photographers"


def test_amount_text_follows_the_currency_decimals():
    assert money.format_amount(123450, "INR") == "INR 1,234.50"
    assert money.format_amount(-5, "USD") == "-USD 0.05"
    assert money.format_amount(1234567, "JPY") == "JPY 1,234,567"  # yen have no minor unit
    assert money.to_major_text(123450, "INR") == "1234.50"
    assert money.to_major_text(-5, "JPY") == "-5"


def test_template_variables_are_a_closed_list():
    assert crmdocs.unknown_variables("Dear {{client_name}}, total {{ total }}") == []
    assert crmdocs.unknown_variables("Hi {{clent_name}} {{password}}") == ["clent_name", "password"]
