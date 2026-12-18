"""Orders, invoices, GST split, credit notes and what a payment does.

An invoice starts as an unnumbered ORDER (`open`). When it is paid it gets the next number of the
Indian financial year (April to March) under an advisory lock, so numbers have no gaps, and it is then
frozen: a mistake is fixed with a credit note, never an edit. Amounts are whole paise, GST is added on
top of the price. This is NOT a certified tax invoice until the supplier details are set and a
chartered accountant has reviewed the layout (open decision D19)."""

from __future__ import annotations

import calendar
import math
import uuid
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.billing import catalog, keepsake
from app.config import get_settings
from app.models import (
    BillingInvoice,
    BillingProfile,
    Event,
    EventPass,
    Organization,
    PlatformSetting,
    Subscription,
)

IST = ZoneInfo("Asia/Kolkata")
_B36 = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"
VALID_STATE_CODES = {f"{n:02d}" for n in range(1, 39)} | {"97", "99"}


# ---- GSTIN, financial year, GST --------------------------------------------------------------


def valid_gstin(gstin: str) -> bool:
    """Format and check character of a 15-character GSTIN. A well-formed number is not proof that
    the business exists: nothing is looked up."""
    g = (gstin or "").strip().upper()
    if len(g) != 15 or any(c not in _B36 for c in g) or g[:2] not in VALID_STATE_CODES:
        return False
    if not (g[2:7].isalpha() and g[7:11].isdigit() and g[11].isalpha() and g[13] == "Z"):
        return False
    total = 0
    for i, c in enumerate(g[:14]):
        v = _B36.index(c) * (1 if i % 2 == 0 else 2)
        total += v // 36 + v % 36
    return _B36[(36 - total % 36) % 36] == g[14]


def gstin_state(gstin: str | None) -> str | None:
    return gstin[:2] if gstin and len(gstin) >= 2 and gstin[:2] in VALID_STATE_CODES else None


def fy_of(when: datetime) -> str:
    d = when.astimezone(IST)
    start = d.year if d.month >= 4 else d.year - 1
    return f"{start}-{(start + 1) % 100:02d}"


def gst_split(
    subtotal_paise: int, rate_percent: int, supplier_state: str | None, customer_state: str | None
) -> tuple[int, int, int]:
    """(cgst, sgst, igst) in paise. Same state on both sides: CGST and SGST each half of the tax;
    otherwise (or when either state is unknown) IGST for the whole tax. Tax is rounded half up."""
    tax = (subtotal_paise * rate_percent * 2 + 100) // 200  # round half up of subtotal*rate/100
    if supplier_state and customer_state and supplier_state == customer_state:
        cgst = tax // 2
        return cgst, tax - cgst, 0
    return 0, 0, tax


def add_months(when: datetime, months: int) -> datetime:
    m = when.month - 1 + months
    year, month = when.year + m // 12, m % 12 + 1
    day = min(when.day, calendar.monthrange(year, month)[1])
    return when.replace(year=year, month=month, day=day)


# ---- settings and snapshots ---------------------------------------------------------------------


def platform_settings(db: Session) -> PlatformSetting:
    row = db.get(PlatformSetting, 1)
    if row is None:
        row = PlatformSetting(id=1)
        db.add(row)
        db.flush()
    return row


def supplier_snapshot(ps: PlatformSetting) -> dict:
    return {
        "name": ps.supplier_name,
        "gstin": ps.supplier_gstin,
        "address": ps.supplier_address,
        "state_code": ps.supplier_state_code or gstin_state(ps.supplier_gstin),
        "sac": ps.sac_code,
        "footer": ps.invoice_footer,
        "certified": bool(ps.supplier_name and ps.supplier_gstin and ps.supplier_address),
    }


def customer_snapshot(db: Session, org: Organization) -> dict:
    bp = db.get(BillingProfile, org.id)
    return {
        "name": (bp.legal_name if bp and bp.legal_name else org.name),
        "gstin": bp.gstin if bp else None,
        "address": bp.address if bp else None,
        "state_code": (bp.state_code or gstin_state(bp.gstin)) if bp else None,
        "email": bp.billing_email if bp else None,
    }


# ---- building an order ------------------------------------------------------------------------------


def _totals(db: Session, lines: list[dict], supplier: dict, customer: dict) -> dict:
    subtotal = sum(line["amount_paise"] for line in lines)
    cgst, sgst, igst = gst_split(
        subtotal, get_settings().gst_rate_percent, supplier.get("state_code"), customer.get("state_code")
    )
    return {
        "subtotal_paise": subtotal, "cgst_paise": cgst, "sgst_paise": sgst, "igst_paise": igst,
        "total_paise": subtotal + cgst + sgst + igst,
    }


def new_order(
    db: Session,
    org: Organization,
    *,
    kind: str,
    lines: list[dict],
    purchase: dict,
    created_by: uuid.UUID | None,
) -> BillingInvoice:
    ps = platform_settings(db)
    supplier, customer = supplier_snapshot(ps), customer_snapshot(db, org)
    inv = BillingInvoice(
        id=uuid.uuid4(), org_id=org.id, series="INV", kind=kind, state="open", lines=lines,
        customer=customer, supplier=supplier, purchase=purchase, created_by=created_by,
        **_totals(db, lines, supplier, customer),
    )
    db.add(inv)
    db.flush()
    return inv


def line(description: str, quantity: int, unit_paise: int) -> dict:
    return {
        "description": description, "quantity": quantity, "unit_paise": unit_paise,
        "amount_paise": quantity * unit_paise,
    }


def subscription_order(
    db: Session,
    org: Organization,
    plan_key: str,
    cycle: str,
    *,
    extra_frames: int = 0,
    extra_seats: int = 0,
    created_by: uuid.UUID | None = None,
) -> BillingInvoice:
    plan = catalog.get_plan(db, plan_key)
    if plan is None or not plan.active or plan.kind != "paid":
        raise ValueError("plan_not_for_sale")
    price = (plan.prices or {}).get(cycle)
    if not price:
        raise ValueError("cycle_not_available")
    months = catalog.CYCLE_MONTHS[cycle]
    lines = [line(f"{plan.name} plan, {catalog.CYCLE_LABELS[cycle].lower()}", 1, price)]
    if extra_frames:
        lines.append(
            line(
                f"Extra Frames ({catalog.FRAMES_PER_UNIT:,} each) for {months} month"
                f"{'s' if months > 1 else ''}",
                extra_frames, catalog.ADDON_UNIT_PAISE["frames"] * months,
            )
        )
    if extra_seats:
        lines.append(
            line(
                f"Studio seat for {months} month{'s' if months > 1 else ''}",
                extra_seats, catalog.ADDON_UNIT_PAISE["seats"] * months,
            )
        )
    purchase = {
        "type": "subscription", "plan": plan_key, "cycle": cycle,
        "extra_frames": extra_frames, "extra_seats": extra_seats,
    }
    return new_order(db, org, kind="subscription", lines=lines, purchase=purchase, created_by=created_by)


def prorated(unit_month_paise: int, qty: int, sub: Subscription, now: datetime) -> int:
    """What `qty` add-on units cost for the rest of the current period (days left of 30-day months,
    rounded up, never more than the whole period)."""
    if not sub.period_end or not sub.cycle:
        return 0
    days_left = max(math.ceil((sub.period_end - now).total_seconds() / 86400), 0)
    cap_days = catalog.CYCLE_MONTHS[sub.cycle] * 30
    return math.ceil(unit_month_paise * qty * min(days_left, cap_days) / 30)


def addon_order(
    db: Session, org: Organization, sub: Subscription, what: str, qty: int, created_by: uuid.UUID | None
) -> BillingInvoice:
    now = datetime.now(UTC)
    amount = prorated(catalog.ADDON_UNIT_PAISE[what], qty, sub, now)
    if amount <= 0:
        raise ValueError("no_period_left")
    label = "Extra Frames" if what == "frames" else "Studio seat"
    until = sub.period_end.astimezone(IST).strftime("%d %b %Y") if sub.period_end else ""
    lines = [
        {
            "description": f"{label} x{qty}, from today to {until}", "quantity": 1,
            "unit_paise": amount, "amount_paise": amount,
        }
    ]
    return new_order(
        db, org, kind="addon", lines=lines,
        purchase={"type": "addon", "what": what, "qty": qty}, created_by=created_by,
    )


def event_addon_order(
    db: Session, org: Organization, what: str, event: Event, created_by: uuid.UUID | None
) -> BillingInvoice:
    """22.5: an add-on for one event (the Keepsake Extension or the Sponsor Strip)."""
    if what == "keepsake" and keepsake.closes_at(db, event) is None:
        raise ValueError("nothing_to_extend")
    if what == "sponsor" and keepsake.sponsors_allowed(db, event):
        raise ValueError("already_has_sponsors")
    label, price = catalog.EVENT_ADDONS[what]
    return new_order(
        db, org, kind="addon", lines=[line(f"{label}: {event.name}", 1, price)],
        purchase={"type": "event_addon", "what": what, "event_id": str(event.id)}, created_by=created_by,
    )


def pass_order(
    db: Session, org: Organization, sku: str, created_by: uuid.UUID | None
) -> BillingInvoice:
    s = catalog.PASS_SKUS.get(sku)
    if s is None:
        raise ValueError("unknown_pass")
    lines = [line(f"{s.label} ({s.frames:,} photos, live {s.valid_days} days)", 1, s.price_paise)]
    return new_order(
        db, org, kind="event_pass", lines=lines, purchase={"type": "pass", "sku": sku},
        created_by=created_by,
    )


def manual_order(
    db: Session,
    org: Organization,
    lines: list[dict],
    *,
    reason: str | None = None,
    created_by: uuid.UUID | None = None,
) -> BillingInvoice:
    """Custom manual charge / invoice created by a platform administrator."""
    ps = platform_settings(db)
    supplier, customer = supplier_snapshot(ps), customer_snapshot(db, org)
    inv = BillingInvoice(
        id=uuid.uuid4(),
        org_id=org.id,
        series="INV",
        kind="manual",
        state="open",
        lines=lines,
        customer=customer,
        supplier=supplier,
        purchase={"type": "manual"},
        reason=reason,
        created_by=created_by,
        **_totals(db, lines, supplier, customer),
    )
    db.add(inv)
    db.flush()
    return inv


# ---- paying ----------------------------------------------------------------------------------------


def _next_number(db: Session, series: str, fy: str) -> tuple[int, str]:
    db.execute(text("SELECT pg_advisory_xact_lock(hashtext(:k))"), {"k": f"billing_invoice:{series}:{fy}"})
    seq = (
        db.scalar(
            select(func.coalesce(func.max(BillingInvoice.seq), 0)).where(
                BillingInvoice.series == series, BillingInvoice.fy == fy
            )
        )
        or 0
    ) + 1
    return seq, f"EL/{series}/{fy}/{seq:06d}"


def apply_purchase(db: Session, inv: BillingInvoice, now: datetime) -> None:
    p = inv.purchase or {}
    kind = p.get("type")
    if kind == "subscription":
        sub = db.get(Subscription, inv.org_id)
        renewal = (
            sub is not None
            and sub.plan_key == p["plan"]
            and sub.state in ("active", "past_due")
            and sub.period_end is not None
            and sub.period_end > now - timedelta(days=30)
        )
        start = sub.period_end if renewal and sub.period_end > now else now
        end = add_months(start, catalog.CYCLE_MONTHS[p["cycle"]])
        if sub is None:
            sub = Subscription(org_id=inv.org_id, plan_key=p["plan"])
            db.add(sub)
        sub.plan_key, sub.cycle, sub.state = p["plan"], p["cycle"], "active"
        sub.period_start, sub.period_end, sub.grace_until = start, end, None
        sub.cancel_at_period_end, sub.complimentary = False, False
        sub.extra_frames, sub.extra_seats = int(p.get("extra_frames", 0)), int(p.get("extra_seats", 0))
        sub.provider, sub.updated_at, sub.dunning_step = inv.provider, now, 0
    elif kind == "addon":
        sub = db.get(Subscription, inv.org_id)
        if sub is not None:
            if p["what"] == "frames":
                sub.extra_frames += int(p["qty"])
            else:
                sub.extra_seats += int(p["qty"])
            sub.updated_at = now
    elif kind == "event_addon":
        event = db.get(Event, uuid.UUID(p["event_id"]))
        if event is not None and event.org_id == inv.org_id:
            if p["what"] == "sponsor":
                event.sponsor_strip = True
            else:
                until = keepsake.closes_at(db, event)
                event.keepsake_extended_until = max(until or now, now) + timedelta(days=keepsake.EXTENSION_DAYS)
                event.keepsake_warned_at = None
    elif kind == "pass":
        s = catalog.PASS_SKUS[p["sku"]]
        for _ in range(s.count):
            db.add(
                EventPass(
                    org_id=inv.org_id, kind=s.kind, frames=s.frames, valid_days=s.valid_days,
                    bought_at=now, activate_by=now + timedelta(days=catalog.PASS_ACTIVATE_WITHIN_DAYS),
                    invoice_id=inv.id,
                )
            )
    db.flush()


def mark_paid(
    db: Session,
    inv: BillingInvoice,
    *,
    method: str,
    payment_ref: str | None = None,
    channel: str | None = None,
    payment_details: dict | None = None,
    collected_by: uuid.UUID | None = None,
    now: datetime | None = None,
    apply: bool = True,
) -> bool:
    """Number the invoice, freeze it, and do what it paid for. Returns False when it was already
    paid (a replayed webhook) or can no longer be paid (voided)."""
    now = now or datetime.now(UTC)
    if inv.state != "open":
        return False
    inv.fy = fy_of(now)
    inv.seq, inv.number = _next_number(db, "INV", inv.fy)
    inv.state, inv.paid_at, inv.paid_method = "paid", now, method
    inv.provider_payment_ref = payment_ref
    inv.payment_channel = channel or ("gateway" if method == "gateway" else "other")
    inv.payment_details = dict(payment_details or {})
    inv.collected_by = collected_by
    db.flush()
    if apply:  # False: money that should not have been taken is recorded, and gives nothing
        apply_purchase(db, inv, now)
    return True


def void_order(db: Session, inv: BillingInvoice, reason: str) -> bool:
    """Cancel an unpaid order (no number was ever used)."""
    if inv.state != "open":
        return False
    inv.state, inv.voided_at, inv.reason = "void", datetime.now(UTC), reason
    db.flush()
    return True


def credited_paise(db: Session, inv: BillingInvoice) -> int:
    return int(
        db.scalar(
            select(func.coalesce(func.sum(BillingInvoice.total_paise), 0)).where(
                BillingInvoice.credit_note_of == inv.id
            )
        )
        or 0
    )


def _split(db: Session, inv: BillingInvoice, amount: int) -> dict:
    """How much of each part of `inv` a credit of `amount` takes back. The last credit takes exactly
    what is left, so the credit notes of an invoice always add up to it."""
    parts = ("subtotal_paise", "cgst_paise", "sgst_paise", "igst_paise")
    done = db.execute(
        select(*[func.coalesce(func.sum(getattr(BillingInvoice, k)), 0) for k in parts]).where(
            BillingInvoice.credit_note_of == inv.id
        )
    ).one()
    left = {k: getattr(inv, k) - int(v) for k, v in zip(parts, done, strict=True)}
    if amount >= sum(left.values()):
        return {**left, "total_paise": sum(left.values())}
    out = {k: min(left[k], (amount * getattr(inv, k) + inv.total_paise // 2) // inv.total_paise) for k in parts[1:]}
    out["subtotal_paise"] = amount - sum(out.values())
    return {**out, "total_paise": amount}


def credit_note(
    db: Session, inv: BillingInvoice, reason: str, admin_id: uuid.UUID | None, *, amount_paise: int | None = None
) -> BillingInvoice | None:
    """A credit note for a paid invoice: all of what is left, or `amount_paise` of it (GST included).
    It is a financial record only: it does not by itself end a plan or move money."""
    if inv.state != "paid" or inv.series != "INV" or inv.voided_at is not None:
        return None
    left = inv.total_paise - credited_paise(db, inv)
    amount = left if amount_paise is None else amount_paise
    if amount <= 0 or amount > left:
        return None
    now = datetime.now(UTC)
    fy = fy_of(now)
    seq, number = _next_number(db, "CN", fy)
    figures = _split(db, inv, amount)
    full = amount == inv.total_paise
    lines = inv.lines if full else [
        {"description": f"Part refund of invoice {inv.number}", "quantity": 1,
         "unit_paise": figures["subtotal_paise"], "amount_paise": figures["subtotal_paise"]}
    ]
    cn = BillingInvoice(
        id=uuid.uuid4(), org_id=inv.org_id, series="CN", fy=fy, seq=seq, number=number,
        kind="credit_note", state="paid", lines=lines, customer=inv.customer, supplier=inv.supplier,
        credit_note_of=inv.id, paid_at=now, paid_method="credit_note",
        payment_channel=inv.payment_channel, collected_by=admin_id, reason=reason,
        created_by=admin_id, **figures,
    )
    db.add(cn)
    db.flush()
    if amount == left:
        inv.voided_at = now  # nothing of it is left
    db.flush()
    return cn


_ADMIN_ONLY_PAYMENT_KEYS = {"notes", "payer_contact", "account_last4", "branch"}


def _sanitized_payment_details(details: dict | None, *, include_admin_fields: bool) -> dict:
    if not details:
        return {}
    if include_admin_fields:
        return dict(details)
    return {k: v for k, v in details.items() if k not in _ADMIN_ONLY_PAYMENT_KEYS}


def invoice_out(inv: BillingInvoice, *, include_admin_fields: bool = False) -> dict:
    out = {
        "id": str(inv.id), "number": inv.number, "series": inv.series, "kind": inv.kind,
        "state": "void" if inv.state == "void" else ("credited" if inv.voided_at else inv.state),
        "lines": inv.lines, "subtotal_paise": inv.subtotal_paise, "cgst_paise": inv.cgst_paise,
        "sgst_paise": inv.sgst_paise, "igst_paise": inv.igst_paise, "total_paise": inv.total_paise,
        "customer": inv.customer, "supplier": inv.supplier, "paid_at": inv.paid_at,
        "paid_method": inv.paid_method,
        "payment_channel": inv.payment_channel,
        "payment_ref": inv.provider_payment_ref,
        "payment_details": _sanitized_payment_details(
            inv.payment_details, include_admin_fields=include_admin_fields
        ),
        "created_at": inv.created_at,
        "credit_note_of": str(inv.credit_note_of) if inv.credit_note_of else None,
        "reason": inv.reason,
        "simulated": inv.provider == "fake",  # a practice payment: no money moved
    }
    if include_admin_fields:
        out["collected_by"] = str(inv.collected_by) if inv.collected_by else None
    return out
