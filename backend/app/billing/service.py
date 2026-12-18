"""What happens when something is bought or a gateway reports a payment. Shared by the customer API
(checkout), the webhook and the platform administrator (offline payment)."""

from __future__ import annotations

import uuid

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import notifications
from app.audit import audit
from app.billing import catalog, invoices
from app.billing.gateway import Gateway, WebhookEvent
from app.config import get_settings
from app.models import BillingInvoice, Organization, PaymentEvent, Subscription


def start_workspace_plan(db: Session, org: Organization) -> None:
    """Give a NEW workspace its starting plan (Pinhole). 'founders' means no row: no limits."""
    key = get_settings().new_workspace_plan
    if key == catalog.FOUNDERS or db.get(Subscription, org.id) is not None:
        return
    if catalog.get_plan(db, key) is None:
        return
    db.add(Subscription(org_id=org.id, plan_key=key, state="active"))
    db.flush()


def rupees(paise: int) -> str:
    whole, frac = divmod(paise, 100)
    return f"Rs {whole:,}" + (f".{frac:02d}" if frac else "")


def after_paid(db: Session, inv: BillingInvoice, *, actor: uuid.UUID | None, how: str) -> None:
    """Audit and tell the owners (the e-mail copy only reaches confirmed addresses)."""
    audit(
        db, "billing.paid", org_id=inv.org_id, actor=actor, object_type="invoice", object_id=inv.id,
        number=inv.number, total_paise=inv.total_paise, kind=inv.kind, how=how,
    )
    notifications.notify(
        db, inv.org_id, notifications.admins_of(db, inv.org_id), "billing.paid",
        "Payment received",
        body=f"Invoice {inv.number}: {rupees(inv.total_paise)} including GST.",
        link="/app/subscription/invoices",
    )


def process_webhook(
    db: Session, gateway: Gateway, body: bytes, headers: dict[str, str], signature: str | None
) -> str:
    """Returns what happened: bad_signature, ignored, duplicate, unknown_order, amount_mismatch,
    applied, failed_payment. The signature is checked before anything else is read."""
    if not gateway.verify_webhook(body, signature):
        return "bad_signature"
    ev: WebhookEvent | None = gateway.parse_webhook(body, headers)
    if ev is None:
        return "ignored"
    row = PaymentEvent(
        provider=gateway.name, event_id=ev.event_id, kind=ev.kind, ref=ev.order_ref,
        amount_paise=ev.amount_paise,
    )
    try:
        with db.begin_nested():
            db.add(row)
            db.flush()
    except IntegrityError:
        return "duplicate"
    if ev.kind not in ("payment.captured", "payment.failed") or not ev.order_ref:
        row.state = "ignored"
        db.commit()
        return "ignored"
    inv = db.scalar(
        select(BillingInvoice)
        .where(
            BillingInvoice.provider == gateway.name,
            BillingInvoice.provider_order_ref == ev.order_ref,
        )
        .with_for_update()
    )
    if inv is None:
        row.state, row.note = "ignored", "unknown order"
        db.commit()
        return "unknown_order"
    row.org_id = inv.org_id
    if ev.kind == "payment.failed":
        row.state, row.note = "applied", "payment failed"
        notifications.notify(
            db, inv.org_id, notifications.admins_of(db, inv.org_id), "billing.failed",
            "A payment did not go through",
            body="Nothing was charged to your plan. You can try again under Subscription.",
            link="/app/subscription",
        )
        db.commit()
        return "failed_payment"
    if ev.amount_paise is not None and ev.amount_paise != inv.total_paise:
        row.state, row.note = "failed", "amount mismatch"
        db.commit()
        return "amount_mismatch"
    if invoices.mark_paid(
        db, inv, method="gateway", channel="gateway", payment_ref=ev.payment_ref
    ):
        after_paid(db, inv, actor=None, how="gateway")
        row.state = "applied"
    else:
        row.state, row.note = "ignored", "already settled"
    db.commit()
    return "applied" if row.state == "applied" else "duplicate"


def start_checkout(
    db: Session, gateway: Gateway, inv: BillingInvoice
) -> dict:
    """Ask the gateway for an order for `inv` and remember its reference. May raise GatewayError."""
    order = gateway.create_order(amount_paise=inv.total_paise, receipt=str(inv.id))
    inv.provider, inv.provider_order_ref = gateway.name, order.ref
    db.flush()
    return {**order.checkout, "invoice_id": str(inv.id), "amount_paise": inv.total_paise}

