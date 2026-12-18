"""Automatic payment of a workspace's plan (22.4). The gateway holds the mandate; every charge it
reports gets its own GST invoice for exactly the amounts agreed when it was set up. Turning it off
takes effect at once at the gateway: the period already paid for stays."""

from __future__ import annotations

import logging
import uuid
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.billing import catalog, gateway, invoices
from app.models import BillingInvoice, GatewayPlan, GatewaySubscription, Organization, Subscription

log = logging.getLogger("afm.billing")

# billing cycle -> (gateway period, every, how many charges the mandate allows: about ten years)
PERIODS = {
    "monthly": ("monthly", 1, 120), "quarterly": ("monthly", 3, 40),
    "half_yearly": ("monthly", 6, 20), "annual": ("yearly", 1, 10),
}
LIVE = ("active", "retrying")  # a charge is expected
OPEN = ("created", "active", "retrying", "halted", "cancel_pending")  # not finished with yet
# above this, Indian banks ask for approval on every charge and UPI autopay is refused (RBI rules)
ASK_EVERY_TIME_PAISE = 1_500_000


def current(db: Session, org_id: uuid.UUID) -> GatewaySubscription | None:
    """The mandate that matters now: a charging or halted one first, else the newest one."""
    rows = db.scalars(
        select(GatewaySubscription)
        .where(GatewaySubscription.org_id == org_id, GatewaySubscription.state.in_((*LIVE, "halted")))
        .order_by(GatewaySubscription.created_at.desc())
    ).all()
    return next((r for r in rows if r.state in LIVE), rows[0] if rows else None)


def is_live(db: Session, org_id: uuid.UUID) -> bool:
    sub = current(db, org_id)
    return sub is not None and sub.state in LIVE


def _plan_ref(db: Session, gw: gateway.Gateway, cycle: str, amount: int, name: str) -> str:
    period, every, _count = PERIODS[cycle]
    row = db.scalar(
        select(GatewayPlan).where(
            GatewayPlan.provider == gw.name, GatewayPlan.period == period,
            GatewayPlan.every == every, GatewayPlan.amount_paise == amount,
        )
    )
    if row is None:
        ref = gw.create_plan(period=period, every=every, amount_paise=amount, name=name)
        row = GatewayPlan(provider=gw.name, period=period, every=every, amount_paise=amount, ref=ref)
        db.add(row)
        db.flush()
    return row.ref


def start(
    db: Session, gw: gateway.Gateway, inv: BillingInvoice, *, created_by: uuid.UUID | None,
    start_at: datetime | None = None,
) -> tuple[GatewaySubscription, dict]:
    """Set up a mandate for what `inv` buys. With `start_at` the first charge comes then; without it
    the first charge is now. The caller decides what to do with `inv` and commits."""
    purchase = inv.purchase
    plan = catalog.get_plan(db, purchase["plan"])
    plan_ref = _plan_ref(db, gw, purchase["cycle"], inv.total_paise, f"{plan.name} ({purchase['cycle']})")
    order = gw.create_subscription(
        plan_ref=plan_ref, total_count=PERIODS[purchase["cycle"]][2], start_at=start_at,
        notes={"workspace": str(inv.org_id)},
    )
    row = GatewaySubscription(
        org_id=inv.org_id, provider=gw.name, ref=order.ref, purchase=purchase, lines=inv.lines,
        amounts={k: getattr(inv, f"{k}_paise") for k in ("subtotal", "cgst", "sgst", "igst", "total")},
        created_by=created_by,
    )
    db.add(row)
    db.flush()
    return row, {**order.checkout, "amount_paise": inv.total_paise}


def invoice_for_charge(db: Session, row: GatewaySubscription) -> BillingInvoice:
    """A new order for one charge, with the figures agreed at set-up."""
    org = db.get(Organization, row.org_id)
    inv = invoices.new_order(
        db, org, kind="subscription", lines=row.lines, purchase=row.purchase, created_by=row.created_by
    )
    for part, value in row.amounts.items():
        setattr(inv, f"{part}_paise", value)
    inv.provider, inv.provider_order_ref = row.provider, row.ref
    db.flush()
    return inv


def stop(db: Session, org_id: uuid.UUID, *, keep_ref: str | None = None) -> int:
    """Mark every mandate of the workspace (except `keep_ref`) to be cancelled. `flush_cancels` does
    the call; if the gateway does not answer, the worker tries again."""
    n = 0
    for row in db.scalars(
        select(GatewaySubscription).where(
            GatewaySubscription.org_id == org_id, GatewaySubscription.state.in_(OPEN)
        )
    ):
        if row.ref != keep_ref:
            row.state, row.updated_at = "cancel_pending", datetime.now(UTC)
            n += 1
    db.flush()
    return n


def flush_cancels(db: Session, org_id: uuid.UUID | None = None) -> int:
    """Tell the gateway about mandates waiting to be cancelled. Returns how many are now cancelled."""
    q = select(GatewaySubscription).where(GatewaySubscription.state == "cancel_pending")
    if org_id is not None:
        q = q.where(GatewaySubscription.org_id == org_id)
    done = 0
    for row in db.scalars(q.limit(100)).all():
        gw = gateway.get_gateway(row.provider)
        if gw is None:
            continue
        try:
            gw.cancel_subscription(row.ref)
        except gateway.GatewayError as exc:
            if exc.code != "gateway_refused":  # refused: it is already over at the gateway
                log.warning("could not cancel a gateway mandate (%s); will try again", exc.code)
                continue
        row.state, row.updated_at = "cancelled", datetime.now(UTC)
        done += 1
    db.flush()
    return done


def describe(db: Session, org_id: uuid.UUID, sub: Subscription | None) -> dict:
    row = current(db, org_id)
    total = row.amounts.get("total") if row else None
    return {
        "state": row.state if row else "off",
        "amount_paise": total,
        "cycle": row.purchase.get("cycle") if row else None,
        "plan_key": row.purchase.get("plan") if row else None,
        "next_charge_at": sub.period_end if row and row.state in LIVE and sub else None,
        "simulated": bool(row and row.provider == "fake"),
    }
