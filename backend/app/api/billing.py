"""Phase 22: the studio's plan, Event Passes, invoices and billing details; and the payment gateway's
webhook.

Staff side `/api/workspaces/{org}/billing` needs `billing.view` (read) or `billing.manage` (change):
the owner, or a member the owner granted it to; event-scoped roles can never hold either. Nothing here
ever deletes or hides a photo. The portal never sees a card number: checkout is the gateway's.
Online payment is only as real as the configured gateway: `none` answers 503, `fake` is a SIMULATION
for development, `razorpay` is not verified until test keys are used."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Query, Request, status
from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator
from sqlalchemy import func, select

from app import permissions
from app.audit import audit
from app.billing import autopay, catalog, entitlements, gateway, invoices, service
from app.config import get_settings
from app.deps import CurrentUser, DbSession, load_membership
from app.models import (
    BillingInvoice,
    BillingProfile,
    DarkroomRequest,
    Event,
    EventPass,
    GatewaySubscription,
    Organization,
    Subscription,
)
from app.ratelimit import client_ip, enforce

router = APIRouter(prefix="/api/workspaces/{org_id}/billing", tags=["billing"])
webhook_router = APIRouter(prefix="/api/billing", tags=["billing"])

VIEW, MANAGE = "billing.view", "billing.manage"
NOT_CONFIGURED = {
    "code": "payments_not_configured",
    "message": "Online payment is not switched on in this version. Ask your platform administrator "
    "to activate a plan, or try again later.",
}


def _org(db, org_id: uuid.UUID) -> Organization:
    org = db.get(Organization, org_id)
    if org is None:  # cannot happen after a membership check, but never assume
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Workspace not found")
    return org


def _gateway_state() -> dict:
    name = gateway.provider_name()
    gw = gateway.get_gateway()
    return {
        "provider": name,
        "available": gw is not None,
        # the portal labels it: none = off, fake = simulated, razorpay = the gateway's own window
        "mode": "off" if gw is None else ("simulated" if name == "fake" else "live"),
    }


# =========================================================================================
# overview
# =========================================================================================
def _plan_out(p) -> dict:
    return {
        "key": p.key, "name": p.name, "kind": p.kind, "frame_limit": p.frame_limit,
        "event_limit": p.live_event_limit, "seat_limit": p.seat_limit, "prices": p.prices or {},
        "features": sorted(catalog.FEATURES if p.features is None else p.features),
        "cull_allowance": p.cull_allowance, "message_allowance": p.message_allowance,
        "gallery_days": p.gallery_days,
    }


def _pass_out(db, p: EventPass, now: datetime) -> dict:
    ev = db.get(Event, p.event_id) if p.event_id else None
    if p.activated_at is None:
        state = "expired" if p.activate_by <= now else "unused"
    else:
        state = "active" if p.expires_at and p.expires_at > now else "ended"
    return {
        "id": str(p.id), "kind": p.kind, "frames": p.frames, "valid_days": p.valid_days,
        "state": state, "activate_by": p.activate_by, "activated_at": p.activated_at,
        "expires_at": p.expires_at, "event_id": str(p.event_id) if p.event_id else None,
        "event_name": ev.name if ev else None,
        "frames_used": entitlements.event_frames(db, p.event_id) if p.event_id and state == "active" else None,
    }


@router.get("")
def overview(org_id: uuid.UUID, user: CurrentUser, db: DbSession) -> dict:
    m = load_membership(db, user, org_id, perm=VIEW)
    org = _org(db, org_id)
    ent = entitlements.effective(db, org)
    now = datetime.now(UTC)
    passes = db.scalars(
        select(EventPass).where(EventPass.org_id == org_id).order_by(EventPass.bought_at.desc()).limit(100)
    ).all()
    bp = db.get(BillingProfile, org_id)
    ps = invoices.platform_settings(db)
    return {
        "current": {
            "plan_key": ent.plan_key, "plan_name": ent.plan_name, "state": ent.state,
            "cycle": ent.cycle, "period_end": ent.period_end, "grace_until": ent.grace_until,
            "cancel_at_period_end": ent.cancel_at_period_end, "complimentary": ent.complimentary,
            "suspended": ent.suspended, "degraded": ent.degraded,
            "extra_frames": ent.extra_frames, "extra_seats": ent.extra_seats,
        },
        "limits": {"frames": ent.frame_limit, "events": ent.event_limit, "seats": ent.seat_limit},
        "usage": entitlements.usage_summary(db, org),
        "plans": [_plan_out(p) for p in catalog.list_plans(db) if p.kind in ("free", "paid")],
        "cycles": [
            {"key": k, "label": catalog.CYCLE_LABELS[k], "months": m}
            for k, m in catalog.CYCLE_MONTHS.items()
        ],
        "passes": [_pass_out(db, p, now) for p in passes],
        "pass_skus": [
            {"sku": s.sku, "label": s.label, "count": s.count, "frames": s.frames,
             "valid_days": s.valid_days, "price_paise": s.price_paise}
            for s in catalog.PASS_SKUS.values()
        ],
        "addons": {
            "frames": {"unit": catalog.FRAMES_PER_UNIT, "month_paise": catalog.ADDON_UNIT_PAISE["frames"]},
            "seats": {"unit": 1, "month_paise": catalog.ADDON_UNIT_PAISE["seats"]},
        },
        "gst_percent": get_settings().gst_rate_percent,
        "features": sorted(ent.features),
        "feature_labels": catalog.FEATURES,
        "event_addons": {k: {"label": v[0], "price_paise": v[1]} for k, v in catalog.EVENT_ADDONS.items()},
        "gateway": _gateway_state(),
        "autopay": autopay.describe(db, org_id, db.get(Subscription, org_id)),
        "autopay_ask_above_paise": autopay.ASK_EVERY_TIME_PAISE,
        "billing_profile_complete": bool(bp and bp.legal_name),
        "supplier_certified": bool(ps.supplier_name and ps.supplier_gstin and ps.supplier_address),
        "can_manage": permissions.has_perm(m.role, m.permissions, MANAGE),
    }


# =========================================================================================
# billing details
# =========================================================================================
class ProfileIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    legal_name: str | None = Field(default=None, max_length=150)
    gstin: str | None = Field(default=None, max_length=15)
    address: str | None = Field(default=None, max_length=400)
    state_code: str | None = Field(default=None, max_length=2)
    billing_email: EmailStr | None = None

    @field_validator("legal_name", "address", "gstin", "state_code", mode="before")
    @classmethod
    def _blank(cls, v):
        v = v.strip() if isinstance(v, str) else v
        return v or None


def _profile_out(bp: BillingProfile | None) -> dict:
    return {
        "legal_name": bp.legal_name if bp else None, "gstin": bp.gstin if bp else None,
        "address": bp.address if bp else None, "state_code": bp.state_code if bp else None,
        "billing_email": bp.billing_email if bp else None,
    }


@router.get("/profile")
def get_profile(org_id: uuid.UUID, user: CurrentUser, db: DbSession) -> dict:
    load_membership(db, user, org_id, perm=VIEW)
    return _profile_out(db.get(BillingProfile, org_id))


@router.put("/profile")
def put_profile(org_id: uuid.UUID, body: ProfileIn, user: CurrentUser, db: DbSession) -> dict:
    load_membership(db, user, org_id, perm=MANAGE)
    enforce(db, "billing.edit", f"user:{user.id}")
    gstin = body.gstin.upper() if body.gstin else None
    if gstin and not invoices.valid_gstin(gstin):
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            {"code": "gstin_invalid", "message": "That GSTIN is not valid. Check the 15 characters."},
        )
    state = body.state_code or invoices.gstin_state(gstin)
    if state and state not in invoices.VALID_STATE_CODES:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            {"code": "state_invalid", "message": "Use the two-digit state code."},
        )
    bp = db.get(BillingProfile, org_id) or BillingProfile(org_id=org_id)
    bp.legal_name, bp.gstin, bp.address = body.legal_name, gstin, body.address
    bp.state_code, bp.billing_email = state, (str(body.billing_email).lower() if body.billing_email else None)
    bp.updated_at = datetime.now(UTC)
    db.add(bp)
    audit(db, "billing.profile_saved", org_id=org_id, actor=user.id, object_type="billing_profile",
          object_id=org_id, has_gstin=bool(gstin))
    db.commit()
    return _profile_out(bp)


# =========================================================================================
# checkout
# =========================================================================================
class CheckoutIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: Literal["subscription", "addon", "pass", "event_addon"]
    event_id: uuid.UUID | None = None  # 22.5: for an add-on of one event
    plan: str | None = Field(default=None, max_length=40)
    cycle: Literal["monthly", "quarterly", "half_yearly", "annual"] | None = None
    extra_frames: int = Field(default=0, ge=0, le=60)
    extra_seats: int = Field(default=0, ge=0, le=50)
    addon: Literal["frames", "seats", "keepsake", "sponsor"] | None = None
    qty: int = Field(default=1, ge=1, le=60)
    sku: str | None = Field(default=None, max_length=20)
    autopay: bool = False  # for a plan: charge it again automatically at the end of each period


def _bad(code: str, message: str, status_code: int = status.HTTP_422_UNPROCESSABLE_CONTENT):
    return HTTPException(status_code, {"code": code, "message": message})


@router.post("/checkout", status_code=status.HTTP_201_CREATED)
def checkout(org_id: uuid.UUID, body: CheckoutIn, user: CurrentUser, db: DbSession) -> dict:
    load_membership(db, user, org_id, perm=MANAGE)
    enforce(db, "billing.edit", f"user:{user.id}")
    org = _org(db, org_id)
    try:
        entitlements.require_not_suspended(org)
    except entitlements.PlanLimit as exc:
        raise HTTPException(status.HTTP_423_LOCKED, exc.detail()) from None
    gw = gateway.get_gateway()
    if gw is None:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, NOT_CONFIGURED)
    try:
        if body.kind == "subscription":
            if not (body.plan and body.cycle):
                raise _bad("missing_choice", "Choose a plan and how often to pay.")
            inv = invoices.subscription_order(
                db, org, body.plan, body.cycle, extra_frames=body.extra_frames,
                extra_seats=body.extra_seats, created_by=user.id,
            )
        elif body.kind == "addon":
            sub = db.get(Subscription, org_id)
            if sub is None or sub.state not in ("active", "past_due") or not sub.period_end:
                raise _bad("no_paid_plan", "Extra Frames and seats are added to a paid plan. Choose a plan first.")
            if body.addon not in catalog.ADDON_UNIT_PAISE:
                raise _bad("missing_choice", "Choose what to add.")
            inv = invoices.addon_order(db, org, sub, body.addon, body.qty, user.id)
        elif body.kind == "event_addon":
            event = db.get(Event, body.event_id) if body.event_id else None
            if event is None or event.org_id != org_id:
                raise HTTPException(status.HTTP_404_NOT_FOUND, "Event not found")
            if body.addon not in catalog.EVENT_ADDONS:
                raise _bad("missing_choice", "Choose what to add.")
            inv = invoices.event_addon_order(db, org, body.addon, event, user.id)
        else:
            if not body.sku:
                raise _bad("missing_choice", "Choose a pass.")
            inv = invoices.pass_order(db, org, body.sku, user.id)
    except ValueError as exc:
        messages = {
            "plan_not_for_sale": "That plan is not available to buy online.",
            "cycle_not_available": "That billing period is not available for this plan.",
            "no_period_left": "Your current period has ended; renew your plan first.",
            "unknown_pass": "That pass does not exist.",
            "nothing_to_extend": "This gallery does not close, so there is nothing to extend.",
            "already_has_sponsors": "This event can already show sponsors.",
        }
        raise _bad(str(exc), messages.get(str(exc), "That purchase is not available.")) from None
    try:
        if body.autopay and body.kind == "subscription":
            mandate, checkout_info = autopay.start(db, gw, inv, created_by=user.id)
            inv.provider, inv.provider_order_ref = gw.name, mandate.ref
            checkout_info["invoice_id"] = str(inv.id)
        else:
            checkout_info = service.start_checkout(db, gw, inv)
    except gateway.GatewayError as exc:
        db.rollback()
        raise HTTPException(exc.status, {"code": exc.code, "message": exc.message}) from None
    audit(db, "billing.checkout_started", org_id=org_id, actor=user.id, object_type="invoice",
          object_id=inv.id, kind=inv.kind, total_paise=inv.total_paise)
    db.commit()
    return {"invoice": invoices.invoice_out(inv), "checkout": checkout_info}


class ConfirmIn(BaseModel):
    """What the payment window handed back to the browser."""

    model_config = ConfigDict(extra="forbid")
    invoice_id: uuid.UUID | None = None  # absent when only a mandate was authorised (no charge yet)
    subscription_ref: str | None = Field(default=None, pattern=r"^[A-Za-z0-9_]{4,64}$")
    payment_ref: str = Field(pattern=r"^[A-Za-z0-9_]{4,64}$")
    signature: str = Field(min_length=16, max_length=200)


@router.post("/checkout/confirm")
def confirm_checkout(org_id: uuid.UUID, body: ConfirmIn, user: CurrentUser, db: DbSession) -> dict:
    """Check the window's answer at once, so the page need not wait for the webhook. The signature is
    checked against OUR order or mandate id, and the gateway is asked whether the money was taken."""
    load_membership(db, user, org_id, perm=MANAGE)
    enforce(db, "billing.edit", f"user:{user.id}")
    inv = db.get(BillingInvoice, body.invoice_id) if body.invoice_id else None
    if body.invoice_id and (inv is None or inv.org_id != org_id or not inv.provider_order_ref):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not found")
    ref = inv.provider_order_ref if inv else body.subscription_ref
    mandate = db.scalar(
        select(GatewaySubscription).where(GatewaySubscription.org_id == org_id, GatewaySubscription.ref == ref)
    )
    if inv is None and mandate is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not found")
    provider = mandate.provider if mandate else inv.provider
    gw = gateway.get_gateway(provider) if provider == gateway.provider_name() else None
    if gw is None:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, NOT_CONFIGURED)
    signed = gw.verify_checkout(
        payment_ref=body.payment_ref, signature=body.signature,
        **({"subscription_ref": ref} if mandate else {"order_ref": ref}),
    )
    if not signed:
        raise _bad("bad_signature", "That payment could not be checked.", status.HTTP_400_BAD_REQUEST)
    if inv is None:  # the mandate is authorised; the first charge comes later
        if mandate.state == "created":
            mandate.state, mandate.updated_at = "active", datetime.now(UTC)
            autopay.stop(db, org_id, keep_ref=mandate.ref)
            autopay.flush_cancels(db, org_id)
        db.commit()
        return {"state": "authorised"}
    state = "waiting"
    try:
        info = gw.fetch_payment(body.payment_ref)
    except gateway.GatewayError:
        info = None
    ours = info is not None and info.status == "captured" and info.amount_paise == inv.total_paise
    if ours and (mandate is not None or info.order_ref == inv.provider_order_ref):
        locked = db.scalar(select(BillingInvoice).where(BillingInvoice.id == inv.id).with_for_update())
        used = db.scalar(
            select(BillingInvoice.id).where(
                BillingInvoice.provider == gw.name, BillingInvoice.provider_payment_ref == body.payment_ref
            )
        )
        if used is None:
            if mandate is not None:
                mandate.state, mandate.updated_at = "active", datetime.now(UTC)
            service.settle(db, locked, payment_ref=body.payment_ref)
        state = "paid"
        autopay.flush_cancels(db, org_id)
    db.commit()
    db.refresh(inv)
    return {"state": state, "invoice": invoices.invoice_out(inv)}


class AutopayIn(BaseModel):
    model_config = ConfigDict(extra="forbid")


@router.post("/autopay/on", status_code=status.HTTP_201_CREATED)
def autopay_on(org_id: uuid.UUID, user: CurrentUser, db: DbSession) -> dict:
    """Automatic payment for the plan already running: nothing is charged now, the first charge is on
    the day the period ends."""
    load_membership(db, user, org_id, perm=MANAGE)
    enforce(db, "billing.edit", f"user:{user.id}")
    org = _org(db, org_id)
    sub = db.get(Subscription, org_id)
    gw = gateway.get_gateway()
    if gw is None:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, NOT_CONFIGURED)
    now = datetime.now(UTC)
    if (
        sub is None or sub.state != "active" or sub.complimentary or not sub.cycle
        or sub.period_end is None or sub.period_end <= now or org.suspended_at is not None
    ):
        raise _bad("no_paid_plan", "Automatic payment can be set up for a paid plan that is running.",
                   status.HTTP_409_CONFLICT)
    if autopay.is_live(db, org_id):
        raise _bad("already_on", "Automatic payment is already on.", status.HTTP_409_CONFLICT)
    try:
        inv = invoices.subscription_order(
            db, org, sub.plan_key, sub.cycle, extra_frames=sub.extra_frames, extra_seats=sub.extra_seats,
            created_by=user.id,
        )
    except ValueError:
        raise _bad("plan_not_for_sale", "That plan is not available to buy online.") from None
    try:
        _mandate, info = autopay.start(db, gw, inv, created_by=user.id, start_at=sub.period_end)
    except gateway.GatewayError as exc:
        db.rollback()
        raise HTTPException(exc.status, {"code": exc.code, "message": exc.message}) from None
    db.delete(inv)  # it was only needed to work out the figures; each charge gets its own invoice
    sub.cancel_at_period_end = False
    audit(db, "billing.autopay_started", org_id=org_id, actor=user.id, object_type="subscription",
          object_id=org_id, amount_paise=info["amount_paise"])
    db.commit()
    return {"checkout": info, "first_charge_at": sub.period_end}


@router.post("/autopay/off")
def autopay_off(org_id: uuid.UUID, user: CurrentUser, db: DbSession) -> dict:
    load_membership(db, user, org_id, perm=MANAGE)
    enforce(db, "billing.edit", f"user:{user.id}")
    if autopay.stop(db, org_id):
        audit(db, "billing.autopay_stopped", org_id=org_id, actor=user.id, object_type="subscription",
              object_id=org_id)
    autopay.flush_cancels(db, org_id)
    db.commit()
    return autopay.describe(db, org_id, db.get(Subscription, org_id))


class MandateSimIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    event: Literal["authenticated", "charged", "pending", "halted", "cancelled"]
    subscription_ref: str | None = Field(default=None, max_length=64)


@router.post("/autopay/simulate")
def autopay_simulate(org_id: uuid.UUID, body: MandateSimIn, user: CurrentUser, db: DbSession) -> dict:
    """The simulated gateway reporting on a mandate (development only), down the real webhook path."""
    load_membership(db, user, org_id, perm=MANAGE)
    gw = gateway.get_gateway()
    if gw is None or gw.name != "fake":
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not found")
    q = select(GatewaySubscription).where(GatewaySubscription.org_id == org_id)
    if body.subscription_ref:
        q = q.where(GatewaySubscription.ref == body.subscription_ref)
    mandate = db.scalars(q.order_by(GatewaySubscription.created_at.desc())).first()
    if mandate is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not found")
    raw, sig = gw.simulate_body(  # type: ignore[attr-defined]
        f"subscription.{body.event}", None, mandate.amounts["total"], subscription_ref=mandate.ref
    )
    return {"result": service.process_webhook(db, gw, raw, {}, sig)}


class SimulateIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    outcome: Literal["paid", "failed"] = "paid"


@router.post("/simulate/{invoice_id}")
def simulate_payment(
    org_id: uuid.UUID,
    invoice_id: uuid.UUID,
    body: SimulateIn,
    user: CurrentUser,
    db: DbSession,
) -> dict:
    """The simulated gateway's 'pay' button (development only). It builds a signed webhook and hands it
    to the very same code that handles a real one."""
    load_membership(db, user, org_id, perm=MANAGE)
    gw = gateway.get_gateway()
    if gw is None or gw.name != "fake":
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not found")
    inv = db.get(BillingInvoice, invoice_id)
    if inv is None or inv.org_id != org_id or inv.provider != "fake" or not inv.provider_order_ref:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not found")
    mandate = db.scalar(
        select(GatewaySubscription).where(GatewaySubscription.ref == inv.provider_order_ref)
    )
    if mandate is not None:  # a plan with automatic payment reports as a mandate charge
        outcome = "subscription.halted" if body.outcome == "failed" else "subscription.charged"
        raw, sig = gw.simulate_body(outcome, None, inv.total_paise, subscription_ref=mandate.ref)  # type: ignore[attr-defined]
    else:
        outcome = "payment.failed" if body.outcome == "failed" else "payment.captured"
        raw, sig = gw.simulate_body(outcome, inv.provider_order_ref, inv.total_paise)  # type: ignore[attr-defined]
    result = service.process_webhook(db, gw, raw, {}, sig)
    db.refresh(inv)
    return {"result": result, "invoice": invoices.invoice_out(inv)}


# =========================================================================================
# the plan itself
# =========================================================================================
@router.post("/cancel")
def cancel(org_id: uuid.UUID, user: CurrentUser, db: DbSession) -> dict:
    return _set_cancel(org_id, True, user, db)


@router.post("/resume")
def resume(org_id: uuid.UUID, user: CurrentUser, db: DbSession) -> dict:
    return _set_cancel(org_id, False, user, db)


def _set_cancel(org_id: uuid.UUID, flag: bool, user, db) -> dict:
    load_membership(db, user, org_id, perm=MANAGE)
    enforce(db, "billing.edit", f"user:{user.id}")
    sub = db.get(Subscription, org_id)
    if sub is None or sub.period_end is None or sub.state != "active":
        raise _bad("nothing_to_cancel", "There is no paid plan running to cancel.", status.HTTP_409_CONFLICT)
    sub.cancel_at_period_end, sub.updated_at = flag, datetime.now(UTC)
    if flag:  # no further charges; keeping the plan again does not bring the mandate back
        autopay.stop(db, org_id)
        autopay.flush_cancels(db, org_id)
    audit(db, "billing.cancel_requested" if flag else "billing.cancel_withdrawn", org_id=org_id,
          actor=user.id, object_type="subscription", object_id=org_id)
    db.commit()
    return {"cancel_at_period_end": sub.cancel_at_period_end, "period_end": sub.period_end}


class ActivateIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    event_id: uuid.UUID


@router.post("/passes/{pass_id}/activate")
def activate_pass(
    org_id: uuid.UUID, pass_id: uuid.UUID, body: ActivateIn, user: CurrentUser, db: DbSession
) -> dict:
    load_membership(db, user, org_id, perm=MANAGE)
    enforce(db, "billing.edit", f"user:{user.id}")
    p = db.scalar(select(EventPass).where(EventPass.id == pass_id, EventPass.org_id == org_id).with_for_update())
    if p is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Pass not found")
    now = datetime.now(UTC)
    if p.activated_at is not None:
        raise _bad("already_used", "This pass is already in use.", status.HTTP_409_CONFLICT)
    if p.activate_by <= now:
        raise _bad("pass_expired", "This pass was not used in time.", status.HTTP_409_CONFLICT)
    ev = db.scalar(select(Event).where(Event.id == body.event_id, Event.org_id == org_id))
    if ev is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Event not found")
    if ev.state != "active":
        raise _bad("event_archived", "Restore the event before giving it a pass.", status.HTTP_409_CONFLICT)
    if entitlements.active_pass(db, ev.id, now) is not None:
        raise _bad("event_has_pass", "This event already has a pass running.", status.HTTP_409_CONFLICT)
    p.event_id, p.activated_at = ev.id, now
    p.expires_at = now + timedelta(days=p.valid_days)
    audit(db, "billing.pass_activated", org_id=org_id, event_id=ev.id, actor=user.id,
          object_type="event_pass", object_id=p.id, frames=p.frames)
    db.commit()
    return _pass_out(db, p, now)


# =========================================================================================
# invoices
# =========================================================================================
@router.get("/invoices")
def list_invoices(
    org_id: uuid.UUID,
    user: CurrentUser,
    db: DbSession,
    paginated: bool = False,
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
) -> list[dict] | dict:
    load_membership(db, user, org_id, perm=VIEW)
    query = select(BillingInvoice).where(BillingInvoice.org_id == org_id, BillingInvoice.state != "open")
    if not paginated:
        rows = db.scalars(query.order_by(BillingInvoice.created_at.desc()).limit(200)).all()
    else:
        total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
        rows = db.scalars(query.order_by(BillingInvoice.created_at.desc()).offset(offset).limit(limit)).all()
    out = []
    for r in rows:
        o = invoices.invoice_out(r)
        # the list needs no line items or addresses, only a one-line description of what was bought
        lines = o.pop("lines") or []
        o["description"] = (lines[0].get("description") if lines else None) or o["kind"]
        o.pop("customer"), o.pop("supplier")
        out.append(o)
    if paginated:
        return {"total": int(total), "items": out}
    return out


@router.get("/invoices/{invoice_id}")
def get_invoice(org_id: uuid.UUID, invoice_id: uuid.UUID, user: CurrentUser, db: DbSession) -> dict:
    load_membership(db, user, org_id, perm=VIEW)
    enforce(db, "billing.invoice", f"user:{user.id}")
    inv = db.get(BillingInvoice, invoice_id)
    if inv is None or inv.org_id != org_id or inv.state == "open":
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Invoice not found")
    out = invoices.invoice_out(inv)
    out["gst_percent"] = get_settings().gst_rate_percent
    out["review_note"] = (
        None
        if (inv.supplier or {}).get("certified")
        else "Layout draft: not reviewed by a chartered accountant and not a certified tax invoice until "
        "the supplier's registration details are set."
    )
    return out


# =========================================================================================
# the gateway's webhook
# =========================================================================================
@webhook_router.post("/webhook/{provider}")
async def webhook(provider: str, request: Request, db: DbSession) -> dict:
    enforce(db, "billing.webhook", client_ip(request))
    gw = gateway.get_gateway(provider) if provider == gateway.provider_name() else None
    if gw is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not found")
    raw = await request.body()
    if len(raw) > 64 * 1024:
        raise HTTPException(status.HTTP_413_CONTENT_TOO_LARGE, "Too large")
    headers = {k.lower(): v for k, v in request.headers.items()}
    sig = headers.get("x-razorpay-signature") or headers.get("x-signature")
    result = service.process_webhook(db, gw, raw, headers, sig)
    if result == "bad_signature":
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Bad signature")
    return {"status": result}


class DarkroomIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    contact_name: str = Field(min_length=2, max_length=120)
    email: EmailStr
    phone: str | None = Field(default=None, max_length=20)
    message: str = Field(min_length=10, max_length=2000)


@router.post("/darkroom", status_code=status.HTTP_201_CREATED)
def ask_about_darkroom(org_id: uuid.UUID, body: DarkroomIn, user: CurrentUser, db: DbSession) -> dict:
    """22.5: the custom plan is agreed by hand; this is how a studio asks."""
    load_membership(db, user, org_id, perm=MANAGE)
    enforce(db, "billing.edit", f"user:{user.id}")
    db.add(DarkroomRequest(
        org_id=org_id, user_id=user.id, contact_name=body.contact_name.strip(), email=str(body.email).lower(),
        phone=(body.phone or "").strip() or None, message=body.message.strip(),
    ))
    audit(db, "billing.darkroom_asked", org_id=org_id, actor=user.id)
    db.commit()
    return {"status": "received"}
