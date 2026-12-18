"""A studio's OWN payment account, for its clients' invoices (22.4, P19-4). The money goes straight
from the client to the studio: the platform only starts the payment with the studio's keys, checks
the signed answer and records it on the invoice."""

from __future__ import annotations

import secrets
import uuid
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import mailer, notifications, secretbox
from app.audit import audit
from app.billing import gateway, refunds
from app.crm import docs as crmdocs
from app.models import CrmDoc, Payment, PaymentEvent, StudioGateway, StudioOrder

MIN_MINOR = 100  # one rupee: the smallest amount a gateway takes


def build(row: StudioGateway | None) -> gateway.Gateway | None:
    """The studio's gateway, or None when it has none that can be used now."""
    if row is None or not row.enabled:
        return None
    try:
        if row.provider == "fake":
            from app.config import get_settings

            if get_settings().env not in gateway.SIMULATED_ENVS:
                return None
            return gateway.FakeGateway(secretbox.decrypt(row.webhook_secret_enc), row.key_id)
        if row.provider == "razorpay":
            return gateway.RazorpayGateway(
                row.key_id, secretbox.decrypt(row.key_secret_enc), secretbox.decrypt(row.webhook_secret_enc)
            )
    except secretbox.SecretUnreadable:
        return None
    return None


def hook_url(row: StudioGateway) -> str:
    return mailer.absolute_url(f"/api/billing/studio/{row.hook_id}")


def new_hook_id() -> str:
    return secrets.token_urlsafe(24)


def balance(db: Session, doc: CrmDoc) -> int:
    return doc.total_minor - crmdocs.paid_of(db, doc.id)


def can_pay(db: Session, doc: CrmDoc) -> tuple[StudioGateway, gateway.Gateway] | None:
    """Whether this document can be paid online now."""
    if doc.kind != "invoice" or doc.state != "issued" or doc.currency != "INR":
        return None
    row = db.get(StudioGateway, doc.org_id)
    gw = build(row)
    if gw is None or balance(db, doc) < MIN_MINOR:
        return None
    return row, gw


def create_order(db: Session, gw: gateway.Gateway, doc: CrmDoc) -> dict:
    """An order for everything still owed. The caller commits."""
    amount = balance(db, doc)
    order = gw.create_order(amount_paise=amount, receipt=doc.number or str(doc.id))
    db.add(StudioOrder(
        org_id=doc.org_id, invoice_id=doc.id, provider=gw.name, order_ref=order.ref, amount_minor=amount
    ))
    db.flush()
    return {**order.checkout, "amount_paise": amount}


def record(db: Session, order: StudioOrder, *, payment_ref: str, amount: int) -> str:
    """Put a captured payment on the invoice, once. Real money is recorded even if the invoice was
    voided or already paid by other means in the meantime; the studio is told to look."""
    doc = db.scalar(select(CrmDoc).where(CrmDoc.id == order.invoice_id).with_for_update())
    if doc is None:
        return "ignored"
    if db.scalar(
        select(Payment.id).where(Payment.org_id == order.org_id, Payment.gateway_ref == payment_ref)
    ):
        return "duplicate"
    owed = balance(db, doc)
    db.add(Payment(
        org_id=order.org_id, invoice_id=doc.id, amount_minor=amount, method="online",
        received_on=crmdocs.today(), reference=payment_ref, gateway_ref=payment_ref,
    ))
    order.state, order.payment_ref, order.updated_at = "paid", payment_ref, datetime.now(UTC)
    db.flush()
    warning = None
    if doc.state != "issued":
        warning = "This invoice is void: refund the payment."
    elif amount > owed:
        warning = "That is more than was still owed: refund the difference."
    audit(db, "crm.payment_record", org_id=order.org_id, object_type="crm_doc", object_id=doc.id,
          how="online", amount_minor=amount)
    notifications.notify(
        db, order.org_id, notifications.admins_of(db, order.org_id), "crm.paid_online",
        "A client paid online", body=f"{doc.number}: Rs {amount / 100:,.2f}." + (f" {warning}" if warning else ""),
        link=f"/app/crm/docs/{doc.id}",
    )
    return "applied"


def process_webhook(
    db: Session, row: StudioGateway, gw: gateway.Gateway, body: bytes, headers: dict[str, str],
    signature: str | None,
) -> str:
    """The studio's gateway reporting. Signed with the studio's own secret; touches only that studio."""
    if not gw.verify_webhook(body, signature):
        return "bad_signature"
    ev = gw.parse_webhook(body, headers)
    if ev is None:
        return "ignored"
    seen = PaymentEvent(
        provider=f"{gw.name}:{row.org_id}", event_id=ev.event_id, kind=ev.kind, ref=ev.order_ref,
        amount_paise=ev.amount_paise, org_id=row.org_id,
    )
    try:
        with db.begin_nested():
            db.add(seen)
            db.flush()
    except IntegrityError:
        return "duplicate"
    result = "ignored"
    if ev.kind.startswith("refund.") and ev.refund_ref and ev.payment_ref:
        state = {"refund.processed": "processed", "refund.failed": "failed"}.get(ev.kind, "")
        result = refunds.from_webhook(
            db, scope="studio", provider=gw.name, refund_ref=ev.refund_ref, payment_ref=ev.payment_ref,
            amount=ev.amount_paise, state=state, org_id=row.org_id,
        )
    elif ev.kind in ("payment.captured", "payment.failed") and ev.order_ref:
        order = db.scalar(
            select(StudioOrder)
            .where(StudioOrder.org_id == row.org_id, StudioOrder.order_ref == ev.order_ref)
            .with_for_update()
        )
        if order is None:
            result = "unknown_order"
        elif ev.kind == "payment.failed":
            if order.state == "created":
                order.state, order.updated_at = "failed", datetime.now(UTC)
            result = "failed_payment"
        elif ev.payment_ref:
            result = record(db, order, payment_ref=ev.payment_ref, amount=ev.amount_paise or order.amount_minor)
    seen.state = "applied" if result == "applied" else "ignored"
    db.commit()
    return result


def confirm(
    db: Session, gw: gateway.Gateway, org_id: uuid.UUID, doc_id: uuid.UUID, *, order_ref: str,
    payment_ref: str, signature: str,
) -> str:
    """What the payment window handed back. `paid`, or `waiting` (the webhook will finish it)."""
    order = db.scalar(
        select(StudioOrder).where(
            StudioOrder.org_id == org_id, StudioOrder.invoice_id == doc_id, StudioOrder.order_ref == order_ref
        )
    )
    if order is None or not gw.verify_checkout(payment_ref=payment_ref, signature=signature, order_ref=order_ref):
        return "bad_signature"
    try:
        info = gw.fetch_payment(payment_ref)
    except gateway.GatewayError:
        return "waiting"
    if info.status != "captured" or info.order_ref != order_ref:
        return "waiting"
    record(db, order, payment_ref=payment_ref, amount=info.amount_paise)
    db.commit()
    return "paid"
