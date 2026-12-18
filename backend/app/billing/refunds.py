"""Money returned through a gateway (22.4), in full or in part. The record of a refund (a credit note
for a platform invoice, a negative payment on a studio invoice) is made only once the gateway says the
money is on its way back, never for a request that might still be refused."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import notifications
from app.audit import audit
from app.billing import gateway, invoices
from app.crm import docs as crmdocs
from app.models import BillingInvoice, CrmDoc, GatewayRefund, Payment


class RefundRefused(Exception):
    def __init__(self, code: str, message: str, status: int = 409) -> None:
        super().__init__(code)
        self.code, self.message, self.status = code, message, status


def _pending(db: Session, org_id: uuid.UUID, payment_ref: str) -> int:
    return int(
        db.scalar(
            select(func.coalesce(func.sum(GatewayRefund.amount_paise), 0)).where(
                GatewayRefund.org_id == org_id, GatewayRefund.payment_ref == payment_ref,
                GatewayRefund.state == "pending",
            )
        )
        or 0
    )


def unanswered(db: Session, org_id: uuid.UUID, payment_ref: str | None) -> GatewayRefund | None:
    """A refund we asked for and never heard back about. Asking again repeats it, safely."""
    return db.scalar(
        select(GatewayRefund).where(
            GatewayRefund.org_id == org_id, GatewayRefund.payment_ref == payment_ref,
            GatewayRefund.state == "pending", GatewayRefund.ref.is_(None),
        )
    )


def refundable_invoice(db: Session, inv: BillingInvoice) -> int:
    """What can still be returned of a platform invoice paid through a gateway."""
    if inv.series != "INV" or inv.state != "paid" or inv.paid_method != "gateway" or not inv.provider_payment_ref:
        return 0
    left = inv.total_paise - invoices.credited_paise(db, inv)
    return max(0, left - _pending(db, inv.org_id, inv.provider_payment_ref))


def refundable_payment(db: Session, payment: Payment) -> int:
    """What can still be returned of a client's online payment to a studio."""
    if payment.method != "online" or payment.amount_minor <= 0 or not payment.gateway_ref:
        return 0
    returned = db.scalar(
        select(func.coalesce(func.sum(GatewayRefund.amount_paise), 0)).where(
            GatewayRefund.org_id == payment.org_id, GatewayRefund.payment_ref == payment.gateway_ref,
            GatewayRefund.state.in_(("pending", "processed")),
        )
    )
    return max(0, payment.amount_minor - int(returned or 0))


def request(
    db: Session, gw: gateway.Gateway, *, org_id: uuid.UUID, scope: str, payment_ref: str, amount: int,
    invoice_id: uuid.UUID, reason: str, user_id: uuid.UUID, available: int,
) -> GatewayRefund:
    """Ask the gateway to return `amount`. The row is committed BEFORE the call, and its id is the
    gateway's idempotency key: asking again after a lost answer cannot pay the money back twice."""
    row = db.scalar(
        select(GatewayRefund).where(
            GatewayRefund.org_id == org_id, GatewayRefund.payment_ref == payment_ref,
            GatewayRefund.state == "pending", GatewayRefund.ref.is_(None), GatewayRefund.amount_paise == amount,
        )
    )
    if row is None:
        if amount <= 0 or amount > available:
            raise RefundRefused("too_much", "That is more than can still be returned.", 422)
        row = GatewayRefund(
            org_id=org_id, scope=scope, provider=gw.name, payment_ref=payment_ref, amount_paise=amount,
            reason=reason, invoice_id=invoice_id, created_by=user_id,
        )
        db.add(row)
        db.commit()
    try:
        result = gw.refund(payment_ref=payment_ref, amount_paise=amount, key=row.id.hex)
    except gateway.GatewayError as exc:
        if exc.code != "gateway_unavailable":
            row.state, row.updated_at = "failed", datetime.now(UTC)
        db.commit()
        message = (
            "The payment service did not answer. The refund shows here once it confirms; asking again is safe."
            if exc.code == "gateway_unavailable" else exc.message
        )
        raise RefundRefused(exc.code, message, exc.status) from None
    row.ref, row.updated_at = result.ref, datetime.now(UTC)
    settle(db, row, result.state)
    db.commit()
    return row


def settle(db: Session, row: GatewayRefund, state: str) -> None:
    """Apply what the gateway says about a refund. Safe to call again."""
    if row.state != "pending" or state not in ("processed", "failed"):
        return
    row.state, row.updated_at = state, datetime.now(UTC)
    if state == "failed":
        notifications.notify(
            db, row.org_id, notifications.admins_of(db, row.org_id), "billing.refund_failed",
            "A refund did not go through", body="No money moved. Try again or arrange it directly.",
            link="/app/subscription/invoices" if row.scope == "platform" else f"/app/crm/docs/{row.invoice_id}",
        )
        return
    rupees = f"Rs {row.amount_paise / 100:,.2f}"
    if row.scope == "platform":
        inv = db.scalar(select(BillingInvoice).where(BillingInvoice.id == row.invoice_id).with_for_update())
        cn = invoices.credit_note(
            db, inv, row.reason or "refund", row.created_by, amount_paise=row.amount_paise
        ) if inv else None
        row.credit_note_id = cn.id if cn else None
        audit(db, "billing.refunded", org_id=row.org_id, actor=row.created_by, object_type="invoice",
              object_id=row.invoice_id, amount_paise=row.amount_paise)
        notifications.notify(
            db, row.org_id, notifications.admins_of(db, row.org_id), "billing.refunded",
            "A refund is on its way",
            body=f"{rupees} is being returned" + (f" (credit note {cn.number})." if cn else "."),
            link="/app/subscription/invoices",
        )
        return
    doc = db.get(CrmDoc, row.invoice_id)
    if doc is None:
        return
    db.add(Payment(
        org_id=row.org_id, invoice_id=doc.id, amount_minor=-row.amount_paise, method="online",
        received_on=crmdocs.today(), reference=row.ref, gateway_ref=row.ref, note=(row.reason or "")[:300] or None,
        recorded_by=row.created_by,
    ))
    db.flush()
    audit(db, "crm.payment_refund", org_id=row.org_id, actor=row.created_by, object_type="crm_doc",
          object_id=doc.id, amount_minor=row.amount_paise)


def from_webhook(
    db: Session, *, scope: str, provider: str, refund_ref: str, payment_ref: str, amount: int | None,
    state: str, org_id: uuid.UUID | None = None,
) -> str:
    """A refund event: one we asked for, or one made in the gateway's own dashboard."""
    q = select(GatewayRefund).where(GatewayRefund.scope == scope, GatewayRefund.provider == provider)
    if org_id is not None:
        q = q.where(GatewayRefund.org_id == org_id)
    row = db.scalar(q.where(GatewayRefund.ref == refund_ref).with_for_update())
    if row is None:  # ours, whose answer was lost
        row = db.scalar(
            q.where(GatewayRefund.ref.is_(None), GatewayRefund.payment_ref == payment_ref,
                    GatewayRefund.amount_paise == (amount or 0), GatewayRefund.state == "pending")
            .with_for_update()
        )
        if row is not None:
            row.ref = refund_ref
    if row is None:  # made at the gateway, not here
        if not amount or state not in ("processed", "failed"):
            return "ignored"
        if scope == "platform":
            inv = db.scalar(
                select(BillingInvoice).where(
                    BillingInvoice.provider == provider, BillingInvoice.provider_payment_ref == payment_ref,
                    BillingInvoice.series == "INV",
                )
            )
            if inv is None:
                return "ignored"
            owner, invoice_id = inv.org_id, inv.id
        else:
            paid = db.scalar(select(Payment).where(Payment.org_id == org_id, Payment.gateway_ref == payment_ref))
            if paid is None:
                return "ignored"
            owner, invoice_id = paid.org_id, paid.invoice_id
        row = GatewayRefund(
            org_id=owner, scope=scope, provider=provider, payment_ref=payment_ref, ref=refund_ref,
            amount_paise=amount, reason="refunded at the payment service", invoice_id=invoice_id,
        )
        db.add(row)
        db.flush()
    if row.state != "pending":
        return "duplicate"
    settle(db, row, state)
    return "applied"
