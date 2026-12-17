"""Phase 22: platform administration (`/api/admin`).

Only an account whose `is_platform_admin` flag was set from the server command line gets in; everyone
else gets the same 404 as for a page that does not exist. What an administrator can see is counts and
business facts about a workspace (name, owner contact, plan, usage numbers, invoices). They can NOT
open photos, faces, guests, the CRM or a portfolio, and the flag changes nothing in any workspace
route. Every change needs a written reason, is audited against the workspace, and shows up in that
workspace's own Activity so the owner can see it."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Query, status
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator
from sqlalchemy import func, select

from app import notifications
from app.api.billing import CheckoutIn
from app.audit import audit
from app.billing import catalog, entitlements, gateway, invoices, service
from app.config import get_settings
from app.deps import DbSession, PlatformAdmin
from app.models import (
    AuditEvent,
    BillingInvoice,
    BillingProfile,
    Event,
    EventPass,
    MediaAsset,
    Membership,
    Organization,
    PaymentEvent,
    Plan,
    Subscription,
    User,
)
from app.ratelimit import enforce

router = APIRouter(prefix="/api/admin", tags=["admin"])

Reason = Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=300)]


def _read(db, admin: User) -> None:
    enforce(db, "admin.read", f"user:{admin.id}")


def _write(db, admin: User) -> None:
    enforce(db, "admin.write", f"user:{admin.id}")


def _org(db, org_id: uuid.UUID) -> Organization:
    org = db.get(Organization, org_id)
    if org is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Workspace not found")
    return org


def _record(db, admin: User, org_id: uuid.UUID, action: str, reason: str, **meta) -> None:
    audit(db, action, org_id=org_id, actor=admin.id, object_type="workspace", object_id=org_id,
          reason=reason, **meta)


def _tell_owners(db, org_id: uuid.UUID, title: str, body: str | None = None) -> None:
    notifications.notify(
        db, org_id, notifications.admins_of(db, org_id), "billing.admin", title, body=body,
        link="/app/subscription",
    )


# =========================================================================================
# overview and lists
# =========================================================================================
@router.get("/overview")
def overview(admin: PlatformAdmin, db: DbSession) -> dict:
    _read(db, admin)
    total = db.scalar(select(func.count()).select_from(Organization)) or 0
    suspended = db.scalar(select(func.count()).where(Organization.suspended_at.is_not(None))) or 0
    by_plan: dict[str, int] = {}
    for key, n in db.execute(select(Subscription.plan_key, func.count()).group_by(Subscription.plan_key)):
        by_plan[key] = n
    with_sub = sum(by_plan.values())
    by_plan[catalog.FOUNDERS] = by_plan.get(catalog.FOUNDERS, 0) + (total - with_sub)
    by_state = dict(db.execute(select(Subscription.state, func.count()).group_by(Subscription.state)).all())
    mrr = 0
    for sub, plan in db.execute(
        select(Subscription, Plan).join(Plan, Plan.key == Subscription.plan_key).where(
            Subscription.state == "active", Subscription.complimentary.is_(False), Subscription.cycle.is_not(None)
        )
    ):
        price = (plan.prices or {}).get(sub.cycle)
        if price:
            mrr += round(price / catalog.CYCLE_MONTHS[sub.cycle])
    month = datetime.now(UTC).replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    paid_month = db.scalar(
        select(func.coalesce(func.sum(BillingInvoice.total_paise), 0)).where(
            BillingInvoice.series == "INV", BillingInvoice.state == "paid", BillingInvoice.paid_at >= month
        )
    )
    return {
        "workspaces": total, "suspended": suspended, "by_plan": by_plan, "by_state": by_state,
        "mrr_paise_estimate": mrr, "paid_this_month_paise": int(paid_month or 0),
        "open_orders": db.scalar(select(func.count()).where(BillingInvoice.state == "open")) or 0,
        "gateway": {"provider": gateway.provider_name(), "available": gateway.get_gateway() is not None},
        "note": "The monthly figure is an estimate from active paid plans at today's catalogue prices; "
        "it is not accounting.",
    }


def _owners(db, org_id: uuid.UUID) -> list[dict]:
    rows = db.execute(
        select(User.display_name, User.email, User.email_verified_at)
        .join(Membership, Membership.user_id == User.id)
        .where(Membership.org_id == org_id, Membership.role == "owner")
    ).all()
    return [{"name": n, "email": e, "verified": v is not None} for n, e, v in rows]


def _row(db, org: Organization) -> dict:
    ent = entitlements.effective(db, org)
    u = entitlements.usage_summary(db, org)
    return {
        "id": str(org.id), "name": org.name, "created_at": org.created_at,
        "owners": _owners(db, org.id), "plan_key": ent.plan_key, "plan_name": ent.plan_name,
        "state": ent.state, "period_end": ent.period_end, "suspended": org.suspended_at is not None,
        "frames_used": u["frames_used"], "events_used": u["events_used"], "seats_used": u["seats_used"],
        "frame_limit": ent.frame_limit,
    }


@router.get("/workspaces")
def workspaces(
    admin: PlatformAdmin,
    db: DbSession,
    q: Annotated[str | None, Query(max_length=100)] = None,
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
) -> dict:
    _read(db, admin)
    query = select(Organization)
    if q:
        like = f"%{q.strip()}%"
        owner_match = (
            select(Membership.org_id)
            .join(User, User.id == Membership.user_id)
            .where(Membership.role == "owner", User.email.ilike(like))
        )
        query = query.where(Organization.name.ilike(like) | Organization.id.in_(owner_match))
    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = db.scalars(query.order_by(Organization.created_at.desc()).offset(offset).limit(limit)).all()
    return {"total": total, "items": [_row(db, o) for o in rows]}


@router.get("/workspaces/{org_id}")
def workspace(org_id: uuid.UUID, admin: PlatformAdmin, db: DbSession) -> dict:
    _read(db, admin)
    org = _org(db, org_id)
    sub = db.get(Subscription, org_id)
    now = datetime.now(UTC)
    passes = db.scalars(select(EventPass).where(EventPass.org_id == org_id).order_by(EventPass.bought_at.desc()).limit(50)).all()
    invs = db.scalars(
        select(BillingInvoice).where(BillingInvoice.org_id == org_id).order_by(BillingInvoice.created_at.desc()).limit(50)
    ).all()
    actions = db.scalars(
        select(AuditEvent)
        .where(AuditEvent.org_id == org_id, AuditEvent.action.like("admin.%"))
        .order_by(AuditEvent.id.desc())
        .limit(30)
    ).all()
    bp = db.get(BillingProfile, org_id)
    return {
        **_row(db, org),
        "suspended_at": org.suspended_at, "suspended_reason": org.suspended_reason,
        "storage_quota_bytes": org.storage_quota_bytes,
        "subscription": None
        if sub is None
        else {
            "cycle": sub.cycle, "grace_until": sub.grace_until, "complimentary": sub.complimentary,
            "cancel_at_period_end": sub.cancel_at_period_end, "overrides": sub.overrides or {},
            "extra_frames": sub.extra_frames, "extra_seats": sub.extra_seats,
            "period_start": sub.period_start,
        },
        "billing_profile": None
        if bp is None
        else {"legal_name": bp.legal_name, "gstin": bp.gstin, "state_code": bp.state_code},
        "passes": [
            {"id": str(p.id), "kind": p.kind, "frames": p.frames, "activated_at": p.activated_at,
             "expires_at": p.expires_at, "event_id": str(p.event_id) if p.event_id else None,
             "active": bool(p.expires_at and p.expires_at > now)}
            for p in passes
        ],
        "invoices": [
            {k: v for k, v in invoices.invoice_out(i).items() if k not in ("lines", "customer", "supplier")}
            for i in invs
        ],
        "admin_actions": [
            {"at": a.created_at, "action": a.action, "reason": (a.meta or {}).get("reason"), "actor": str(a.actor_user_id)}
            for a in actions
        ],
        "photo_count": db.scalar(select(func.count()).where(MediaAsset.org_id == org_id, MediaAsset.deleted_at.is_(None))) or 0,
        "event_count": db.scalar(select(func.count()).where(Event.org_id == org_id)) or 0,
    }


# =========================================================================================
# changing a workspace
# =========================================================================================
class PlanChange(BaseModel):
    model_config = ConfigDict(extra="forbid")
    plan: str = Field(max_length=40)
    cycle: Literal["monthly", "quarterly", "half_yearly", "annual"] | None = None
    period_months: int | None = Field(default=None, ge=1, le=36)
    reason: Reason


@router.post("/workspaces/{org_id}/plan")
def change_plan(org_id: uuid.UUID, body: PlanChange, admin: PlatformAdmin, db: DbSession) -> dict:
    """Give a workspace a plan WITHOUT payment (complimentary): a gift, a pilot, a correction."""
    _write(db, admin)
    org = _org(db, org_id)
    plan = catalog.get_plan(db, body.plan)
    if plan is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Plan not found")
    now = datetime.now(UTC)
    sub = db.get(Subscription, org_id)
    if plan.key == catalog.FOUNDERS:
        if sub is not None:
            db.delete(sub)  # back to a founding workspace: no row, no limits
    else:
        if plan.kind in ("paid",) and not body.period_months:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT,
                {"code": "period_needed", "message": "Say for how many months the plan is given."},
            )
        sub = sub or Subscription(org_id=org_id, plan_key=plan.key)
        db.add(sub)
        sub.plan_key, sub.cycle, sub.state = plan.key, body.cycle if plan.kind == "paid" else None, "active"
        sub.complimentary = plan.kind == "paid"
        sub.period_start = now if body.period_months else None
        sub.period_end = invoices.add_months(now, body.period_months) if body.period_months else None
        sub.grace_until, sub.cancel_at_period_end, sub.updated_at = None, False, now
    _record(db, admin, org_id, "admin.plan_changed", body.reason, plan=plan.key, months=body.period_months)
    _tell_owners(db, org_id, "Your plan was changed by platform support", f"New plan: {plan.name}.")
    db.commit()
    return _row(db, org)


class Overrides(BaseModel):
    model_config = ConfigDict(extra="forbid")
    frames: int | None = Field(default=None, ge=0, le=100_000_000)
    events: int | None = Field(default=None, ge=0, le=1_000_000)
    seats: int | None = Field(default=None, ge=1, le=10_000)
    storage_bytes: int | None = Field(default=None, ge=0)
    clear: list[Literal["frames", "events", "seats", "storage_bytes"]] = []
    reason: Reason


@router.post("/workspaces/{org_id}/limits")
def set_limits(org_id: uuid.UUID, body: Overrides, admin: PlatformAdmin, db: DbSession) -> dict:
    _write(db, admin)
    org = _org(db, org_id)
    sub = db.get(Subscription, org_id)
    if sub is None and any(v is not None for v in (body.frames, body.events, body.seats)):
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            {"code": "founders", "message": "A founding workspace has no limits to change. Give it a plan first."},
        )
    ov = dict(sub.overrides or {}) if sub else {}
    for key in ("frames", "events", "seats"):
        v = getattr(body, key)
        if v is not None:
            ov[key] = v
        if key in body.clear:
            ov.pop(key, None)
    if sub is not None:
        sub.overrides, sub.updated_at = ov, datetime.now(UTC)
    if body.storage_bytes is not None:
        org.storage_quota_bytes = body.storage_bytes
    if "storage_bytes" in body.clear:
        org.storage_quota_bytes = None
    _record(db, admin, org_id, "admin.limits_changed", body.reason, limits=ov,
            storage_bytes=org.storage_quota_bytes)
    _tell_owners(db, org_id, "Your limits were changed by platform support")
    db.commit()
    return _row(db, org)


class Extend(BaseModel):
    model_config = ConfigDict(extra="forbid")
    days: int = Field(ge=1, le=366)
    reason: Reason


@router.post("/workspaces/{org_id}/extend")
def extend(org_id: uuid.UUID, body: Extend, admin: PlatformAdmin, db: DbSession) -> dict:
    _write(db, admin)
    org = _org(db, org_id)
    sub = db.get(Subscription, org_id)
    if sub is None or sub.period_end is None:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            {"code": "no_period", "message": "This workspace has no paid period to extend."},
        )
    now = datetime.now(UTC)
    base = max(sub.period_end, now)
    sub.period_end = base + timedelta(days=body.days)
    sub.state, sub.grace_until, sub.updated_at = "active", None, now
    _record(db, admin, org_id, "admin.period_extended", body.reason, days=body.days)
    _tell_owners(db, org_id, "Your plan period was extended by platform support")
    db.commit()
    return _row(db, org)


class GrantPass(BaseModel):
    model_config = ConfigDict(extra="forbid")
    sku: str = Field(max_length=20)
    reason: Reason


@router.post("/workspaces/{org_id}/passes", status_code=status.HTTP_201_CREATED)
def grant_pass(org_id: uuid.UUID, body: GrantPass, admin: PlatformAdmin, db: DbSession) -> dict:
    _write(db, admin)
    _org(db, org_id)
    s = catalog.PASS_SKUS.get(body.sku)
    if s is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Pass not found")
    now = datetime.now(UTC)
    for _ in range(s.count):
        db.add(
            EventPass(
                org_id=org_id, kind=s.kind, frames=s.frames, valid_days=s.valid_days, bought_at=now,
                activate_by=now + timedelta(days=catalog.PASS_ACTIVATE_WITHIN_DAYS), granted_by=admin.id,
            )
        )
    _record(db, admin, org_id, "admin.pass_granted", body.reason, sku=body.sku, count=s.count)
    _tell_owners(db, org_id, "Event passes were added by platform support", f"{s.label} x{s.count}")
    db.commit()
    return {"granted": s.count}


class Why(BaseModel):
    model_config = ConfigDict(extra="forbid")
    reason: Reason


@router.post("/workspaces/{org_id}/suspend")
def suspend(org_id: uuid.UUID, body: Why, admin: PlatformAdmin, db: DbSession) -> dict:
    _write(db, admin)
    org = _org(db, org_id)
    if org.suspended_at is None:
        org.suspended_at, org.suspended_reason = datetime.now(UTC), body.reason
        _record(db, admin, org_id, "admin.suspended", body.reason)
        _tell_owners(db, org_id, "Your workspace was suspended", "You can still view and download everything.")
    db.commit()
    return _row(db, org)


@router.post("/workspaces/{org_id}/unsuspend")
def unsuspend(org_id: uuid.UUID, body: Why, admin: PlatformAdmin, db: DbSession) -> dict:
    _write(db, admin)
    org = _org(db, org_id)
    if org.suspended_at is not None:
        org.suspended_at = org.suspended_reason = None
        _record(db, admin, org_id, "admin.unsuspended", body.reason)
        _tell_owners(db, org_id, "Your workspace was restored")
    db.commit()
    return _row(db, org)


# =========================================================================================
# money
# =========================================================================================
class RecordPayment(CheckoutIn):
    reference: Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=80)]
    reason: Reason


@router.post("/workspaces/{org_id}/record-payment", status_code=status.HTTP_201_CREATED)
def record_payment(
    org_id: uuid.UUID, body: RecordPayment, admin: PlatformAdmin, db: DbSession
) -> dict:
    """A payment that arrived outside the gateway (bank transfer, UPI link): make the order and mark it
    paid in one step. The reference (a bank reference, say) is kept on the invoice."""
    _write(db, admin)
    org = _org(db, org_id)
    try:
        if body.kind == "subscription":
            if not (body.plan and body.cycle):
                raise ValueError("missing_choice")
            inv = invoices.subscription_order(
                db, org, body.plan, body.cycle, extra_frames=body.extra_frames,
                extra_seats=body.extra_seats, created_by=admin.id,
            )
        elif body.kind == "addon":
            sub = db.get(Subscription, org_id)
            if sub is None or not body.addon:
                raise ValueError("no_paid_plan")
            inv = invoices.addon_order(db, org, sub, body.addon, body.qty, admin.id)
        else:
            if not body.sku:
                raise ValueError("missing_choice")
            inv = invoices.pass_order(db, org, body.sku, admin.id)
    except ValueError as exc:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, {"code": str(exc), "message": "That purchase is not possible."}
        ) from None
    invoices.mark_paid(db, inv, method="offline", payment_ref=body.reference)
    service.after_paid(db, inv, actor=admin.id, how="offline")
    _record(db, admin, org_id, "admin.payment_recorded", body.reason, number=inv.number,
            total_paise=inv.total_paise)
    db.commit()
    return invoices.invoice_out(inv)


class MarkPaid(BaseModel):
    model_config = ConfigDict(extra="forbid")
    reference: Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=80)]
    reason: Reason


@router.post("/invoices/{invoice_id}/mark-paid")
def mark_paid(invoice_id: uuid.UUID, body: MarkPaid, admin: PlatformAdmin, db: DbSession) -> dict:
    _write(db, admin)
    inv = db.scalar(select(BillingInvoice).where(BillingInvoice.id == invoice_id).with_for_update())
    if inv is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Invoice not found")
    if not invoices.mark_paid(db, inv, method="offline", payment_ref=body.reference):
        raise HTTPException(status.HTTP_409_CONFLICT, "This order is not waiting for payment.")
    service.after_paid(db, inv, actor=admin.id, how="offline")
    _record(db, admin, inv.org_id, "admin.payment_recorded", body.reason, number=inv.number,
            total_paise=inv.total_paise)
    db.commit()
    return invoices.invoice_out(inv)


@router.post("/invoices/{invoice_id}/credit-note", status_code=status.HTTP_201_CREATED)
def credit_note(invoice_id: uuid.UUID, body: Why, admin: PlatformAdmin, db: DbSession) -> dict:
    _write(db, admin)
    inv = db.scalar(select(BillingInvoice).where(BillingInvoice.id == invoice_id).with_for_update())
    if inv is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Invoice not found")
    cn = invoices.credit_note(db, inv, body.reason, admin.id)
    if cn is None:
        raise HTTPException(status.HTTP_409_CONFLICT, "Only a paid invoice that has no credit note can be credited.")
    _record(db, admin, inv.org_id, "admin.credit_note", body.reason, number=cn.number, of=inv.number)
    db.commit()
    return invoices.invoice_out(cn)


@router.get("/invoices")
def all_invoices(
    admin: PlatformAdmin,
    db: DbSession,
    state: Annotated[Literal["open", "paid", "void"] | None, Query()] = None,
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
) -> dict:
    _read(db, admin)
    q = select(BillingInvoice)
    if state:
        q = q.where(BillingInvoice.state == state)
    total = db.scalar(select(func.count()).select_from(q.subquery())) or 0
    rows = db.scalars(q.order_by(BillingInvoice.created_at.desc()).offset(offset).limit(limit)).all()
    names = {o.id: o.name for o in db.scalars(select(Organization).where(Organization.id.in_([r.org_id for r in rows])))} if rows else {}
    items = []
    for r in rows:
        d = {k: v for k, v in invoices.invoice_out(r).items() if k not in ("lines", "customer", "supplier")}
        d["org_id"], d["org_name"] = str(r.org_id), names.get(r.org_id)
        items.append(d)
    return {"total": total, "items": items}


# =========================================================================================
# the catalogue, the platform's own details, the webhook log
# =========================================================================================
@router.get("/plans")
def plans(admin: PlatformAdmin, db: DbSession) -> list[dict]:
    _read(db, admin)
    return [
        {"key": p.key, "name": p.name, "kind": p.kind, "frame_limit": p.frame_limit,
         "event_limit": p.live_event_limit, "seat_limit": p.seat_limit, "prices": p.prices or {},
         "active": p.active, "sort": p.sort}
        for p in catalog.list_plans(db, include_inactive=True)
    ]


class PlanEdit(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=40)
    frame_limit: int | None = Field(default=None, ge=0)
    event_limit: int | None = Field(default=None, ge=0)
    seat_limit: int | None = Field(default=None, ge=1)
    prices: dict[str, int] = {}
    active: bool = True
    reason: Reason

    @field_validator("prices")
    @classmethod
    def _prices(cls, v: dict[str, int]) -> dict[str, int]:
        for k, amount in v.items():
            if k not in catalog.CYCLE_MONTHS or amount < 0 or amount > 10_000_000_00:
                raise ValueError("prices are whole paise for monthly, quarterly, half_yearly, annual")
        return v


@router.put("/plans/{key}")
def edit_plan(key: str, body: PlanEdit, admin: PlatformAdmin, db: DbSession) -> dict:
    """Edit the catalogue. Applies to NEW purchases only: an invoice keeps the price it was made with
    and a running plan keeps its period."""
    _write(db, admin)
    p = catalog.get_plan(db, key)
    if p is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Plan not found")
    if p.kind == "paid" and body.active and not body.prices:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            {"code": "price_needed", "message": "A plan that is for sale needs at least one price."},
        )
    p.name, p.frame_limit, p.live_event_limit, p.seat_limit = body.name, body.frame_limit, body.event_limit, body.seat_limit
    p.prices, p.active, p.updated_at, p.updated_by = body.prices, body.active, datetime.now(UTC), admin.id
    audit(db, "admin.plan_edited", actor=admin.id, object_type="plan", object_id=key, reason=body.reason)
    db.commit()
    return {"key": p.key}


class SettingsIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    supplier_name: str | None = Field(default=None, max_length=150)
    supplier_gstin: str | None = Field(default=None, max_length=15)
    supplier_address: str | None = Field(default=None, max_length=400)
    sac_code: str | None = Field(default=None, max_length=12)
    invoice_footer: str | None = Field(default=None, max_length=400)
    grace_days: int = Field(default=7, ge=0, le=60)
    reason: Reason

    @field_validator("supplier_name", "supplier_gstin", "supplier_address", "sac_code", "invoice_footer", mode="before")
    @classmethod
    def _blank(cls, v):
        v = v.strip() if isinstance(v, str) else v
        return v or None


def _settings_out(ps) -> dict:
    return {
        "supplier_name": ps.supplier_name, "supplier_gstin": ps.supplier_gstin,
        "supplier_address": ps.supplier_address, "supplier_state_code": ps.supplier_state_code,
        "sac_code": ps.sac_code, "invoice_footer": ps.invoice_footer, "grace_days": ps.grace_days,
        "gst_percent": get_settings().gst_rate_percent,
    }


@router.get("/settings")
def get_platform_settings(admin: PlatformAdmin, db: DbSession) -> dict:
    _read(db, admin)
    return _settings_out(invoices.platform_settings(db))


@router.put("/settings")
def put_platform_settings(body: SettingsIn, admin: PlatformAdmin, db: DbSession) -> dict:
    _write(db, admin)
    gstin = body.supplier_gstin.upper() if body.supplier_gstin else None
    if gstin and not invoices.valid_gstin(gstin):
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            {"code": "gstin_invalid", "message": "That GSTIN is not valid. Check the 15 characters."},
        )
    ps = invoices.platform_settings(db)
    ps.supplier_name, ps.supplier_gstin, ps.supplier_address = body.supplier_name, gstin, body.supplier_address
    ps.supplier_state_code = invoices.gstin_state(gstin)
    ps.sac_code, ps.invoice_footer, ps.grace_days = body.sac_code, body.invoice_footer, body.grace_days
    ps.updated_at, ps.updated_by = datetime.now(UTC), admin.id
    audit(db, "admin.settings_saved", actor=admin.id, object_type="platform_setting", object_id="1", reason=body.reason)
    db.commit()
    return _settings_out(ps)


@router.get("/webhooks")
def webhooks(admin: PlatformAdmin, db: DbSession) -> list[dict]:
    _read(db, admin)
    rows = db.scalars(select(PaymentEvent).order_by(PaymentEvent.received_at.desc()).limit(100)).all()
    return [
        {"id": str(r.id), "provider": r.provider, "event_id": r.event_id, "kind": r.kind,
         "state": r.state, "note": r.note, "amount_paise": r.amount_paise, "received_at": r.received_at,
         "org_id": str(r.org_id) if r.org_id else None}
        for r in rows
    ]
