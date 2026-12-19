"""Guest-facing additions of Phase 14: ask for a photo to be removed, optional e-mail alerts for ONE
event, the return link in those alerts, and a cheap "anything new?" poll.

Same rules as the rest of the guest API: nothing here reveals more than the guest could already see;
unknown / expired / forged links all answer alike; no guest data is kept beyond what each feature
needs (a removal request keeps an anonymous session id, an alert sign-up keeps one e-mail address
for this event only)."""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, Request, Response, status
from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from app import alerts, mailer, mailtokens, removals
from app import register as deletion_register
from app.api.guest import GuestSessionOut, Storage, _photos_pending, admit
from app.audit import audit
from app.deps import DbSession
from app.guest_deps import Guest, ensure_gate_open, load_visible_asset
from app.messaging import push
from app.models import (
    MAX_REMOVAL_REASON_CHARS,
    AccessGrant,
    Event,
    GuestSubscription,
    PhotoRemovalRequest,
)
from app.ratelimit import RateLimited, client_ip, enforce, guest_entry_limiter

router = APIRouter(prefix="/api/guest", tags=["guest"])


def _no_preview(ctx) -> None:
    if ctx.grant.preview:
        raise HTTPException(
            status.HTTP_403_FORBIDDEN, "This is a preview: it cannot send requests or sign up."
        )


# ---- ask the photographer to remove a photo --------------------------------------------------
class RemovalIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    reason: str | None = Field(default=None, max_length=MAX_REMOVAL_REASON_CHARS)

    @field_validator("reason")
    @classmethod
    def _tidy(cls, v: str | None) -> str | None:
        v = mailer.clean_header(v or "", MAX_REMOVAL_REASON_CHARS)  # one line, no control chars
        return v or None


class RemovalOut(BaseModel):
    received: bool = True
    already: bool = False  # this guest had already asked for this photo


@router.post("/assets/{asset_id}/removal-request", response_model=RemovalOut, status_code=201)
def ask_removal(
    asset_id: uuid.UUID,
    body: RemovalIn,
    ctx: Guest,
    request: Request,
    response: Response,
    db: DbSession,
) -> RemovalOut:
    _no_preview(ctx)
    enforce(db, "guest.removal", f"session:{ctx.session.id}")
    enforce(db, "guest.removal_ip", f"ip:{client_ip(request)}")
    asset = load_visible_asset(db, ctx, asset_id)  # a photo this guest cannot see: 404
    mine = db.scalar(
        select(PhotoRemovalRequest.id).where(
            PhotoRemovalRequest.asset_id == asset.id,
            PhotoRemovalRequest.guest_session_id == ctx.session.id,
            PhotoRemovalRequest.state == "open",
        )
    )
    if mine is not None:
        response.status_code = status.HTTP_200_OK
        return RemovalOut(already=True)
    first_for_photo = (
        db.scalar(
            select(func.count())
            .select_from(PhotoRemovalRequest)
            .where(PhotoRemovalRequest.asset_id == asset.id, PhotoRemovalRequest.state == "open")
        )
        == 0
    )
    db.add(
        PhotoRemovalRequest(
            org_id=ctx.event.org_id,
            event_id=ctx.event.id,
            asset_id=asset.id,
            guest_session_id=ctx.session.id,
            reason=body.reason,
        )
    )
    try:
        db.flush()
    except IntegrityError:  # two taps at once: the other one won
        db.rollback()
        response.status_code = status.HTTP_200_OK
        return RemovalOut(already=True)
    audit(
        db,
        "guest.removal_request",
        org_id=ctx.event.org_id,
        event_id=ctx.event.id,
        object_type="asset",
        object_id=asset.id,
    )
    if first_for_photo:  # later requests for the same photo only raise the count in the inbox
        removals.notify_new(db, ctx.event)
    db.commit()
    return RemovalOut()


# ---- e-mail alerts for this event ------------------------------------------------------------
class AlertIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    email: EmailStr


class AlertOut(BaseModel):
    """Always the same answer, whatever the address was: nobody can find out who is subscribed."""

    status: str = "check_your_inbox"


@router.post("/alerts", response_model=AlertOut, status_code=status.HTTP_202_ACCEPTED)
def subscribe(body: AlertIn, ctx: Guest, request: Request, db: DbSession) -> AlertOut:
    _no_preview(ctx)
    if not mailer.configured():
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            {"code": "email_not_configured", "message": "E-mail alerts are not available here."},
        )
    address = mailer.valid_address(str(body.email))
    if address is None:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, "That e-mail address is not valid"
        )
    enforce(db, "guest.alert", f"session:{ctx.session.id}")
    enforce(db, "guest.alert_ip", f"ip:{client_ip(request)}")
    enforce(db, "guest.alert_address", f"addr:{address}")
    result = alerts.subscribe(db, ctx.grant, ctx.event, address)
    if result == "queued":
        audit(
            db,
            "guest.alert_signup",
            org_id=ctx.event.org_id,
            event_id=ctx.event.id,
            object_type="grant",
            object_id=ctx.grant.id,
        )
    db.commit()
    return AlertOut()


class PushIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    endpoint: str = Field(min_length=20, max_length=1000)
    p256dh: str = Field(min_length=20, max_length=200)
    auth: str = Field(min_length=10, max_length=100)


class PushOut(BaseModel):
    endpoint: str = Field(min_length=20, max_length=1000)


@router.post("/alerts/push", status_code=status.HTTP_204_NO_CONTENT)
def subscribe_push(body: PushIn, ctx: Guest, request: Request, db: DbSession) -> None:
    """"Tell me on this device" (22.3)."""
    _no_preview(ctx)
    enforce(db, "guest.alert", f"session:{ctx.session.id}")
    enforce(db, "guest.alert_ip", f"ip:{client_ip(request)}")
    if push.private_key() is None:
        raise HTTPException(
            status.HTTP_409_CONFLICT, {"code": "push_not_configured", "message": "Alerts are not available here."}
        )
    if not push.allowed_endpoint(body.endpoint) or not push.valid_keys(body.p256dh, body.auth):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "This browser's alert service is not supported.")
    if alerts.subscribe_push(db, ctx.grant, ctx.event, body.endpoint, body.p256dh, body.auth) == "active":
        audit(db, "guest.alert_signup", org_id=ctx.event.org_id, event_id=ctx.event.id,
              object_type="grant", object_id=ctx.grant.id)
    db.commit()


@router.post("/alerts/push/stop", status_code=status.HTTP_204_NO_CONTENT)
def stop_push(body: PushOut, ctx: Guest, db: DbSession) -> None:
    enforce(db, "guest.alert", f"session:{ctx.session.id}")
    alerts.unsubscribe_push(db, ctx.event.id, body.endpoint)
    db.commit()


class TokenIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    token: str = Field(min_length=10, max_length=200)


class ConfirmOut(BaseModel):
    event_name: str


@router.post("/alerts/confirm", response_model=ConfirmOut)
def confirm_alerts(body: TokenIn, request: Request, db: DbSession) -> ConfirmOut:
    """A button on the page the e-mail links to (a plain GET must never switch anything on: mail
    scanners open links)."""
    enforce(db, "guest.mail_link", f"ip:{client_ip(request)}")
    sub_id = mailtokens.verify("confirm", body.token)
    found = alerts.confirm(db, sub_id) if sub_id else None
    if found is None:
        db.commit()
        raise HTTPException(status.HTTP_404_NOT_FOUND, "This link is not valid any more")
    db.commit()
    return ConfirmOut(event_name=found[1].name)


def _unsubscribe(request: Request, db, token: str) -> None:
    enforce(db, "guest.mail_link", f"ip:{client_ip(request)}")
    sub_id = mailtokens.verify("unsub", token)
    if sub_id is not None:
        deletion_register.note(  # so an older backup cannot bring the address back
            db, "guest_unsubscribed", f"alert_{sub_id}", data={"what": "alert", "id": str(sub_id)},
            best_effort=True,
        )
        alerts.unsubscribe(db, sub_id)
    db.commit()


@router.post("/alerts/unsubscribe", status_code=status.HTTP_204_NO_CONTENT)
def unsubscribe(body: TokenIn, request: Request, db: DbSession) -> None:
    """Delete the address (the button on the page the e-mail links to). Always 204 for a
    well-formed call, so nothing can be learned from the answer."""
    _unsubscribe(request, db, body.token)


@router.post("/alerts/one-click", status_code=status.HTTP_204_NO_CONTENT)
def unsubscribe_one_click(
    request: Request, db: DbSession, t: Annotated[str, Query(min_length=10, max_length=200)]
) -> None:
    """The RFC 8058 one-click target named in the `List-Unsubscribe` header: mail apps POST here
    with `List-Unsubscribe=One-Click` as the body, which is ignored - the link alone decides."""
    _unsubscribe(request, db, t)


class ReturnIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    token: str = Field(min_length=10, max_length=200)
    password: str | None = Field(default=None, max_length=128)
    pin: str | None = Field(default=None, max_length=16)  # Phase 25: the gallery PIN, if it has one


@router.post("/return", response_model=GuestSessionOut)
def return_to_gallery(
    body: ReturnIn, request: Request, response: Response, db: DbSession, storage: Storage
) -> GuestSessionOut:
    """The link in an alert e-mail. It opens the same gallery as the original link, under the same
    rules (revoked, expired, archived, password) - it is a bearer secret exactly like that link."""
    ensure_gate_open(db)
    ip_key = f"ip:{client_ip(request)}"
    if guest_entry_limiter.blocked(db, ip_key):
        raise RateLimited(guest_entry_limiter.retry_after(), "Too many attempts. Try again later.")
    enforce(db, "guest.return", ip_key)
    sub_id = mailtokens.verify("return", body.token)
    row = None
    if sub_id is not None:
        row = db.execute(
            select(AccessGrant, Event)
            .join(GuestSubscription, GuestSubscription.grant_id == AccessGrant.id)
            .join(Event, (Event.id == AccessGrant.event_id) & (Event.org_id == AccessGrant.org_id))
            .where(GuestSubscription.id == sub_id, GuestSubscription.state == "active")
        ).first()
    grant, event = (row[0], row[1]) if row else (None, None)
    return admit(
        db, request, response, storage, grant, event, body.password, ip_key, via="alert_email",
        pin=body.pin,
    )


# ---- "anything new?" -------------------------------------------------------------------------
class PulseOut(BaseModel):
    photos: int  # photos this link shows right now
    photos_pending: int  # photos still being prepared or scanned


@router.get("/pulse", response_model=PulseOut)
def pulse(ctx: Guest, db: DbSession) -> PulseOut:
    enforce(db, "guest.pulse", f"session:{ctx.session.id}")
    return PulseOut(
        photos=alerts.visible_count(
            db, ctx.event.id, ctx.grant.album_id, ctx.grant.collection_id, ctx.grant.asset_id
        ),
        photos_pending=_photos_pending(db, ctx),
    )
