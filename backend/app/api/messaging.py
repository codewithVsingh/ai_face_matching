"""SMS, WhatsApp and push (22.3): a person's own number and browsers, what a workspace sent, the
"stop" link in client messages, and Brevo's delivery reports."""

from __future__ import annotations

import hmac
import uuid
from datetime import UTC, datetime
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Body, HTTPException, Query, Request, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import delete, func, select

from app import guest_otp, mailer, mailtokens, outbox
from app.audit import audit
from app.billing import entitlements
from app.config import get_settings
from app.deps import CurrentUser, DbSession, load_membership
from app.messaging import addresses, providers, push, suppression
from app.models import InvitationGuest, Organization, OutboundMessage, ProofClient, PushSubscription
from app.ratelimit import client_ip, enforce

account_router = APIRouter(prefix="/api/account", tags=["account-settings"])
public_router = APIRouter(prefix="/api/messaging", tags=["messaging"])
router = APIRouter(prefix="/api/workspaces/{org_id}", tags=["messaging"])

MAX_BROWSERS = 10


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ChannelState(BaseModel):
    available: bool
    problem: str | None


class MessagingOut(BaseModel):
    sms: ChannelState
    whatsapp: ChannelState
    push_key: str | None
    browsers: int
    phone: str | None
    phone_verified: bool
    channels: dict[str, bool]  # plan and payment notices: sms / whatsapp


def _state(channel: str, purpose: str | None = None) -> ChannelState:
    why = providers.problem(channel, purpose)
    return ChannelState(available=why is None, problem=why)


def _mine(db, user) -> MessagingOut:
    chosen = (user.preferences or {}).get("channels", {})
    return MessagingOut(
        sms=_state("sms"),
        whatsapp=_state("whatsapp", "billing"),
        push_key=push.public_key(),
        browsers=db.scalar(
            select(func.count()).select_from(PushSubscription).where(PushSubscription.user_id == user.id)
        ),
        phone=user.phone,
        phone_verified=user.phone_verified_at is not None,
        channels={c: bool(chosen.get(c)) for c in ("sms", "whatsapp")},
    )


@account_router.get("/messaging", response_model=MessagingOut)
def messaging_settings(user: CurrentUser, db: DbSession) -> MessagingOut:
    return _mine(db, user)


class PhoneIn(Strict):
    phone: str = Field(min_length=6, max_length=24)


class PhoneCodeOut(BaseModel):
    phone: str
    challenge_token: str
    channel: Literal["sms", "whatsapp", "screen"]
    test_code: str | None = None


@account_router.post("/phone", response_model=PhoneCodeOut)
def send_phone_code(body: PhoneIn, request: Request, user: CurrentUser, db: DbSession) -> PhoneCodeOut:
    """Prove a number before anything is ever sent to it."""
    phone = addresses.normalize_phone(body.phone)
    if phone is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "That mobile number is not valid.")
    enforce(db, "message.code", f"addr:{phone}")
    enforce(db, "message.code", f"user:{user.id}")
    enforce(db, "message.code_ip", f"ip:{client_ip(request)}")
    code, challenge = guest_otp.issue_phone_challenge(user.id, phone)
    try:
        channel = guest_otp.deliver(db, phone, code, who="EventLens")
    except ValueError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from None
    db.commit()
    return PhoneCodeOut(
        phone=phone, challenge_token=challenge, channel=channel or "screen",
        test_code=code if channel is None else None,
    )


class PhoneConfirmIn(PhoneIn):
    code: str = Field(min_length=4, max_length=12)
    challenge_token: str = Field(min_length=10, max_length=1024)


@account_router.post("/phone/confirm", response_model=MessagingOut)
def confirm_phone(body: PhoneConfirmIn, user: CurrentUser, db: DbSession) -> MessagingOut:
    phone = addresses.normalize_phone(body.phone)
    if phone is None or not guest_otp.use(
        db, body.challenge_token,
        lambda: guest_otp.verify_phone_challenge(user.id, phone, body.code, body.challenge_token),
    ):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "That code is wrong or has expired.")
    user.phone, user.phone_verified_at = phone, datetime.now(UTC)
    audit(db, "user.phone_confirmed", actor=user.id, object_type="user", object_id=user.id)
    db.commit()
    return _mine(db, user)


@account_router.delete("/phone", response_model=MessagingOut)
def remove_phone(user: CurrentUser, db: DbSession) -> MessagingOut:
    if user.phone:
        db.execute(
            delete(OutboundMessage).where(
                OutboundMessage.to_phone == user.phone, OutboundMessage.state == "queued"
            )
        )
    user.phone = user.phone_verified_at = None
    user.preferences = {k: v for k, v in (user.preferences or {}).items() if k != "channels"}
    db.commit()
    return _mine(db, user)


class ChannelsIn(Strict):
    sms: bool | None = None
    whatsapp: bool | None = None


@account_router.patch("/channels", response_model=MessagingOut)
def set_channels(body: ChannelsIn, user: CurrentUser, db: DbSession) -> MessagingOut:
    changes = body.model_dump(exclude_none=True)
    if any(changes.values()) and user.phone_verified_at is None:
        raise HTTPException(status.HTTP_409_CONFLICT, "Confirm your mobile number first.")
    prefs = dict(user.preferences or {})
    prefs["channels"] = {**prefs.get("channels", {}), **changes}
    user.preferences = prefs
    db.commit()
    return _mine(db, user)


class BrowserIn(Strict):
    endpoint: str = Field(min_length=20, max_length=1000)
    p256dh: str = Field(min_length=20, max_length=200)
    auth: str = Field(min_length=10, max_length=100)


class EndpointIn(Strict):
    endpoint: str = Field(min_length=20, max_length=1000)


@account_router.post("/push", response_model=MessagingOut)
def add_browser(body: BrowserIn, request: Request, user: CurrentUser, db: DbSession) -> MessagingOut:
    if push.private_key() is None:
        raise HTTPException(status.HTTP_409_CONFLICT, "Browser notifications are not set up on this server.")
    if not push.allowed_endpoint(body.endpoint) or not push.valid_keys(body.p256dh, body.auth):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "This browser's alert service is not supported.")
    row = db.scalar(select(PushSubscription).where(PushSubscription.endpoint == body.endpoint))
    if row is None:
        mine = db.scalars(
            select(PushSubscription).where(PushSubscription.user_id == user.id)
            .order_by(PushSubscription.created_at)
        ).all()
        for old in mine[: max(0, len(mine) - MAX_BROWSERS + 1)]:
            db.delete(old)
        row = PushSubscription(endpoint=body.endpoint)
        db.add(row)
    # one browser belongs to whoever is signed in on it now
    row.user_id, row.p256dh, row.auth = user.id, body.p256dh, body.auth
    row.label = (request.headers.get("user-agent") or "")[:100] or None
    db.commit()
    return _mine(db, user)


class BrowserOut(BaseModel):
    id: uuid.UUID
    label: str | None
    added: datetime


@account_router.get("/push/browsers", response_model=list[BrowserOut])
def list_browsers(user: CurrentUser, db: DbSession) -> list[BrowserOut]:
    """The browsers that receive this person's notifications, so one can be removed from anywhere (22.7)."""
    rows = db.scalars(
        select(PushSubscription).where(PushSubscription.user_id == user.id).order_by(PushSubscription.created_at.desc())
    ).all()
    return [BrowserOut(id=r.id, label=r.label, added=r.created_at) for r in rows]


@account_router.delete("/push/browsers/{browser_id}", status_code=status.HTTP_204_NO_CONTENT)
def forget_browser(browser_id: uuid.UUID, user: CurrentUser, db: DbSession) -> None:
    result = db.execute(delete(PushSubscription).where(PushSubscription.id == browser_id, PushSubscription.user_id == user.id))
    if not result.rowcount:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "That browser is not on your list.")
    db.commit()


@account_router.post("/push/stop", response_model=MessagingOut)
def remove_browser(body: EndpointIn, user: CurrentUser, db: DbSession) -> MessagingOut:
    db.execute(
        delete(PushSubscription).where(
            PushSubscription.user_id == user.id, PushSubscription.endpoint == body.endpoint
        )
    )
    db.commit()
    return _mine(db, user)


# ---- what a workspace sent ------------------------------------------------------------------------
class MessageOut(BaseModel):
    id: uuid.UUID
    channel: str
    kind: str
    to: str
    state: str
    delivery: str | None
    failure_code: str | None
    created_at: datetime


class MessagesOut(BaseModel):
    total: int
    items: list[MessageOut]
    used: dict[str, int]  # charged messages this calendar month
    allowance: int | None  # None = no limit
    channels: dict[str, ChannelState]


@router.get("/messages", response_model=MessagesOut)
def messages(
    org_id: uuid.UUID,
    user: CurrentUser,
    db: DbSession,
    problems: bool = Query(default=True),
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=20, ge=1, le=100),
) -> MessagesOut:
    """The workspace's own queued and sent messages of the last two weeks (P14-11): by default only
    the ones that did not arrive. Addresses are masked and bodies are never shown."""
    load_membership(db, user, org_id, perm="workspace.manage")
    q = select(OutboundMessage).where(OutboundMessage.org_id == org_id, OutboundMessage.channel != "push")
    if problems:
        q = q.where(
            (OutboundMessage.state == "failed") | OutboundMessage.delivery.in_(("bounced", "failed"))
        )
    total = db.scalar(select(func.count()).select_from(q.subquery()))
    rows = db.scalars(q.order_by(OutboundMessage.created_at.desc()).offset(offset).limit(limit)).all()
    org = db.get(Organization, org_id)
    email_problem = mailer.problem()
    return MessagesOut(
        total=total,
        items=[
            MessageOut(
                id=m.id, channel=m.channel, kind=m.kind,
                to=addresses.mask(m.channel, m.to_email or m.to_phone or ""),
                state=m.state, delivery=m.delivery, failure_code=m.failure_code, created_at=m.created_at,
            )
            for m in rows
        ],
        used=outbox.used_this_month(db, org_id),
        allowance=entitlements.effective(db, org).message_allowance,
        channels={
            "email": ChannelState(
                available=email_problem is None,
                problem=None if email_problem is None else "E-mail is not set up on this server.",
            ),
            "sms": _state("sms"),
            "whatsapp": _state("whatsapp"),
        },
    )


# ---- "stop sending me these" ----------------------------------------------------------------------
class StopIn(Strict):
    token: str = Field(min_length=10, max_length=200)


@public_router.post("/stop", status_code=status.HTTP_204_NO_CONTENT)
def stop(body: StopIn, request: Request, db: DbSession) -> None:
    """The link in a message a studio sent to its client. A button, never automatic."""
    enforce(db, "guest.mail_link", f"ip:{client_ip(request)}")
    client_id = mailtokens.verify("stop", body.token)
    client = db.get(ProofClient, client_id) if client_id else None
    if client is None and client_id:
        client = db.get(InvitationGuest, client_id)  # 22.7: a guest-list entry says stop too
    if client is not None:
        if client.email:
            suppression.add(db, "email", client.email, "stopped")
        if client.phone:
            suppression.add(db, "sms", client.phone, "stopped")
            suppression.add(db, "whatsapp", client.phone, "stopped")
        db.commit()


# ---- Brevo's reports ------------------------------------------------------------------------------
SUPPRESS = {
    "hard_bounce": "bounced", "invalid_email": "invalid", "invalid": "invalid", "blocked": "blocked",
    "spam": "complained", "unsubscribed": "stopped", "unsubscribe": "stopped", "blacklisted": "stopped",
    "bl": "stopped",
}
DELIVERY = {
    "delivered": "delivered", "read": "read", "opened": "read",
    "hard_bounce": "bounced", "invalid_email": "bounced", "invalid": "bounced", "blocked": "bounced",
    "soft_bounce": "deferred", "deferred": "deferred", "rejected": "failed", "error": "failed",
}


def _apply(db, report: dict) -> None:
    event = str(report.get("msg_status") or report.get("event") or "").strip().lower().replace(" ", "_")
    message_id = str(report.get("message-id") or report.get("messageId") or "")[:200]
    row = None
    if message_id:
        row = db.scalar(select(OutboundMessage).where(OutboundMessage.provider_message_id == message_id).limit(1))
    if row is not None and event in DELIVERY and row.delivery not in ("bounced", "read"):
        row.delivery, row.delivery_at = DELIVERY[event], datetime.now(UTC)
    if event not in SUPPRESS:
        return
    if report.get("email"):
        address = mailer.valid_address(str(report["email"]))
        if address:
            suppression.add(db, "email", address, SUPPRESS[event])
        return
    phone = addresses.normalize_phone(str(report.get("to") or report.get("contactNumber") or ""))
    channel = row.channel if row is not None and row.channel in addresses.PHONE_CHANNELS else "sms"
    if phone is None and row is not None:
        phone = row.to_phone
    if phone:
        suppression.add(db, channel, phone, SUPPRESS[event])


@public_router.post("/webhook/brevo", status_code=status.HTTP_204_NO_CONTENT)
def brevo_webhook(request: Request, db: DbSession, payload: Annotated[Any, Body()]) -> None:
    """Delivery, bounce and unsubscribe reports. Brevo sends the token we gave it as a bearer header;
    without a configured token the address does not exist."""
    token = get_settings().brevo_webhook_token
    if not token:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not found")
    given = request.headers.get("authorization", "")
    if not hmac.compare_digest(given.encode(), f"Bearer {token}".encode()):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Not allowed")
    enforce(db, "messaging.webhook", client_ip(request))
    reports = payload if isinstance(payload, list) else [payload]
    for report in reports[:500]:
        if isinstance(report, dict):
            _apply(db, report)
    db.commit()
