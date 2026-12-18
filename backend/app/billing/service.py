"""What happens when something is bought or a gateway reports a payment. Shared by the customer API
(checkout), the webhook and the platform administrator (offline payment)."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import notifications
from app.audit import audit
from app.billing import autopay, catalog, invoices, refunds
from app.billing.entitlements import PlanLimit
from app.billing.gateway import Gateway, WebhookEvent
from app.config import get_settings
from app.models import (
    BillingInvoice,
    GatewaySubscription,
    Membership,
    Organization,
    PaymentEvent,
    Subscription,
)


def start_workspace_plan(db: Session, org: Organization) -> None:
    """Give a NEW workspace its starting plan (Pinhole). 'founders' means no row: no limits."""
    key = get_settings().new_workspace_plan
    if key == catalog.FOUNDERS or db.get(Subscription, org.id) is not None:
        return
    if catalog.get_plan(db, key) is None:
        return
    db.add(Subscription(org_id=org.id, plan_key=key, state="active"))
    db.flush()


def check_free_workspaces(db: Session, user_id: uuid.UUID) -> None:
    """22.5: a new workspace starts on the free plan, so one person may not own many of those."""
    if get_settings().new_workspace_plan != catalog.FREE_PLAN:
        return
    limit = invoices.platform_settings(db).free_workspace_limit
    free = db.scalar(
        select(func.count())
        .select_from(Membership)
        .join(Organization, Organization.id == Membership.org_id)
        .join(Subscription, Subscription.org_id == Membership.org_id)
        .where(
            Membership.user_id == user_id, Membership.role == "owner", Organization.deleted_at.is_(None),
            or_(Subscription.plan_key == catalog.FREE_PLAN, Subscription.state.in_(("expired", "canceled"))),
        )
    )
    if (free or 0) >= limit:
        raise PlanLimit(
            "plan_limit",
            f"You already own {free} {'workspace' if free == 1 else 'workspaces'} on the free plan, which is "
            "the most allowed. Choose a plan for one of them to make another.",
            what="workspaces", limit=limit, used=free,
        )


def rupees(paise: int) -> str:
    whole, frac = divmod(paise, 100)
    return f"Rs {whole:,}" + (f".{frac:02d}" if frac else "")


def after_paid(db: Session, inv: BillingInvoice, *, actor: uuid.UUID | None, how: str) -> None:
    """Audit and tell the owners (the e-mail copy only reaches confirmed addresses)."""
    if (inv.purchase or {}).get("type") == "subscription":
        _one_way_of_paying(db, inv)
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


def _one_way_of_paying(db: Session, inv: BillingInvoice) -> None:
    """A plan bought without the mandate that was charging (another plan, a one-off or an offline
    payment) ends that mandate, so nobody is charged twice."""
    keep = None
    if inv.provider_order_ref and db.scalar(
        select(GatewaySubscription.id).where(
            GatewaySubscription.org_id == inv.org_id, GatewaySubscription.ref == inv.provider_order_ref
        )
    ):
        keep = inv.provider_order_ref
    autopay.stop(db, inv.org_id, keep_ref=keep)


def settle(db: Session, inv: BillingInvoice, *, payment_ref: str | None, apply: bool = True) -> bool:
    """A gateway payment for `inv` arrived. False when it was already settled."""
    if not invoices.mark_paid(
        db, inv, method="gateway", channel="gateway", payment_ref=payment_ref, apply=apply
    ):
        return False
    if apply:
        after_paid(db, inv, actor=None, how="gateway")
    else:
        audit(db, "billing.paid", org_id=inv.org_id, object_type="invoice", object_id=inv.id,
              number=inv.number, total_paise=inv.total_paise, kind=inv.kind, how="gateway, nothing given")
    return True


def _tell(db: Session, org_id: uuid.UUID, kind: str, title: str, body: str) -> None:
    notifications.notify(
        db, org_id, notifications.admins_of(db, org_id), kind, title, body=body, link="/app/subscription"
    )


def _subscription_event(db: Session, gateway: Gateway, ev: WebhookEvent, row: PaymentEvent) -> str:
    mandate = db.scalar(
        select(GatewaySubscription)
        .where(GatewaySubscription.provider == gateway.name, GatewaySubscription.ref == ev.subscription_ref)
        .with_for_update()
    )
    if mandate is None:
        row.state, row.note = "ignored", "unknown subscription"
        return "unknown_order"
    row.org_id = mandate.org_id
    over = mandate.state in ("cancel_pending", "cancelled")
    open_invoice = db.scalar(
        select(BillingInvoice)
        .where(
            BillingInvoice.provider == gateway.name, BillingInvoice.provider_order_ref == mandate.ref,
            BillingInvoice.state == "open",
        )
        .with_for_update()
    )
    row.state = "applied"
    mandate.updated_at = datetime.now(UTC)
    if ev.kind == "subscription.charged":
        if not ev.payment_ref or db.scalar(
            select(BillingInvoice.id).where(
                BillingInvoice.provider == gateway.name, BillingInvoice.provider_payment_ref == ev.payment_ref
            )
        ):
            row.state, row.note = "ignored", "already settled"
            return "duplicate"
        if ev.amount_paise is not None and ev.amount_paise != mandate.amounts.get("total"):
            row.state, row.note = "failed", "amount mismatch"
            return "amount_mismatch"
        inv = open_invoice or autopay.invoice_for_charge(db, mandate)
        if not over:
            mandate.state = "active"
        settle(db, inv, payment_ref=ev.payment_ref, apply=not over)
        if over:
            _tell(db, mandate.org_id, "billing.charged_after_stop",
                  "A payment was taken after automatic payment was turned off",
                  f"Invoice {inv.number}: {rupees(inv.total_paise)}. It changed nothing on your plan; ask for a refund.")
        return "applied"
    if over:
        if ev.kind in ("subscription.cancelled", "subscription.completed"):
            mandate.state = "cancelled"
        return "applied"
    if ev.kind in ("subscription.authenticated", "subscription.activated"):
        mandate.state = "active"
        if open_invoice is None:  # the first charge comes later: this mandate replaces any other now
            autopay.stop(db, mandate.org_id, keep_ref=mandate.ref)
    elif ev.kind == "subscription.pending":
        mandate.state = "retrying"
        _tell(db, mandate.org_id, "billing.failed", "An automatic payment did not go through",
              "Your bank will be asked again. You can also pay under Subscription.")
    elif ev.kind == "subscription.halted":
        mandate.state = "halted"
        _tell(db, mandate.org_id, "billing.failed", "Automatic payment has stopped",
              "The payment kept failing. Pay under Subscription, or set up automatic payment again.")
    elif ev.kind in ("subscription.cancelled", "subscription.completed"):
        mandate.state = "completed" if ev.kind == "subscription.completed" else "cancelled"
        _tell(db, mandate.org_id, "billing.canceled", "Automatic payment has ended",
              "Your plan stays until the date already paid for.")
    else:
        row.state = "ignored"
        return "ignored"
    return "applied"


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
    if ev.kind.startswith("subscription.") and ev.subscription_ref:
        result = _subscription_event(db, gateway, ev, row)
        db.commit()
        return result
    if ev.kind.startswith("refund.") and ev.refund_ref and ev.payment_ref:
        state = {"refund.processed": "processed", "refund.failed": "failed"}.get(ev.kind, "")
        result = refunds.from_webhook(
            db, scope="platform", provider=gateway.name, refund_ref=ev.refund_ref,
            payment_ref=ev.payment_ref, amount=ev.amount_paise, state=state,
        )
        row.state = "applied" if result == "applied" else "ignored"
        db.commit()
        return result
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
    if settle(db, inv, payment_ref=ev.payment_ref):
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

