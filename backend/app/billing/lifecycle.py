"""The worker's billing pass. It only moves a subscription between states and tells the owners; it never
deletes or hides a photo, an event or a gallery.

active --period end--> past_due (grace days) --grace over--> expired (free-plan limits apply)
(with automatic payment on, the charge gets two days to arrive before the plan counts as past due;
while past due the owners are reminded again half way and on the last day)
active --period end, cancel requested--> canceled (free-plan limits apply)
open orders nobody paid are voided after a day (they never had a number)."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app import notifications
from app.billing import autopay, invoices
from app.config import get_settings
from app.models import BillingInvoice, GatewaySubscription, Subscription

REMIND_DAYS = 7
CHARGE_GRACE = timedelta(days=2)  # an automatic charge is made on the day and reported after it


def _owners(db: Session, org_id: uuid.UUID) -> list[uuid.UUID]:
    return notifications.admins_of(db, org_id)


def sweep(db: Session, *, now: datetime | None = None) -> dict[str, int]:
    now = now or datetime.now(UTC)
    grace_days = invoices.platform_settings(db).grace_days
    moved = expired = canceled = reminded = voided = 0

    # 1. a paid period ran out
    due = db.scalars(
        select(Subscription)
        .where(Subscription.state == "active", Subscription.period_end.is_not(None), Subscription.period_end <= now)
        .limit(500)
    ).all()
    for sub in due:
        if not sub.cancel_at_period_end and sub.period_end > now - CHARGE_GRACE and autopay.is_live(db, sub.org_id):
            continue
        if sub.cancel_at_period_end:
            sub.state, sub.updated_at = "canceled", now
            canceled += 1
            notifications.notify(
                db, sub.org_id, _owners(db, sub.org_id), "billing.canceled",
                "Your plan has ended",
                body="Your workspace now has the free plan's limits. Nothing was deleted.",
                link="/app/subscription",
            )
        else:
            sub.state, sub.grace_until, sub.updated_at = "past_due", now + timedelta(days=grace_days), now
            moved += 1
            notifications.notify(
                db, sub.org_id, _owners(db, sub.org_id), "billing.past_due",
                "Your plan needs renewing",
                body=f"Renew within {grace_days} days to keep your limits. Nothing is deleted if you do not.",
                link="/app/subscription",
            )

    # 1b. still unpaid: one reminder half way through the grace period and one on its last day
    for sub in db.scalars(
        select(Subscription)
        .where(Subscription.state == "past_due", Subscription.grace_until > now, Subscription.dunning_step < 2)
        .limit(500)
    ).all():
        left = sub.grace_until - now
        step = 2 if left <= timedelta(days=1) else 1 if left <= timedelta(days=grace_days) / 2 else 0
        if step <= sub.dunning_step:
            continue
        sub.dunning_step = step
        notifications.notify(
            db, sub.org_id, _owners(db, sub.org_id), "billing.past_due",
            "Last day to renew your plan" if step == 2 else "Your plan is still unpaid",
            body=f"Renew by {sub.grace_until.date().isoformat()} to keep your limits. Nothing is deleted if you do not.",
            link="/app/subscription",
        )

    # 2. the grace period ran out
    late = db.scalars(
        select(Subscription)
        .where(Subscription.state == "past_due", Subscription.grace_until.is_not(None), Subscription.grace_until <= now)
        .limit(500)
    ).all()
    for sub in late:
        sub.state, sub.updated_at = "expired", now
        expired += 1
        notifications.notify(
            db, sub.org_id, _owners(db, sub.org_id), "billing.expired",
            "Your plan has expired",
            body="Your workspace now has the free plan's limits: you can view and download everything but not add more until you renew.",
            link="/app/subscription",
        )

    # 3. one reminder shortly before a period ends (once per period)
    soon = db.scalars(
        select(Subscription)
        .where(
            Subscription.state == "active",
            Subscription.cancel_at_period_end.is_(False),
            Subscription.period_end.is_not(None),
            Subscription.period_end > now,
            Subscription.period_end <= now + timedelta(days=REMIND_DAYS),
        )
        .limit(500)
    ).all()
    for sub in soon:
        marker = sub.period_end.date()
        if sub.renewal_reminded_for == marker:
            continue
        sub.renewal_reminded_for = marker
        reminded += 1
        automatic = autopay.is_live(db, sub.org_id)
        notifications.notify(
            db, sub.org_id, _owners(db, sub.org_id), "billing.renewal",
            "Your plan renews soon" if automatic else "Your plan ends soon",
            body=f"It will be charged automatically on {marker.isoformat()}. You can turn this off under Subscription."
            if automatic else f"It ends on {marker.isoformat()}. Renew under Subscription to keep it.",
            link="/app/subscription",
        )

    # 4. abandoned checkouts
    cutoff = now - timedelta(hours=get_settings().billing_order_ttl_hours)
    stale = db.scalars(
        select(BillingInvoice)
        .where(BillingInvoice.state == "open", BillingInvoice.created_at <= cutoff)
        .limit(500)
    ).all()
    for inv in stale:
        invoices.void_order(db, inv, "not paid in time")
        voided += 1

    # 5. mandates nobody authorised, and mandates waiting to be cancelled at the gateway
    for row in db.scalars(
        select(GatewaySubscription)
        .where(GatewaySubscription.state == "created", GatewaySubscription.created_at <= cutoff)
        .limit(200)
    ).all():
        row.state, row.updated_at = "cancel_pending", now
    db.flush()
    autopay.flush_cancels(db)

    db.commit()
    return {
        "past_due": moved, "expired": expired, "canceled": canceled, "reminded": reminded,
        "voided_orders": voided,
    }
