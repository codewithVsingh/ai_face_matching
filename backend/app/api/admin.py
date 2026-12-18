"""Phase 22: platform administration (`/api/admin`).

Only an account whose `is_platform_admin` flag was set from the server command line gets in; everyone
else gets the same 404 as for a page that does not exist. What an administrator can see is counts and
business facts about a workspace (name, owner contact, plan, usage numbers, invoices). They can NOT
open photos, faces, guests, the CRM or a portfolio, and the flag changes nothing in any workspace
route. Every change needs a written reason, is audited against the workspace, and shows up in that
workspace's own Activity so the owner can see it."""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime, timedelta
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator
from sqlalchemy import func, or_, select

from app import (
    account,
    mailer,
    mailtext,
    notifications,
    permissions,
    storage_capacity,
    storageops,
    usage,
)
from app.audit import audit
from app.billing import autopay, catalog, entitlements, gateway, invoices, refunds, service
from app.config import get_settings
from app.deps import DbSession, PlatformAdmin
from app.models import (
    ACCOUNT_TYPES,
    ROLES,
    UPLOAD_ACTIVE_STATES,
    AiUsage,
    AuditEvent,
    BillingInvoice,
    BillingProfile,
    DarkroomRequest,
    DeletionTombstone,
    DesktopDevice,
    Event,
    EventAssignment,
    EventPass,
    ExportJob,
    FaceEmbedding,
    GatewayRefund,
    MediaAsset,
    Membership,
    Organization,
    OutboundMessage,
    PaymentEvent,
    Plan,
    ProcessingJob,
    StorageObject,
    Subscription,
    UploadSession,
    User,
    UserSession,
    WorkerHeartbeat,
    WorkspaceInvitation,
)
from app.ratelimit import enforce
from app.storage import get_storage
from app.storage.providers import PROFILES

REAUTH_WINDOW = timedelta(minutes=15)


def admin_guard(request: Request, admin: PlatformAdmin) -> None:
    """22.2: outside development an administrator needs one-time codes; anything that changes something
    also needs the password typed in the last 15 minutes. (Everyone else already got a 404.)"""
    if get_settings().env not in ("dev", "test") and admin.totp_enabled_at is None:
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            {"code": "totp_setup_required",
             "message": "Turn on one-time codes (My sign-in) to use the admin console."},
        )
    if request.method in ("GET", "HEAD", "OPTIONS"):
        return
    typed = request.state.reauth_at
    if typed is None or datetime.now(UTC) - typed > REAUTH_WINDOW:
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            {"code": "reauth_required", "message": "Type your password again to continue."},
        )


def _tell_person(db, person: User, what: str) -> None:
    """D20: whoever an administrator changes is told, by e-mail and in the app."""
    account.mail_account(db, person, "account.admin_change", mailtext.account_changed_by_admin(person.display_name, what))
    org_id = account.first_org(db, person.id)
    if org_id is not None:
        notifications.notify(
            db, org_id, [person.id], "account.admin_change", "Platform support changed your account",
            body=f"They {what}.", link="/app/settings/security",
        )


router = APIRouter(prefix="/api/admin", tags=["admin"], dependencies=[Depends(admin_guard)])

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
    total = db.scalar(select(func.count()).select_from(Organization).where(Organization.deleted_at.is_(None))) or 0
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
            BillingInvoice.series == "INV", BillingInvoice.state == "paid", BillingInvoice.paid_at >= month,
            BillingInvoice.provider.is_distinct_from("fake"),  # practice payments are not money
        )
    )
    users_total = db.scalar(select(func.count()).select_from(User).where(User.deleted_at.is_(None))) or 0
    users_active = db.scalar(select(func.count()).where(User.is_active.is_(True))) or 0
    users_verified = db.scalar(select(func.count()).where(User.email_verified_at.is_not(None))) or 0
    by_acct: dict[str, int] = {}
    for acct, n in db.execute(select(User.account_type, func.count()).group_by(User.account_type)):
        key = acct or "invited"
        by_acct[key] = by_acct.get(key, 0) + int(n)
    storage_by_kind = {
        kind: int(b or 0)
        for kind, b in db.execute(select(StorageObject.kind, func.coalesce(func.sum(StorageObject.byte_size), 0)).group_by(StorageObject.kind))
    }
    export_bytes = int(
        db.scalar(select(func.coalesce(func.sum(ExportJob.byte_size), 0)).where(ExportJob.storage_key.is_not(None))) or 0
    )
    storage_original = storage_by_kind.get("original", 0)
    storage_total = sum(storage_by_kind.values()) + export_bytes
    settings = get_settings()
    default_pid = settings.storage_default_provider
    ps = invoices.platform_settings(db)
    stored_caps: dict[str, int | None] = dict(getattr(ps, "storage_caps", None) or {})
    storage_cap = storage_capacity.cap_for(default_pid, stored_caps)
    disk = storage_capacity.disk_usage() if default_pid == "local" else None
    state = storage_capacity.capacity(storage_total, storage_cap, disk)
    if storage_cap is None and disk:
        storage_cap = disk["total_bytes"]
    storage_free, storage_used_pct = state["free_bytes"], state["used_pct"]
    cutoff = datetime.now(UTC) - timedelta(seconds=60)
    workers_online = db.scalar(select(func.count()).where(WorkerHeartbeat.seen_at >= cutoff)) or 0
    return {
        "workspaces": total, "suspended": suspended, "by_plan": by_plan, "by_state": by_state,
        "mrr_paise_estimate": mrr, "paid_this_month_paise": int(paid_month or 0),
        "open_orders": db.scalar(select(func.count()).where(BillingInvoice.state == "open")) or 0,
        "gateway": {"provider": gateway.provider_name(), "available": gateway.get_gateway() is not None},
        "users_total": users_total, "users_active": users_active, "users_verified": users_verified,
        "users_by_account_type": by_acct,
        "storage_original_bytes": storage_original, "storage_total_bytes": storage_total,
        "storage_provider": default_pid, "storage_cap_bytes": storage_cap,
        "storage_free_bytes": storage_free, "storage_used_pct": storage_used_pct,
        "workers_online": int(workers_online),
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


def _storage_map(db, org_ids: list[uuid.UUID]) -> dict[uuid.UUID, dict[str, int]]:
    if not org_ids:
        return {}
    out: dict[uuid.UUID, dict[str, int]] = {oid: {"original": 0, "total": 0} for oid in org_ids}
    for oid, kind, total in db.execute(
        select(StorageObject.org_id, StorageObject.kind, func.coalesce(func.sum(StorageObject.byte_size), 0))
        .where(StorageObject.org_id.in_(org_ids))
        .group_by(StorageObject.org_id, StorageObject.kind)
    ):
        amt = int(total or 0)
        out[oid]["total"] += amt
        if kind == "original":
            out[oid]["original"] += amt
    for oid, total in db.execute(
        select(UploadSession.org_id, func.coalesce(func.sum(UploadSession.reserved_bytes), 0))
        .where(UploadSession.org_id.in_(org_ids), UploadSession.state.in_(UPLOAD_ACTIVE_STATES))
        .group_by(UploadSession.org_id)
    ):
        out[oid]["original"] += int(total or 0)
    for oid, total in db.execute(
        select(ExportJob.org_id, func.coalesce(func.sum(ExportJob.byte_size), 0))
        .where(ExportJob.org_id.in_(org_ids), ExportJob.storage_key.is_not(None))
        .group_by(ExportJob.org_id)
    ):
        out[oid]["total"] += int(total or 0)
    return out


def _row(db, org: Organization, st: dict[str, int] | None = None) -> dict:
    ent = entitlements.effective(db, org)
    u = entitlements.usage_summary(db, org)
    if st is None:
        st = _storage_map(db, [org.id]).get(org.id, {"original": 0, "total": 0})
    return {
        "id": str(org.id), "name": org.name, "created_at": org.created_at,
        "owners": _owners(db, org.id), "plan_key": ent.plan_key, "plan_name": ent.plan_name,
        "state": ent.state, "period_end": ent.period_end, "suspended": org.suspended_at is not None,
        "frames_used": u["frames_used"], "events_used": u["events_used"], "seats_used": u["seats_used"],
        "frame_limit": ent.frame_limit,
        "storage_original_bytes": st["original"], "storage_total_bytes": st["total"],
        "storage_quota_bytes": usage.quota_for(org),
    }


@router.get("/workspaces")
def workspaces(
    admin: PlatformAdmin,
    db: DbSession,
    q: Annotated[str | None, Query(max_length=100)] = None,
    plan: Annotated[str | None, Query(max_length=40)] = None,
    suspended: bool | None = None,
    sort: Literal["created_desc", "frames_desc", "storage_desc", "name_asc"] = "created_desc",
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
) -> dict:
    _read(db, admin)
    query = select(Organization).where(Organization.deleted_at.is_(None))
    if q:
        like = f"%{q.strip()}%"
        owner_match = (
            select(Membership.org_id)
            .join(User, User.id == Membership.user_id)
            .where(Membership.role == "owner", User.email.ilike(like))
        )
        query = query.where(Organization.name.ilike(like) | Organization.id.in_(owner_match))
    if plan:
        if plan == catalog.FOUNDERS:
            query = query.where(~Organization.id.in_(select(Subscription.org_id)))
        else:
            query = query.where(Organization.id.in_(select(Subscription.org_id).where(Subscription.plan_key == plan)))
    if suspended is True:
        query = query.where(Organization.suspended_at.is_not(None))
    elif suspended is False:
        query = query.where(Organization.suspended_at.is_(None))
    if sort == "name_asc":
        order_clauses = (func.lower(Organization.name).asc(), Organization.created_at.desc())
    elif sort == "frames_desc":
        frame_sub = (
            select(func.count(MediaAsset.id))
            .where(MediaAsset.org_id == Organization.id, MediaAsset.deleted_at.is_(None))
            .correlate(Organization)
            .scalar_subquery()
        )
        order_clauses = (frame_sub.desc(), Organization.created_at.desc())
    elif sort == "storage_desc":
        storage_sub = (
            select(func.coalesce(func.sum(StorageObject.byte_size), 0))
            .where(StorageObject.org_id == Organization.id, StorageObject.kind == "original")
            .correlate(Organization)
            .scalar_subquery()
        )
        order_clauses = (storage_sub.desc(), Organization.created_at.desc())
    else:
        order_clauses = (Organization.created_at.desc(),)
    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = db.scalars(query.order_by(*order_clauses).offset(offset).limit(limit)).all()
    st_map = _storage_map(db, [o.id for o in rows])
    return {"total": total, "items": [_row(db, o, st_map.get(o.id)) for o in rows]}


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
    u_sum = usage.summary(db, org)
    ev_rows = db.execute(
        select(Event.kind, Event.state, func.count()).where(Event.org_id == org_id).group_by(Event.kind, Event.state)
    ).all()
    ev_active = sum(int(n) for k, st_, n in ev_rows if k == "event" and st_ == "active")
    ev_archived = sum(int(n) for k, st_, n in ev_rows if st_ == "archived")
    galleries = sum(int(n) for k, st_, n in ev_rows if k == "gallery" and st_ == "active")
    job_counts = {
        st_: int(n)
        for st_, n in db.execute(
            select(ProcessingJob.state, func.count()).where(ProcessingJob.org_id == org_id).group_by(ProcessingJob.state)
        ).all()
    }
    quarantined = db.scalar(
        select(func.count()).where(
            MediaAsset.org_id == org_id, MediaAsset.status == "quarantined", MediaAsset.deleted_at.is_(None)
        )
    ) or 0
    faces_indexed = db.scalar(select(func.count()).where(FaceEmbedding.org_id == org_id)) or 0
    ai_row = db.execute(
        select(
            func.count(),
            func.coalesce(func.sum(AiUsage.prompt_tokens), 0),
            func.coalesce(func.sum(AiUsage.completion_tokens), 0),
        ).where(AiUsage.org_id == org_id, AiUsage.created_at >= now - timedelta(days=30))
    ).one()
    inv_pending = db.scalar(
        select(func.count()).where(
            WorkspaceInvitation.org_id == org_id,
            WorkspaceInvitation.accepted_at.is_(None),
            WorkspaceInvitation.expires_at > now,
        )
    ) or 0
    assign_counts = {
        uid: int(n)
        for uid, n in db.execute(
            select(EventAssignment.user_id, func.count())
            .where(EventAssignment.org_id == org_id)
            .group_by(EventAssignment.user_id)
        ).all()
    }
    member_rows = db.execute(
        select(Membership, User)
        .join(User, User.id == Membership.user_id)
        .where(Membership.org_id == org_id)
        .order_by(Membership.created_at.asc())
    ).all()
    members = [
        {
            "user_id": str(u.id),
            "name": u.display_name,
            "email": u.email,
            "account_type": u.account_type,
            "is_active": u.is_active,
            "email_verified": u.email_verified_at is not None,
            "role": m.role,
            "role_label": permissions.ROLE_LABELS.get(m.role, m.role),
            "granted_permissions": list(m.permissions or []),
            "effective_permissions_count": len(permissions.resolve_member_permissions(m.role, m.permissions)),
            "event_assignments_count": assign_counts.get(u.id, 0),
            "joined_at": m.created_at,
        }
        for m, u in member_rows
    ]
    return {
        **_row(db, org, {"original": u_sum.charged_bytes, "total": u_sum.original_bytes + u_sum.preview_bytes + u_sum.thumbnail_bytes + u_sum.export_bytes}),
        "suspended_at": org.suspended_at, "suspended_reason": org.suspended_reason,
        "storage": {
            "original_bytes": u_sum.original_bytes,
            "preview_bytes": u_sum.preview_bytes,
            "small_bytes": u_sum.thumbnail_bytes,
            "export_bytes": u_sum.export_bytes,
            "reserved_bytes": u_sum.reserved_bytes,
            "total_bytes": u_sum.original_bytes + u_sum.preview_bytes + u_sum.thumbnail_bytes + u_sum.export_bytes,
            "charged_bytes": u_sum.charged_bytes,
            "available_bytes": u_sum.available_bytes,
            "quota_bytes": u_sum.quota_bytes,
            "pending_uploads": u_sum.pending_uploads,
        },
        "events_breakdown": {"active": ev_active, "archived": ev_archived, "galleries": galleries},
        "processing": {
            "queued": job_counts.get("queued", 0),
            "leased": job_counts.get("leased", 0),
            "failed": job_counts.get("failed", 0),
            "quarantined_assets": int(quarantined),
            "faces_indexed": int(faces_indexed),
        },
        "ai_30d": {
            "calls": int(ai_row[0] or 0),
            "prompt_tokens": int(ai_row[1] or 0),
            "completion_tokens": int(ai_row[2] or 0),
        },
        "invitations_pending": int(inv_pending),
        "members": members,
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
            {
                **{k: v for k, v in invoices.invoice_out(i, include_admin_fields=True).items() if k not in ("lines", "customer", "supplier")},
                "description": ((i.lines or [{}])[0].get("description") if i.lines else None) or i.kind,
            }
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
    autopay.stop(db, org_id)  # a plan given here replaces whatever was being charged for
    autopay.flush_cancels(db, org_id)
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
        autopay.stop(db, org_id)  # a suspended workspace is not charged
        autopay.flush_cancels(db, org_id)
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
_OfflineChannel = Literal["bank", "upi", "cash", "cheque", "card", "other"]
_TransferMode = Literal["IMPS", "NEFT", "RTGS", "SWIFT", "Wire"]


def _empty_to_none(v):
    if isinstance(v, str):
        v = v.strip()
        return v or None
    return v


class ManualLineIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    description: Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=200)]
    quantity: int = Field(default=1, ge=1, le=1000)
    unit_paise: int = Field(ge=100, le=50_000_000_00)


class _OfflineMetaBase(BaseModel):
    model_config = ConfigDict(extra="forbid")
    channel: _OfflineChannel = "other"
    received_on: date | None = None
    payer_name: Annotated[str | None, StringConstraints(strip_whitespace=True, max_length=120)] = None
    payer_contact: Annotated[str | None, StringConstraints(strip_whitespace=True, max_length=80)] = None
    bank_name: Annotated[str | None, StringConstraints(strip_whitespace=True, max_length=120)] = None
    transfer_mode: _TransferMode | None = None
    account_last4: Annotated[str | None, StringConstraints(strip_whitespace=True, pattern=r"^\d{4}$")] = None
    upi_id: Annotated[str | None, StringConstraints(strip_whitespace=True, max_length=100)] = None
    upi_app: Annotated[str | None, StringConstraints(strip_whitespace=True, max_length=40)] = None
    cheque_number: Annotated[str | None, StringConstraints(strip_whitespace=True, max_length=30)] = None
    cheque_date: date | None = None
    branch: Annotated[str | None, StringConstraints(strip_whitespace=True, max_length=100)] = None
    card_network: Annotated[str | None, StringConstraints(strip_whitespace=True, max_length=30)] = None
    card_last4: Annotated[str | None, StringConstraints(strip_whitespace=True, pattern=r"^\d{4}$")] = None
    custom_method: Annotated[str | None, StringConstraints(strip_whitespace=True, max_length=60)] = None
    notes: Annotated[str | None, StringConstraints(strip_whitespace=True, max_length=400)] = None

    @field_validator(
        "received_on",
        "payer_name",
        "payer_contact",
        "bank_name",
        "transfer_mode",
        "account_last4",
        "upi_id",
        "upi_app",
        "cheque_number",
        "cheque_date",
        "branch",
        "card_network",
        "card_last4",
        "custom_method",
        "notes",
        mode="before",
    )
    @classmethod
    def _clean_blank(cls, v):
        return _empty_to_none(v)


def _build_payment_details(body: _OfflineMetaBase, reference: str | None) -> dict:
    details: dict[str, object] = {
        "channel": body.channel,
        "received_on": (body.received_on or datetime.now(invoices.IST).date()).isoformat(),
    }
    if reference:
        details["reference"] = reference
    for key in (
        "payer_name",
        "payer_contact",
        "bank_name",
        "transfer_mode",
        "account_last4",
        "upi_id",
        "upi_app",
        "cheque_number",
        "branch",
        "card_network",
        "card_last4",
        "custom_method",
        "notes",
    ):
        val = getattr(body, key)
        if val:
            details[key] = val
    if body.cheque_date is not None:
        details["cheque_date"] = body.cheque_date.isoformat()
    return details


class RecordPayment(_OfflineMetaBase):
    kind: Literal["subscription", "addon", "pass", "manual"]
    plan: str | None = Field(default=None, max_length=40)
    cycle: Literal["monthly", "quarterly", "half_yearly", "annual"] | None = None
    extra_frames: int = Field(default=0, ge=0, le=60)
    extra_seats: int = Field(default=0, ge=0, le=50)
    addon: Literal["frames", "seats"] | None = None
    qty: int = Field(default=1, ge=1, le=60)
    sku: str | None = Field(default=None, max_length=20)
    lines: list[ManualLineIn] = Field(default_factory=list, max_length=20)
    collect_now: bool = True
    reference: Annotated[str | None, StringConstraints(strip_whitespace=True, max_length=80)] = None
    reason: Reason

    @field_validator("plan", "cycle", "addon", "sku", "reference", mode="before")
    @classmethod
    def _clean_order_blanks(cls, v):
        return _empty_to_none(v)


@router.post("/workspaces/{org_id}/record-payment", status_code=status.HTTP_201_CREATED)
def record_payment(
    org_id: uuid.UUID, body: RecordPayment, admin: PlatformAdmin, db: DbSession
) -> dict:
    """Collect an offline payment (bank transfer, UPI, cash, cheque, card, manual charge) or raise
    an open order awaiting offline payment. Platform administrators only."""
    _write(db, admin)
    org = _org(db, org_id)
    if body.collect_now and (not body.reference or len(body.reference.strip()) < 2):
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            {"code": "reference_required", "message": "Enter a payment reference or UTR (at least 2 characters)."},
        )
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
        elif body.kind == "manual":
            if not body.lines:
                raise ValueError("missing_lines")
            line_dicts = [
                invoices.line(item.description, item.quantity, item.unit_paise)
                for item in body.lines
            ]
            inv = invoices.manual_order(db, org, line_dicts, reason=body.reason, created_by=admin.id)
        else:
            if not body.sku:
                raise ValueError("missing_choice")
            inv = invoices.pass_order(db, org, body.sku, admin.id)
    except ValueError as exc:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, {"code": str(exc), "message": "That purchase is not possible."}
        ) from None
    if body.collect_now:
        ref = (body.reference or "").strip()
        details = _build_payment_details(body, ref)
        invoices.mark_paid(
            db,
            inv,
            method="offline",
            payment_ref=ref,
            channel=body.channel,
            payment_details=details,
            collected_by=admin.id,
        )
        inv.reason = body.reason
        service.after_paid(db, inv, actor=admin.id, how=f"offline:{body.channel}")
        _record(
            db,
            admin,
            org_id,
            "admin.payment_recorded",
            body.reason,
            number=inv.number,
            total_paise=inv.total_paise,
            channel=body.channel,
            reference=ref,
        )
    else:
        _record(
            db,
            admin,
            org_id,
            "admin.invoice_created",
            body.reason,
            invoice_id=str(inv.id),
            kind=inv.kind,
            total_paise=inv.total_paise,
        )
        _tell_owners(
            db,
            org_id,
            "An invoice order was raised by platform support",
            f"Amount: {service.rupees(inv.total_paise)} including GST.",
        )
    db.commit()
    return invoices.invoice_out(inv, include_admin_fields=True)


class MarkPaid(_OfflineMetaBase):
    reference: Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=80)]
    reason: Reason


@router.post("/invoices/{invoice_id}/mark-paid")
def mark_paid(invoice_id: uuid.UUID, body: MarkPaid, admin: PlatformAdmin, db: DbSession) -> dict:
    _write(db, admin)
    inv = db.scalar(select(BillingInvoice).where(BillingInvoice.id == invoice_id).with_for_update())
    if inv is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Invoice not found")
    details = _build_payment_details(body, body.reference)
    if not invoices.mark_paid(
        db,
        inv,
        method="offline",
        payment_ref=body.reference,
        channel=body.channel,
        payment_details=details,
        collected_by=admin.id,
    ):
        raise HTTPException(status.HTTP_409_CONFLICT, "This order is not waiting for payment.")
    inv.reason = body.reason
    service.after_paid(db, inv, actor=admin.id, how=f"offline:{body.channel}")
    _record(
        db,
        admin,
        inv.org_id,
        "admin.payment_recorded",
        body.reason,
        number=inv.number,
        total_paise=inv.total_paise,
        channel=body.channel,
        reference=body.reference,
    )
    db.commit()
    return invoices.invoice_out(inv, include_admin_fields=True)


@router.post("/invoices/{invoice_id}/void")
def void_invoice(invoice_id: uuid.UUID, body: Why, admin: PlatformAdmin, db: DbSession) -> dict:
    _write(db, admin)
    inv = db.scalar(select(BillingInvoice).where(BillingInvoice.id == invoice_id).with_for_update())
    if inv is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Invoice not found")
    if not invoices.void_order(db, inv, body.reason):
        raise HTTPException(status.HTTP_409_CONFLICT, "Only an open order can be cancelled.")
    _record(db, admin, inv.org_id, "admin.invoice_voided", body.reason, invoice_id=str(inv.id), total_paise=inv.total_paise)
    db.commit()
    return invoices.invoice_out(inv, include_admin_fields=True)


class CreditIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    amount_paise: int | None = Field(default=None, ge=1)  # GST included; absent = all that is left
    reason: Reason


@router.post("/invoices/{invoice_id}/refund")
def refund_invoice(invoice_id: uuid.UUID, body: CreditIn, admin: PlatformAdmin, db: DbSession) -> dict:
    """Return money through the gateway it came by. The credit note is made when the gateway confirms;
    a refund does not by itself change the plan."""
    _write(db, admin)
    inv = db.scalar(select(BillingInvoice).where(BillingInvoice.id == invoice_id).with_for_update())
    if inv is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Invoice not found")
    gw = gateway.get_gateway(inv.provider) if inv.provider else None
    available = refunds.refundable_invoice(db, inv)
    lost = refunds.unanswered(db, inv.org_id, inv.provider_payment_ref)
    if gw is None or (available <= 0 and lost is None):
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            {"code": "not_refundable", "message": "Nothing of this invoice can be returned through a gateway."},
        )
    org_id, number = inv.org_id, inv.number
    amount = body.amount_paise or (lost.amount_paise if lost else available)
    _record(db, admin, org_id, "admin.refund", body.reason, of=number, amount_paise=amount)
    try:
        row = refunds.request(
            db, gw, org_id=org_id, scope="platform", payment_ref=inv.provider_payment_ref, amount=amount,
            invoice_id=inv.id, reason=body.reason, user_id=admin.id, available=available,
        )
    except refunds.RefundRefused as exc:
        raise HTTPException(exc.status, {"code": exc.code, "message": exc.message}) from None
    return {"state": row.state, "amount_paise": row.amount_paise}


@router.post("/invoices/{invoice_id}/credit-note", status_code=status.HTTP_201_CREATED)
def credit_note(invoice_id: uuid.UUID, body: CreditIn, admin: PlatformAdmin, db: DbSession) -> dict:
    _write(db, admin)
    inv = db.scalar(select(BillingInvoice).where(BillingInvoice.id == invoice_id).with_for_update())
    if inv is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Invoice not found")
    cn = invoices.credit_note(db, inv, body.reason, admin.id, amount_paise=body.amount_paise)
    if cn is None:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "Only a paid invoice can be credited, and not for more than is left of it.",
        )
    _record(db, admin, inv.org_id, "admin.credit_note", body.reason, number=cn.number, of=inv.number)
    db.commit()
    return invoices.invoice_out(cn, include_admin_fields=True)


@router.get("/invoices/{invoice_id}")
def invoice_detail(invoice_id: uuid.UUID, admin: PlatformAdmin, db: DbSession) -> dict:
    _read(db, admin)
    inv = db.get(BillingInvoice, invoice_id)
    if inv is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Invoice not found")
    org = db.get(Organization, inv.org_id)
    collector = db.get(User, inv.collected_by) if inv.collected_by else None
    out = invoices.invoice_out(inv, include_admin_fields=True)
    out["org_id"] = str(inv.org_id)
    out["org_name"] = org.name if org else None
    out["collected_by_email"] = collector.email if collector else None
    out["collected_by_name"] = collector.display_name if collector else None
    out["gst_percent"] = get_settings().gst_rate_percent
    out["review_note"] = (
        None
        if (inv.supplier or {}).get("certified")
        else "Layout draft: not reviewed by a chartered accountant and not a certified tax invoice until "
        "the supplier's registration details are set."
    )
    out["credited_paise"] = invoices.credited_paise(db, inv)
    out["refundable_paise"] = refunds.refundable_invoice(db, inv) if gateway.get_gateway(inv.provider) else 0
    out["refunds"] = [
        {"amount_paise": r.amount_paise, "state": r.state, "created_at": r.created_at}
        for r in db.scalars(
            select(GatewayRefund)
            .where(GatewayRefund.scope == "platform", GatewayRefund.invoice_id == inv.id)
            .order_by(GatewayRefund.created_at)
        )
    ]
    return out


def _invoice_summary(db) -> dict:
    month_start = datetime.now(UTC).replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    total_collected = db.scalar(
        select(func.coalesce(func.sum(BillingInvoice.total_paise), 0)).where(
            BillingInvoice.state == "paid",
            BillingInvoice.series == "INV",
            BillingInvoice.voided_at.is_(None),
            BillingInvoice.provider.is_distinct_from("fake"),
        )
    ) or 0
    paid_month = db.scalar(
        select(func.coalesce(func.sum(BillingInvoice.total_paise), 0)).where(
            BillingInvoice.state == "paid",
            BillingInvoice.series == "INV",
            BillingInvoice.voided_at.is_(None),
            BillingInvoice.paid_at >= month_start,
            BillingInvoice.provider.is_distinct_from("fake"),
        )
    ) or 0
    offline_row = db.execute(
        select(func.count(), func.coalesce(func.sum(BillingInvoice.total_paise), 0)).where(
            BillingInvoice.state == "paid",
            BillingInvoice.series == "INV",
            BillingInvoice.voided_at.is_(None),
            BillingInvoice.paid_method == "offline",
        )
    ).one()
    paid_count = db.scalar(
        select(func.count()).where(BillingInvoice.state == "paid", BillingInvoice.series == "INV")
    ) or 0
    open_row = db.execute(
        select(func.count(), func.coalesce(func.sum(BillingInvoice.total_paise), 0)).where(
            BillingInvoice.state == "open"
        )
    ).one()
    return {
        "total_collected_paise": int(total_collected),
        "paid_this_month_paise": int(paid_month),
        "offline_count": int(offline_row[0] or 0),
        "offline_collected_paise": int(offline_row[1] or 0),
        "paid_count": int(paid_count),
        "open_count": int(open_row[0] or 0),
        "open_paise": int(open_row[1] or 0),
    }


@router.get("/invoices")
def all_invoices(
    admin: PlatformAdmin,
    db: DbSession,
    org_id: uuid.UUID | None = None,
    q: Annotated[str | None, Query(max_length=100)] = None,
    state: Annotated[Literal["open", "paid", "credited", "void"] | None, Query()] = None,
    channel: Annotated[Literal["gateway", "bank", "upi", "cash", "cheque", "card", "other"] | None, Query()] = None,
    kind: Annotated[Literal["subscription", "event_pass", "addon", "manual", "credit_note"] | None, Query()] = None,
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
) -> dict:
    _read(db, admin)
    query = select(BillingInvoice)
    if org_id is not None:
        query = query.where(BillingInvoice.org_id == org_id)
    if state == "credited":
        query = query.where(BillingInvoice.state == "paid", BillingInvoice.voided_at.is_not(None))
    elif state:
        query = query.where(BillingInvoice.state == state)
    if channel:
        query = query.where(BillingInvoice.payment_channel == channel)
    if kind:
        query = query.where(BillingInvoice.kind == kind)
    if q:
        like = f"%{q.strip()}%"
        org_match = select(Organization.id).where(Organization.name.ilike(like))
        query = query.where(
            or_(
                BillingInvoice.number.ilike(like),
                BillingInvoice.provider_payment_ref.ilike(like),
                BillingInvoice.reason.ilike(like),
                BillingInvoice.org_id.in_(org_match),
                BillingInvoice.payment_details["upi_id"].astext.ilike(like),
                BillingInvoice.payment_details["payer_name"].astext.ilike(like),
                BillingInvoice.payment_details["bank_name"].astext.ilike(like),
                BillingInvoice.payment_details["cheque_number"].astext.ilike(like),
            )
        )
    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = db.scalars(query.order_by(BillingInvoice.created_at.desc()).offset(offset).limit(limit)).all()
    names = {o.id: o.name for o in db.scalars(select(Organization).where(Organization.id.in_([r.org_id for r in rows])))} if rows else {}
    items = []
    for r in rows:
        d = {k: v for k, v in invoices.invoice_out(r, include_admin_fields=True).items() if k not in ("lines", "customer", "supplier")}
        lines = r.lines or []
        d["description"] = (lines[0].get("description") if lines else None) or r.kind
        d["payer_name"] = (r.payment_details or {}).get("payer_name")
        d["org_id"], d["org_name"] = str(r.org_id), names.get(r.org_id)
        items.append(d)
    return {"total": int(total), "summary": _invoice_summary(db), "items": items}


# =========================================================================================
# the catalogue, the platform's own details, the webhook log
# =========================================================================================
@router.get("/plans")
def plans(admin: PlatformAdmin, db: DbSession) -> list[dict]:
    _read(db, admin)
    return [
        {"key": p.key, "name": p.name, "kind": p.kind, "frame_limit": p.frame_limit,
         "event_limit": p.live_event_limit, "seat_limit": p.seat_limit, "prices": p.prices or {},
         "message_allowance": p.message_allowance,
         "features": sorted(catalog.FEATURES if p.features is None else p.features),
         "cull_allowance": p.cull_allowance, "gallery_days": p.gallery_days,
         "active": p.active, "sort": p.sort}
        for p in catalog.list_plans(db, include_inactive=True)
    ]


class PlanEdit(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=40)
    frame_limit: int | None = Field(default=None, ge=0)
    event_limit: int | None = Field(default=None, ge=0)
    seat_limit: int | None = Field(default=None, ge=1)
    message_allowance: int | None = Field(default=None, ge=0, le=1_000_000)  # SMS + WhatsApp a month
    features: list[str] | None = None  # 22.5
    cull_allowance: int | None = Field(default=None, ge=0, le=10_000_000)
    gallery_days: int | None = Field(default=None, ge=1, le=3650)
    prices: dict[str, int] = {}
    active: bool = True
    reason: Reason

    @field_validator("features")
    @classmethod
    def _features(cls, v: list[str] | None) -> list[str] | None:
        if v is not None and not set(v) <= set(catalog.FEATURES):
            raise ValueError("unknown feature")
        return None if v is None else sorted(set(v))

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
    if "message_allowance" in body.model_fields_set:
        p.message_allowance = body.message_allowance
    for name in ("features", "cull_allowance", "gallery_days"):  # only what was sent
        if name in body.model_fields_set:
            setattr(p, name, getattr(body, name))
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
    free_workspace_limit: int | None = Field(default=None, ge=1, le=10)  # 22.5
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
        "free_workspace_limit": ps.free_workspace_limit,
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
    if body.free_workspace_limit is not None:
        ps.free_workspace_limit = body.free_workspace_limit
    ps.updated_at, ps.updated_by = datetime.now(UTC), admin.id
    audit(db, "admin.settings_saved", actor=admin.id, object_type="platform_setting", object_id="1", reason=body.reason)
    db.commit()
    return _settings_out(ps)


@router.get("/webhooks")
def webhooks(
    admin: PlatformAdmin,
    db: DbSession,
    paginated: bool = False,
    provider: Annotated[str | None, Query(max_length=40)] = None,
    state: Annotated[str | None, Query(max_length=30)] = None,
    q: Annotated[str | None, Query(max_length=100)] = None,
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
) -> list[dict] | dict:
    _read(db, admin)
    if not paginated:
        rows = db.scalars(select(PaymentEvent).order_by(PaymentEvent.received_at.desc()).limit(100)).all()
        return [
            {"id": str(r.id), "provider": r.provider, "event_id": r.event_id, "kind": r.kind,
             "state": r.state, "note": r.note, "amount_paise": r.amount_paise, "received_at": r.received_at,
             "org_id": str(r.org_id) if r.org_id else None}
            for r in rows
        ]
    query = select(PaymentEvent)
    if provider:
        query = query.where(PaymentEvent.provider == provider)
    if state:
        query = query.where(PaymentEvent.state == state)
    if q:
        like = f"%{q.strip()}%"
        org_match = select(Organization.id).where(Organization.name.ilike(like))
        query = query.where(
            or_(
                PaymentEvent.event_id.ilike(like),
                PaymentEvent.kind.ilike(like),
                PaymentEvent.note.ilike(like),
                PaymentEvent.ref.ilike(like),
                PaymentEvent.org_id.in_(org_match),
            )
        )
    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = db.scalars(query.order_by(PaymentEvent.received_at.desc()).offset(offset).limit(limit)).all()
    org_ids = {r.org_id for r in rows if r.org_id}
    org_names = (
        {o.id: o.name for o in db.scalars(select(Organization).where(Organization.id.in_(org_ids)))}
        if org_ids
        else {}
    )
    return {
        "total": int(total),
        "items": [
            {
                "id": str(r.id), "provider": r.provider, "event_id": r.event_id, "kind": r.kind,
                "state": r.state, "note": r.note, "amount_paise": r.amount_paise, "received_at": r.received_at,
                "org_id": str(r.org_id) if r.org_id else None,
                "org_name": org_names.get(r.org_id) if r.org_id else None,
            }
            for r in rows
        ],
    }


# =========================================================================================
# users & access directory
# =========================================================================================
def _user_summary(db) -> dict:
    total = db.scalar(select(func.count()).select_from(User).where(User.deleted_at.is_(None))) or 0
    active = db.scalar(select(func.count()).where(User.is_active.is_(True))) or 0
    verified = db.scalar(select(func.count()).where(User.email_verified_at.is_not(None))) or 0
    admins = db.scalar(select(func.count()).where(User.is_platform_admin.is_(True))) or 0
    by_type: dict[str, int] = {}
    for acct, n in db.execute(select(User.account_type, func.count()).group_by(User.account_type)):
        k = acct or "invited"
        by_type[k] = by_type.get(k, 0) + int(n)
    return {
        "total": int(total),
        "active": int(active),
        "disabled": int(total - active),
        "verified": int(verified),
        "admins": int(admins),
        "by_account_type": by_type,
    }


def _user_obj(db, user_id: uuid.UUID) -> User:
    u = db.get(User, user_id)
    if u is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "User not found")
    return u


@router.get("/users")
def users(
    admin: PlatformAdmin,
    db: DbSession,
    q: Annotated[str | None, Query(max_length=100)] = None,
    account_type: Annotated[Literal["photographer", "studio", "organizer", "invited"] | None, Query()] = None,
    user_status: Annotated[Literal["active", "disabled"] | None, Query(alias="status")] = None,
    verified: bool | None = None,
    role: Annotated[str | None, Query(max_length=30)] = None,
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
) -> dict:
    _read(db, admin)
    if role and role not in ROLES:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Unknown role filter")
    query = select(User).where(User.deleted_at.is_(None))
    if q:
        like = f"%{q.strip()}%"
        query = query.where(User.email.ilike(like) | User.display_name.ilike(like))
    if account_type == "invited":
        query = query.where(User.account_type.is_(None))
    elif account_type is not None:
        query = query.where(User.account_type == account_type)
    if user_status == "active":
        query = query.where(User.is_active.is_(True))
    elif user_status == "disabled":
        query = query.where(User.is_active.is_(False))
    if verified is True:
        query = query.where(User.email_verified_at.is_not(None))
    elif verified is False:
        query = query.where(User.email_verified_at.is_(None))
    if role:
        query = query.where(User.id.in_(select(Membership.user_id).where(Membership.role == role)))

    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = db.scalars(query.order_by(User.created_at.desc()).offset(offset).limit(limit)).all()
    uids = [u.id for u in rows]
    now = datetime.now(UTC)

    mem_by_user: dict[uuid.UUID, list[str]] = {uid: [] for uid in uids}
    if uids:
        for uid, r in db.execute(select(Membership.user_id, Membership.role).where(Membership.user_id.in_(uids))):
            mem_by_user[uid].append(r)

    sess_by_user: dict[uuid.UUID, int] = {}
    if uids:
        for uid, n in db.execute(
            select(UserSession.user_id, func.count())
            .where(
                UserSession.user_id.in_(uids),
                UserSession.revoked_at.is_(None),
                UserSession.expires_at > now,
            )
            .group_by(UserSession.user_id)
        ):
            sess_by_user[uid] = int(n)

    items = [
        {
            "id": str(u.id),
            "email": u.email,
            "display_name": u.display_name,
            "account_type": u.account_type,
            "can_create_workspace": permissions.can_create_workspace(u.account_type),
            "is_active": u.is_active,
            "email_verified": u.email_verified_at is not None,
            "is_platform_admin": u.is_platform_admin,
            "created_at": u.created_at,
            "workspaces_count": len(mem_by_user[u.id]),
            "roles": sorted(set(mem_by_user[u.id])),
            "active_sessions_count": sess_by_user.get(u.id, 0),
        }
        for u in rows
    ]
    return {"total": int(total), "summary": _user_summary(db), "items": items}


@router.get("/users/{user_id}")
def user_detail(user_id: uuid.UUID, admin: PlatformAdmin, db: DbSession) -> dict:
    _read(db, admin)
    u = _user_obj(db, user_id)
    now = datetime.now(UTC)
    active_sessions = db.scalar(
        select(func.count()).where(
            UserSession.user_id == u.id,
            UserSession.revoked_at.is_(None),
            UserSession.expires_at > now,
        )
    ) or 0
    mem_rows = db.execute(
        select(Membership, Organization)
        .join(Organization, Organization.id == Membership.org_id)
        .where(Membership.user_id == u.id)
        .order_by(Membership.created_at.asc())
    ).all()
    assign_counts = {
        oid: int(n)
        for oid, n in db.execute(
            select(EventAssignment.org_id, func.count())
            .where(EventAssignment.user_id == u.id)
            .group_by(EventAssignment.org_id)
        ).all()
    }
    memberships = []
    for m, org in mem_rows:
        ent = entitlements.effective(db, org)
        eff = sorted(permissions.resolve_member_permissions(m.role, m.permissions))
        memberships.append(
            {
                "org_id": str(org.id),
                "org_name": org.name,
                "plan_key": ent.plan_key,
                "plan_name": ent.plan_name,
                "suspended": org.suspended_at is not None,
                "role": m.role,
                "role_label": permissions.ROLE_LABELS.get(m.role, m.role),
                "granted_permissions": list(m.permissions or []),
                "effective_permissions": eff,
                "event_assignments_count": assign_counts.get(org.id, 0),
                "joined_at": m.created_at,
            }
        )
    actions = db.scalars(
        select(AuditEvent)
        .where(AuditEvent.object_type == "user", AuditEvent.object_id == str(u.id), AuditEvent.action.like("admin.%"))
        .order_by(AuditEvent.id.desc())
        .limit(30)
    ).all()
    return {
        "id": str(u.id),
        "email": u.email,
        "display_name": u.display_name,
        "account_type": u.account_type,
        "can_create_workspace": permissions.can_create_workspace(u.account_type),
        "is_active": u.is_active,
        "email_verified": u.email_verified_at is not None,
        "email_verified_at": u.email_verified_at,
        "is_platform_admin": u.is_platform_admin,
        "created_at": u.created_at,
        "active_sessions_count": int(active_sessions),
        "memberships": memberships,
        "storage": _user_storage_map(db, only_user_id=u.id).get(
            u.id,
            {
                "files_count": 0, "trashed_files_count": 0,
                "original_bytes": 0, "preview_bytes": 0, "small_bytes": 0,
                "export_bytes": 0, "reserved_bytes": 0, "trashed_bytes": 0,
                "total_bytes": 0, "by_backend": {},
            },
        ),
        "admin_actions": [
            {
                "at": a.created_at,
                "action": a.action,
                "reason": (a.meta or {}).get("reason"),
                "actor": str(a.actor_user_id) if a.actor_user_id else "cli",
            }
            for a in actions
        ],
    }


class UserAccountTypeIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    account_type: Literal["photographer", "studio", "organizer"]
    reason: Reason


@router.post("/users/{user_id}/account-type")
def set_user_account_type(
    user_id: uuid.UUID, body: UserAccountTypeIn, admin: PlatformAdmin, db: DbSession
) -> dict:
    _write(db, admin)
    if body.account_type not in ACCOUNT_TYPES:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Invalid account type")
    u = _user_obj(db, user_id)
    prev = u.account_type
    u.account_type = body.account_type
    audit(
        db, "admin.user_account_type_changed", actor=admin.id, object_type="user", object_id=u.id,
        reason=body.reason, previous=prev, account_type=body.account_type,
    )
    if prev != body.account_type:
        _tell_person(db, u, f"changed your account type to {body.account_type}")
    db.commit()
    return {
        "id": str(u.id),
        "account_type": u.account_type,
        "can_create_workspace": permissions.can_create_workspace(u.account_type),
    }


class UserStatusIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    is_active: bool
    reason: Reason


@router.post("/users/{user_id}/status")
def set_user_status(
    user_id: uuid.UUID, body: UserStatusIn, admin: PlatformAdmin, db: DbSession
) -> dict:
    _write(db, admin)
    u = _user_obj(db, user_id)
    if u.id == admin.id and not body.is_active:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            {"code": "self_deactivate", "message": "You cannot deactivate your own administrator account."},
        )
    if u.deleted_at is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, {"code": "account_deleted", "message": "This account was deleted."})
    changed = u.is_active != body.is_active
    u.is_active = body.is_active
    if not body.is_active:
        account.end_sessions(db, u.id)
    if changed:
        _tell_person(db, u, "switched your account back on" if body.is_active else "switched your account off")
    audit(
        db, "admin.user_reactivated" if body.is_active else "admin.user_deactivated",
        actor=admin.id, object_type="user", object_id=u.id, reason=body.reason,
    )
    db.commit()
    return {"id": str(u.id), "is_active": u.is_active}


# =========================================================================================
# platform health, operations & audit feed
# =========================================================================================
@router.get("/operations")
def operations(admin: PlatformAdmin, db: DbSession) -> dict:
    _read(db, admin)
    now = datetime.now(UTC)
    cutoff = now - timedelta(seconds=60)
    workers = [
        {
            "worker_id": w.worker_id,
            "started_at": w.started_at,
            "seen_at": w.seen_at,
            "online": w.seen_at >= cutoff,
        }
        for w in db.scalars(select(WorkerHeartbeat).order_by(WorkerHeartbeat.seen_at.desc()).limit(50))
    ]
    queue = storageops.queue_stats(db)
    quarantined = db.scalar(
        select(func.count()).where(MediaAsset.status == "quarantined", MediaAsset.deleted_at.is_(None))
    ) or 0
    mail_states = {
        st_: int(n)
        for st_, n in db.execute(select(OutboundMessage.state, func.count()).group_by(OutboundMessage.state)).all()
    }
    mail_failures = {
        code or "unknown": int(n)
        for code, n in db.execute(
            select(OutboundMessage.failure_code, func.count())
            .where(OutboundMessage.state == "failed")
            .group_by(OutboundMessage.failure_code)
        ).all()
    }
    storage_rows = [
        {"backend": backend, "kind": kind, "objects": int(n), "bytes": int(b or 0)}
        for backend, kind, n, b in db.execute(
            select(
                StorageObject.backend,
                StorageObject.kind,
                func.count(),
                func.coalesce(func.sum(StorageObject.byte_size), 0),
            ).group_by(StorageObject.backend, StorageObject.kind)
        ).all()
    ]
    pending_tombstones = db.scalar(select(func.count()).select_from(DeletionTombstone)) or 0
    active_exports = db.scalar(
        select(func.count()).where(ExportJob.expires_at > now, ExportJob.state.in_(("queued", "building", "ready")))
    ) or 0
    dev_active = db.scalar(select(func.count()).where(DesktopDevice.revoked_at.is_(None))) or 0
    dev_revoked = db.scalar(select(func.count()).where(DesktopDevice.revoked_at.is_not(None))) or 0
    return {
        "workers": workers,
        "queue": {**queue, "quarantined_assets": int(quarantined)},
        "mail": {
            "configured": mailer.configured(),
            "problem": mailer.problem(),
            "by_state": mail_states,
            "failures": mail_failures,
        },
        "storage": {
            "by_backend_kind": storage_rows,
            "pending_tombstones": int(pending_tombstones),
            "active_exports": int(active_exports),
        },
        "desktop_devices": {"active": int(dev_active), "revoked": int(dev_revoked)},
    }


@router.get("/audit")
def admin_audit(
    admin: PlatformAdmin,
    db: DbSession,
    q: Annotated[str | None, Query(max_length=100)] = None,
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
) -> dict:
    _read(db, admin)
    query = select(AuditEvent).where(AuditEvent.action.like("admin.%"))
    if q:
        like = f"%{q.strip()}%"
        query = query.where(AuditEvent.action.ilike(like) | AuditEvent.meta["reason"].astext.ilike(like))
    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = db.scalars(query.order_by(AuditEvent.id.desc()).offset(offset).limit(limit)).all()
    org_ids = {r.org_id for r in rows if r.org_id}
    actor_ids = {r.actor_user_id for r in rows if r.actor_user_id}
    org_names = (
        {o.id: o.name for o in db.scalars(select(Organization).where(Organization.id.in_(org_ids)))}
        if org_ids
        else {}
    )
    actor_emails = (
        {u.id: u.email for u in db.scalars(select(User).where(User.id.in_(actor_ids)))}
        if actor_ids
        else {}
    )
    return {
        "total": int(total),
        "items": [
            {
                "id": r.id,
                "at": r.created_at,
                "action": r.action,
                "object_type": r.object_type,
                "object_id": r.object_id,
                "org_id": str(r.org_id) if r.org_id else None,
                "org_name": org_names.get(r.org_id) if r.org_id else None,
                "actor_email": actor_emails.get(r.actor_user_id) if r.actor_user_id else "CLI",
                "reason": (r.meta or {}).get("reason"),
            }
            for r in rows
        ],
    }


# =========================================================================================
# storage analytics, caps & per-user disk usage
# =========================================================================================
_ALLOWED_PROVIDERS = ("local", "local_s3", "b2", "idrive_e2")
_KIND_MAP = {"original": "original_bytes", "preview": "preview_bytes", "thumb": "small_bytes"}


def _empty_user_storage() -> dict:
    return {
        "files_count": 0,
        "trashed_files_count": 0,
        "original_bytes": 0,
        "preview_bytes": 0,
        "small_bytes": 0,
        "export_bytes": 0,
        "reserved_bytes": 0,
        "trashed_bytes": 0,
        "total_bytes": 0,
        "by_backend": {},
    }


def _user_storage_map(db, *, only_user_id: uuid.UUID | None = None) -> dict[uuid.UUID | None, dict]:
    out: dict[uuid.UUID | None, dict] = {}

    def bucket(uid: uuid.UUID | None) -> dict:
        if uid not in out:
            out[uid] = _empty_user_storage()
        return out[uid]

    aq = select(MediaAsset.uploaded_by, MediaAsset.deleted_at.is_not(None), func.count()).group_by(
        MediaAsset.uploaded_by, MediaAsset.deleted_at.is_not(None)
    )
    if only_user_id is not None:
        aq = aq.where(MediaAsset.uploaded_by == only_user_id)
    for uid, trashed, cnt in db.execute(aq):
        b = bucket(uid)
        n = int(cnt or 0)
        b["files_count"] += n
        if trashed:
            b["trashed_files_count"] += n

    sq = (
        select(
            MediaAsset.uploaded_by,
            StorageObject.backend,
            StorageObject.kind,
            MediaAsset.deleted_at.is_not(None),
            func.coalesce(func.sum(StorageObject.byte_size), 0),
        )
        .join(MediaAsset, MediaAsset.id == StorageObject.asset_id)
        .group_by(
            MediaAsset.uploaded_by,
            StorageObject.backend,
            StorageObject.kind,
            MediaAsset.deleted_at.is_not(None),
        )
    )
    if only_user_id is not None:
        sq = sq.where(MediaAsset.uploaded_by == only_user_id)
    for uid, backend, kind, trashed, total in db.execute(sq):
        amt = int(total or 0)
        if amt <= 0:
            continue
        b = bucket(uid)
        field = _KIND_MAP.get(kind)
        if field:
            b[field] += amt
        if trashed:
            b["trashed_bytes"] += amt
        b["total_bytes"] += amt
        b["by_backend"][backend] = b["by_backend"].get(backend, 0) + amt

    eq = select(
        ExportJob.user_id,
        ExportJob.storage_backend,
        func.coalesce(func.sum(ExportJob.byte_size), 0),
    ).where(ExportJob.storage_key.is_not(None))
    if only_user_id is not None:
        eq = eq.where(ExportJob.user_id == only_user_id)
    eq = eq.group_by(ExportJob.user_id, ExportJob.storage_backend)
    for uid, raw_backend, total in db.execute(eq):
        amt = int(total or 0)
        if amt <= 0:
            continue
        backend = raw_backend or "local"
        b = bucket(uid)
        b["export_bytes"] += amt
        b["total_bytes"] += amt
        b["by_backend"][backend] = b["by_backend"].get(backend, 0) + amt

    rq = select(
        UploadSession.created_by,
        UploadSession.provider,
        func.coalesce(func.sum(UploadSession.reserved_bytes), 0),
    ).where(UploadSession.state.in_(UPLOAD_ACTIVE_STATES))
    if only_user_id is not None:
        rq = rq.where(UploadSession.created_by == only_user_id)
    rq = rq.group_by(UploadSession.created_by, UploadSession.provider)
    for uid, backend, total in db.execute(rq):
        amt = int(total or 0)
        if amt <= 0:
            continue
        b = bucket(uid)
        b["reserved_bytes"] += amt
        b["total_bytes"] += amt
        b["by_backend"][backend] = b["by_backend"].get(backend, 0) + amt

    return out


@router.get("/storage")
def storage_overview(admin: PlatformAdmin, db: DbSession) -> dict:
    _read(db, admin)
    settings = get_settings()
    registry = get_storage()
    ps = invoices.platform_settings(db)
    stored_caps: dict[str, int | None] = dict(getattr(ps, "storage_caps", None) or {})
    now = datetime.now(UTC)

    by_backend: dict[str, dict] = {}

    def ensure_p(pid: str) -> dict:
        if pid not in by_backend:
            by_backend[pid] = {
                "original_bytes": 0,
                "preview_bytes": 0,
                "small_bytes": 0,
                "export_bytes": 0,
                "reserved_bytes": 0,
                "trashed_bytes": 0,
                "live_objects": 0,
                "trashed_objects": 0,
                "total_bytes": 0,
            }
        return by_backend[pid]

    for backend, kind, trashed, cnt, total in db.execute(
        select(
            StorageObject.backend,
            StorageObject.kind,
            MediaAsset.deleted_at.is_not(None),
            func.count(),
            func.coalesce(func.sum(StorageObject.byte_size), 0),
        )
        .join(MediaAsset, MediaAsset.id == StorageObject.asset_id)
        .group_by(StorageObject.backend, StorageObject.kind, MediaAsset.deleted_at.is_not(None))
    ):
        p = ensure_p(backend)
        amt = int(total or 0)
        n = int(cnt or 0)
        field = _KIND_MAP.get(kind)
        if field:
            p[field] += amt
        if trashed:
            p["trashed_bytes"] += amt
            p["trashed_objects"] += n
        else:
            p["live_objects"] += n
        p["total_bytes"] += amt

    for raw_backend, cnt, total in db.execute(
        select(
            ExportJob.storage_backend,
            func.count(),
            func.coalesce(func.sum(ExportJob.byte_size), 0),
        )
        .where(ExportJob.storage_key.is_not(None))
        .group_by(ExportJob.storage_backend)
    ):
        p = ensure_p(raw_backend or "local")
        amt = int(total or 0)
        p["export_bytes"] += amt
        p["live_objects"] += int(cnt or 0)
        p["total_bytes"] += amt

    for backend, total in db.execute(
        select(UploadSession.provider, func.coalesce(func.sum(UploadSession.reserved_bytes), 0))
        .where(UploadSession.state.in_(UPLOAD_ACTIVE_STATES))
        .group_by(UploadSession.provider)
    ):
        p = ensure_p(backend)
        amt = int(total or 0)
        p["reserved_bytes"] += amt
        p["total_bytes"] += amt

    local_disk = storage_capacity.disk_usage()

    disabled_set = {p.strip() for p in settings.storage_disabled_providers.split(",") if p.strip()}
    provider_ids = list(
        dict.fromkeys(
            [settings.storage_default_provider, *registry.providers, *by_backend.keys(), "local"]
        )
    )
    providers = []
    for pid in provider_ids:
        metrics = ensure_p(pid)
        configured = pid in registry.providers
        disabled = pid in disabled_set
        if not configured and metrics["total_bytes"] == 0 and pid != "local":
            continue
        adapter = registry.for_backend(pid) if configured else None
        cfg = getattr(adapter, "cfg", None)
        cap_bytes = storage_capacity.cap_for(pid, stored_caps)
        disk_info = local_disk if pid == "local" else None
        state = storage_capacity.capacity(metrics["total_bytes"], cap_bytes, disk_info)

        providers.append(
            {
                "id": pid,
                "label": "Local disk" if pid == "local" else (PROFILES[pid].label if pid in PROFILES else pid),
                "is_default": pid == settings.storage_default_provider,
                "configured": configured,
                "disabled": disabled,
                "bucket": getattr(cfg, "bucket", None),
                "region": getattr(cfg, "region", None),
                "cap_bytes": cap_bytes,
                "cap_is_default": pid not in stored_caps and pid in storage_capacity.DEFAULT_CAPS,
                **state,
                "disk": disk_info,
                **metrics,
            }
        )

    # 30-day & 12-month growth series from StorageObject.created_at
    today = now.date()
    start_30 = datetime.combine(today - timedelta(days=29), datetime.min.time(), tzinfo=UTC)
    day_buckets: dict[str, dict[str, int]] = {
        (today - timedelta(days=i)).isoformat(): {"bytes_added": 0, "files_added": 0}
        for i in range(29, -1, -1)
    }
    day_col = func.date_trunc("day", StorageObject.created_at)
    for dt, b, c in db.execute(
        select(
            day_col,
            func.coalesce(func.sum(StorageObject.byte_size), 0),
            func.count(),
        )
        .where(StorageObject.created_at >= start_30)
        .group_by(day_col)
    ):
        key = dt.date().isoformat()
        if key in day_buckets:
            day_buckets[key]["bytes_added"] = int(b or 0)
            day_buckets[key]["files_added"] = int(c or 0)

    # 12 calendar months including current
    m_keys: list[str] = []
    yr, mo = today.year, today.month
    for _ in range(12):
        m_keys.append(f"{yr:04d}-{mo:02d}")
        mo -= 1
        if mo == 0:
            mo, yr = 12, yr - 1
    m_keys.reverse()
    y0, m0 = map(int, m_keys[0].split("-"))
    start_12m = datetime(y0, m0, 1, tzinfo=UTC)
    month_buckets: dict[str, dict[str, int]] = {k: {"bytes_added": 0, "files_added": 0} for k in m_keys}
    month_col = func.date_trunc("month", StorageObject.created_at)
    for dt, b, c in db.execute(
        select(
            month_col,
            func.coalesce(func.sum(StorageObject.byte_size), 0),
            func.count(),
        )
        .where(StorageObject.created_at >= start_12m)
        .group_by(month_col)
    ):
        key = f"{dt.year:04d}-{dt.month:02d}"
        if key in month_buckets:
            month_buckets[key]["bytes_added"] = int(b or 0)
            month_buckets[key]["files_added"] = int(c or 0)

    downloads_30d = int(
        db.scalar(
            select(func.count()).where(
                AuditEvent.action.in_(("guest.download", "guest.export.download")),
                AuditEvent.created_at >= start_30,
            )
        )
        or 0
    )
    exports_30d_bytes = int(
        db.scalar(
            select(func.coalesce(func.sum(ExportJob.byte_size), 0)).where(
                ExportJob.created_at >= now - timedelta(days=30), ExportJob.byte_size.is_not(None)
            )
        )
        or 0
    )

    return {
        "summary": {
            "total_used_bytes": sum(p["total_bytes"] for p in providers),
            "total_original_bytes": sum(p["original_bytes"] for p in providers),
            "total_derivative_bytes": sum(p["preview_bytes"] + p["small_bytes"] for p in providers),
            "total_export_bytes": sum(p["export_bytes"] for p in providers),
            "total_reserved_bytes": sum(p["reserved_bytes"] for p in providers),
            "total_trashed_bytes": sum(p["trashed_bytes"] for p in providers),
            "total_objects": sum(p["live_objects"] + p["trashed_objects"] for p in providers),
            "host_disk_free_bytes": local_disk["free_bytes"] if local_disk else None,
            "downloads_30d": downloads_30d,
            "exports_30d_bytes": exports_30d_bytes,
            "default_provider": settings.storage_default_provider,
        },
        "providers": providers,
        "series": {
            "daily_30d": [{"period": k, **v} for k, v in day_buckets.items()],
            "monthly_12m": [{"period": k, **v} for k, v in month_buckets.items()],
        },
    }


class StorageCapsIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    caps: dict[str, int | None]
    reason: Reason

    @field_validator("caps")
    @classmethod
    def _validate_caps(cls, v: dict[str, int | None]) -> dict[str, int | None]:
        for k, val in v.items():
            if k not in _ALLOWED_PROVIDERS:
                raise ValueError(f"Unknown storage provider '{k}'")
            if val is not None and (val < 0 or val > 1000 * 1024**4):
                raise ValueError("Storage cap must be between 0 and 1000 TiB")
        return v


@router.put("/storage/caps")
def save_storage_caps(body: StorageCapsIn, admin: PlatformAdmin, db: DbSession) -> dict:
    _write(db, admin)
    ps = invoices.platform_settings(db)
    caps = dict(getattr(ps, "storage_caps", None) or {})
    for k, val in body.caps.items():
        caps[k] = val
    ps.storage_caps = caps
    ps.updated_at = datetime.now(UTC)
    ps.updated_by = admin.id
    audit(
        db,
        "admin.storage_caps_saved",
        actor=admin.id,
        object_type="platform_setting",
        object_id="1",
        reason=body.reason,
        caps=body.caps,
    )
    db.commit()
    return {"storage_caps": ps.storage_caps}


@router.get("/storage/users")
def storage_by_user(
    admin: PlatformAdmin,
    db: DbSession,
    q: Annotated[str | None, Query(max_length=100)] = None,
    sort: Literal["total_desc", "originals_desc", "files_desc", "trashed_desc"] = "total_desc",
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
) -> dict:
    _read(db, admin)
    usage_map = _user_storage_map(db)
    platform_total = sum(v["total_bytes"] for v in usage_map.values())
    needle = (q or "").strip().lower()
    matches = []
    if needle:
        matches.append(
            func.lower(User.email).contains(needle, autoescape=True)
            | func.lower(User.display_name).contains(needle, autoescape=True)
        )
    key_fn = {
        "total_desc": lambda s: (s["total_bytes"], s["files_count"]),
        "originals_desc": lambda s: (s["original_bytes"], s["total_bytes"]),
        "files_desc": lambda s: (s["files_count"], s["total_bytes"]),
        "trashed_desc": lambda s: (s["trashed_bytes"], s["total_bytes"]),
    }[sort]

    # Accounts that hold something come first, ordered by how much; everyone else follows, newest
    # first, and is only read for the page that shows them.
    holders = [uid for uid in usage_map if uid is not None]
    ranked: list[tuple[tuple, float, uuid.UUID | None]] = [
        (key_fn(usage_map[uid]), created.timestamp(), uid)
        for uid, created in db.execute(
            select(User.id, User.created_at).where(User.id.in_(holders), *matches)
        )
    ]
    if None in usage_map and usage_map[None]["total_bytes"] > 0 and (
        not needle or needle in "unattributed system"
    ):
        ranked.append((key_fn(usage_map[None]), 0.0, None))
    ranked.sort(key=lambda r: (r[0], r[1]), reverse=True)

    rest = select(User.id).where(User.id.not_in(holders), *matches)
    total = len(ranked) + (db.scalar(select(func.count()).select_from(rest.subquery())) or 0)
    page_ids: list[uuid.UUID | None] = [uid for _, _, uid in ranked[offset : offset + limit]]
    if len(page_ids) < limit:
        page_ids += db.scalars(
            rest.order_by(User.created_at.desc(), User.id)
            .offset(max(0, offset - len(ranked)))
            .limit(limit - len(page_ids))
        ).all()

    users_by_id = {u.id: u for u in db.scalars(select(User).where(User.id.in_([i for i in page_ids if i])))}
    items: list[dict] = []
    for uid in page_ids:
        st = usage_map.get(uid, _empty_user_storage())
        u = users_by_id.get(uid) if uid else None
        items.append(
            {
                "user_id": str(u.id) if u else None,
                "display_name": u.display_name if u else "Unattributed / System",
                "email": u.email if u else "Guest exports or deleted uploaders",
                "account_type": u.account_type if u else None,
                "is_platform_admin": bool(u and u.is_platform_admin),
                "is_active": u.is_active if u else True,
                "share_pct": round((st["total_bytes"] / platform_total) * 100, 1) if platform_total > 0 else 0.0,
                **st,
            }
        )
    return {"total": int(total), "platform_total_bytes": platform_total, "items": items}


@router.get("/darkroom")
def darkroom_requests(admin: PlatformAdmin, db: DbSession) -> list[dict]:
    """22.5: studios asking about the custom plan."""
    _read(db, admin)
    rows = db.execute(
        select(DarkroomRequest, Organization.name).join(Organization, Organization.id == DarkroomRequest.org_id)
        .order_by(DarkroomRequest.handled_at.is_not(None), DarkroomRequest.created_at.desc()).limit(200)
    ).all()
    return [
        {"id": str(r.id), "org_id": str(r.org_id), "org_name": name, "contact_name": r.contact_name,
         "email": r.email, "phone": r.phone, "message": r.message, "created_at": r.created_at,
         "handled_at": r.handled_at}
        for r, name in rows
    ]


@router.post("/darkroom/{request_id}/handled")
def darkroom_handled(request_id: uuid.UUID, admin: PlatformAdmin, db: DbSession) -> dict:
    _write(db, admin)
    row = db.get(DarkroomRequest, request_id)
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Request not found")
    row.handled_at = datetime.now(UTC)
    audit(db, "admin.darkroom_handled", actor=admin.id, object_type="darkroom_request", object_id=row.id)
    db.commit()
    return {"status": "handled"}
