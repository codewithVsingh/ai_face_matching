"""22.4: a studio's own payment account (keys kept encrypted), refunds of what its clients paid
online, the "Pay now" of a client's invoice page, and the studio gateway's webhook."""

from __future__ import annotations

import uuid
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Header, HTTPException, Request, Response, status
from pydantic import BaseModel, ConfigDict, Field, StringConstraints
from sqlalchemy import select

from app import secretbox
from app.audit import audit
from app.billing import gateway, refunds, studio
from app.closed import workspace_closed
from app.config import get_settings
from app.crm import docs as crmdocs
from app.crm.common import gate, plan_writes
from app.deps import CurrentUser, DbSession
from app.models import CrmDoc, Payment, StudioGateway
from app.ratelimit import client_ip, enforce
from app.security import verify_password

router = APIRouter(prefix="/api/workspaces/{org_id}/crm", tags=["crm-payments"], dependencies=[Depends(plan_writes)])
public_router = APIRouter(prefix="/api", tags=["crm-public"])

NO_STORE = {"Cache-Control": "no-store", "X-Robots-Tag": "noindex, nofollow"}
Secret = Annotated[str, StringConstraints(strip_whitespace=True, min_length=8, max_length=200)]
Ref = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9_]{4,64}$")]


def _refuse(code: str, message: str, status_code: int = status.HTTP_409_CONFLICT) -> HTTPException:
    return HTTPException(status_code, {"code": code, "message": message})


# ---- the studio's account -------------------------------------------------------------------------
def _simulation_allowed() -> bool:
    return get_settings().env in gateway.SIMULATED_ENVS


def _settings_out(row: StudioGateway | None, *, can_edit: bool) -> dict:
    return {
        "configured": row is not None,
        "provider": row.provider if row else None,
        "key_id": row.key_id if row else None,
        "enabled": bool(row and row.enabled),
        "usable": studio.build(row) is not None,
        "webhook_url": studio.hook_url(row) if row else None,
        "events": ["payment.captured", "payment.failed", "refund.processed", "refund.failed"],
        "can_edit": can_edit,
        "simulation_allowed": _simulation_allowed(),
    }


@router.get("/gateway")
def get_gateway(org_id: uuid.UUID, user: CurrentUser, db: DbSession) -> dict:
    m = gate(db, user, org_id, "finance.view")
    return _settings_out(db.get(StudioGateway, org_id), can_edit=m.role == "owner")


def _owner(db, user, org_id: uuid.UUID, password: str) -> None:
    """Payment keys decide where clients' money goes: owners only, with the password typed again."""
    if gate(db, user, org_id, "finance.manage").role != "owner":
        raise _refuse("owner_only", "Only an owner of the workspace can change the payment account.",
                      status.HTTP_403_FORBIDDEN)
    enforce(db, "billing.keys", f"user:{user.id}")
    if not verify_password(password, user.password_hash):
        raise _refuse("wrong_password", "That password is not right.", status.HTTP_403_FORBIDDEN)


class GatewayIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    provider: Literal["razorpay", "fake"] = "razorpay"
    key_id: Annotated[str, StringConstraints(strip_whitespace=True, pattern=r"^[A-Za-z0-9_]{4,80}$")]
    key_secret: Secret | None = None  # absent = keep the stored one
    webhook_secret: Secret | None = None
    enabled: bool = True
    current_password: str = Field(min_length=1, max_length=128)


@router.put("/gateway")
def put_gateway(org_id: uuid.UUID, body: GatewayIn, user: CurrentUser, db: DbSession) -> dict:
    _owner(db, user, org_id, body.current_password)
    if body.provider == "fake" and not _simulation_allowed():
        raise _refuse("not_available", "Simulated payments are for development only.", 422)
    row = db.get(StudioGateway, org_id)
    if (row is None or row.provider != body.provider) and not (body.key_secret and body.webhook_secret):
        raise _refuse("secrets_needed", "Enter both the key secret and the webhook secret.", 422)
    if row is None:
        row = StudioGateway(org_id=org_id, hook_id=studio.new_hook_id())
        db.add(row)
    row.provider, row.key_id, row.enabled, row.updated_by = body.provider, body.key_id, body.enabled, user.id
    if body.key_secret:
        row.key_secret_enc = secretbox.encrypt(body.key_secret)
    if body.webhook_secret:
        row.webhook_secret_enc = secretbox.encrypt(body.webhook_secret)
    audit(db, "crm.gateway_saved", org_id=org_id, actor=user.id, object_type="studio_gateway",
          object_id=org_id, provider=body.provider, enabled=body.enabled)
    db.commit()
    return _settings_out(row, can_edit=True)


class PasswordIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    current_password: str = Field(min_length=1, max_length=128)


@router.post("/gateway/remove")
def remove_gateway(org_id: uuid.UUID, body: PasswordIn, user: CurrentUser, db: DbSession) -> dict:
    _owner(db, user, org_id, body.current_password)
    row = db.get(StudioGateway, org_id)
    if row is not None:
        db.delete(row)
        audit(db, "crm.gateway_removed", org_id=org_id, actor=user.id, object_type="studio_gateway",
              object_id=org_id)
        db.commit()
    return _settings_out(None, can_edit=True)


class RefundIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    amount_minor: int | None = Field(default=None, ge=1, le=10**12)  # absent = all that is left
    reason: Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=200)]


@router.post("/payments/{payment_id}/refund")
def refund_payment(
    org_id: uuid.UUID, payment_id: uuid.UUID, body: RefundIn, user: CurrentUser, db: DbSession
) -> dict:
    """Return a client's online payment through the studio's own gateway."""
    gate(db, user, org_id, "finance.manage")
    enforce(db, "billing.edit", f"user:{user.id}")
    payment = db.scalar(select(Payment).where(Payment.id == payment_id, Payment.org_id == org_id).with_for_update())
    if payment is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Payment not found")
    gw = studio.build(db.get(StudioGateway, org_id))
    available = refunds.refundable_payment(db, payment)
    if gw is None:
        raise _refuse("gateway_off", "Switch your payment account on to refund through it.")
    lost = refunds.unanswered(db, org_id, payment.gateway_ref)
    if available <= 0 and lost is None:
        raise _refuse("not_refundable", "Nothing of this payment can be returned online.")
    try:
        row = refunds.request(
            db, gw, org_id=org_id, scope="studio", payment_ref=payment.gateway_ref,
            amount=body.amount_minor or (lost.amount_paise if lost else available), invoice_id=payment.invoice_id, reason=body.reason,
            user_id=user.id, available=available,
        )
    except refunds.RefundRefused as exc:
        raise HTTPException(exc.status, {"code": exc.code, "message": exc.message}) from None
    return {"state": row.state, "amount_minor": row.amount_paise}


# ---- the client's side ----------------------------------------------------------------------------
PassHeader = Annotated[str | None, Header(alias="X-Doc-Pass")]


def _payable(db, token: str, pass_value: str | None = None) -> tuple[CrmDoc, gateway.Gateway]:
    doc = crmdocs.doc_for_token(db, token, pass_value)
    if doc is None or workspace_closed(db, doc.org_id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "This page is not available")
    found = studio.can_pay(db, doc)
    if found is None:
        raise _refuse("not_payable", "This cannot be paid online. See how to pay on the invoice.")
    return doc, found[1]


@public_router.post("/doc/{token}/pay")
def pay(token: str, request: Request, response: Response, db: DbSession, x_doc_pass: PassHeader = None) -> dict:
    enforce(db, "doc.pay", client_ip(request))
    doc, gw = _payable(db, token, x_doc_pass)
    try:
        info = studio.create_order(db, gw, doc)
    except gateway.GatewayError as exc:
        db.rollback()
        raise HTTPException(exc.status, {"code": exc.code, "message": exc.message}) from None
    db.commit()
    response.headers.update(NO_STORE)
    return info


class ConfirmIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    order_ref: Ref
    payment_ref: Ref
    signature: str = Field(min_length=16, max_length=200)


@public_router.post("/doc/{token}/pay/confirm")
def pay_confirm(token: str, body: ConfirmIn, request: Request, response: Response, db: DbSession, x_doc_pass: PassHeader = None) -> dict:
    enforce(db, "doc.pay", client_ip(request))
    doc = crmdocs.doc_for_token(db, token, x_doc_pass)
    gw = studio.build(db.get(StudioGateway, doc.org_id)) if doc else None
    if doc is None or gw is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "This page is not available")
    result = studio.confirm(
        db, gw, doc.org_id, doc.id, order_ref=body.order_ref, payment_ref=body.payment_ref,
        signature=body.signature,
    )
    if result == "bad_signature":
        raise _refuse("bad_signature", "That payment could not be checked.", 400)
    response.headers.update(NO_STORE)
    return {"state": result}


class SimulateIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    order_ref: Ref
    outcome: Literal["paid", "failed"] = "paid"


@public_router.post("/doc/{token}/pay/simulate")
def pay_simulate(token: str, body: SimulateIn, request: Request, db: DbSession, x_doc_pass: PassHeader = None) -> dict:
    """The simulated payment window's button (development only): a signed report down the real path."""
    enforce(db, "doc.pay", client_ip(request))
    doc = crmdocs.doc_for_token(db, token, x_doc_pass)
    row = db.get(StudioGateway, doc.org_id) if doc else None
    gw = studio.build(row)
    if doc is None or gw is None or gw.name != "fake":
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not found")
    amount = studio.balance(db, doc)
    kind = "payment.failed" if body.outcome == "failed" else "payment.captured"
    raw, sig = gw.simulate_body(kind, body.order_ref, amount)  # type: ignore[attr-defined]
    return {"result": studio.process_webhook(db, row, gw, raw, {}, sig)}


@public_router.post("/billing/studio/{hook_id}")
async def studio_webhook(hook_id: str, request: Request, db: DbSession) -> dict:
    enforce(db, "billing.webhook", client_ip(request))
    row = db.scalar(select(StudioGateway).where(StudioGateway.hook_id == hook_id))
    gw = studio.build(row)
    if gw is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not found")
    raw = await request.body()
    if len(raw) > 64 * 1024:
        raise HTTPException(status.HTTP_413_CONTENT_TOO_LARGE, "Too large")
    headers = {k.lower(): v for k, v in request.headers.items()}
    sig = headers.get("x-razorpay-signature") or headers.get("x-signature")
    result = studio.process_webhook(db, row, gw, raw, headers, sig)
    if result == "bad_signature":
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Bad signature")
    return {"status": result}
