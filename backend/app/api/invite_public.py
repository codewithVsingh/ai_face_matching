"""Phase 17: the public side of an invitation - what a guest with the link sees and does.

No login, no cookie. The link token is in the path of every call, and every refusal about the link
itself (unknown, forged, replaced, not live, event archived) is the same 404. A reply is changed or
withdrawn only with its own *edit token* (header `X-Rsvp-Edit`), which belongs to exactly one reply on
exactly this invitation. Nothing here can open a photo other than the ones the host put on the page."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from typing import Annotated, Literal

from fastapi import APIRouter, Header, HTTPException, Query, Request, Response, status
from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator, model_validator
from sqlalchemy import select

from app import invitation_guests as guests_rules
from app import invitations as rules
from app import mailer, mailtokens, notifications, removals
from app import register as deletion_register
from app.api.assets import file_response
from app.api.guest import Storage
from app.audit import audit
from app.deps import DbSession
from app.models import (
    MAX_RSVP_NAME,
    MAX_RSVP_NOTE,
    Event,
    Invitation,
    InvitationGuest,
    Notification,
    RsvpResponse,
    StorageObject,
)
from app.ratelimit import (
    RateLimited,
    client_ip,
    enforce,
    grant_password_limiter,
    guest_entry_limiter,
)
from app.security import verify_password

router = APIRouter(prefix="/api/invite", tags=["invitation-public"])

Attending = Literal["yes", "maybe", "no"]
PassHeader = Annotated[str | None, Header(alias="X-Invite-Pass")]
EditHeader = Annotated[str | None, Header(alias="X-Rsvp-Edit")]
_NOT_FOUND = "This invitation is not available"


def _not_found() -> HTTPException:
    return HTTPException(status.HTTP_404_NOT_FOUND, _NOT_FOUND)


# ---- schemas -----------------------------------------------------------------------------------------
class RsvpRules(BaseModel):
    open: bool
    reason: str | None  # disabled | deadline_passed | event_over | full
    deadline_at: datetime | None
    max_guests: int
    spots_left: int | None  # None = no capacity set
    can_decline: bool = False  # full or closed to new yeses, but a "No" is still welcome (22.7)


class GuestView(BaseModel):
    name: str
    max_people: int  # the person and the plus-ones the host allowed
    replied: bool


class PublicInvitation(BaseModel):
    locked: bool
    title: str | None = None
    content: dict | None = None
    version: int | None = None
    rsvp: RsvpRules | None = None
    mail_available: bool = False  # an e-mail field is offered only when this server can send mail
    guest: GuestView | None = None  # 22.7: set when the link is a personal one from the guest list


class ReplyView(BaseModel):
    name: str
    attending: str
    guests: int
    note: str | None
    companions: list[str] = []
    email_hint: str | None  # "a***@example.com": enough to recognise it, not to learn it
    email_state: str


class RsvpOut(BaseModel):
    edit_token: str
    reply: ReplyView
    email: str  # none | check_your_inbox | not_available


class _ReplyBase(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=400)
    attending: Attending
    guests: int = Field(default=1, ge=0, le=10)
    note: str | None = Field(default=None, max_length=1000)
    companions: list[str] = Field(default_factory=list, max_length=10)  # names of the plus-ones
    email: EmailStr | None = None
    email_consent: bool = False

    @field_validator("name")
    @classmethod
    def _name(cls, v: str) -> str:
        v = rules.clean_line(v, MAX_RSVP_NAME)
        if not v:
            raise ValueError("Please give your name")
        return v

    @field_validator("note")
    @classmethod
    def _note(cls, v: str | None) -> str | None:
        return rules.clean_line(v, MAX_RSVP_NOTE) or None

    @model_validator(mode="after")
    def _consistent(self):
        if self.attending == "no":
            self.guests = 0
        elif self.guests < 1:
            raise ValueError("How many people are coming?")
        if self.email is not None and not self.email_consent:
            raise ValueError("Tick the box to get e-mails, or leave the address empty")
        return self


class RsvpIn(_ReplyBase):
    guest: str | None = Field(default=None, max_length=200)  # a personal link's signature (22.7)


class ReplyUpdateIn(_ReplyBase):
    remove_email: bool = False


class UnlockIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    password: str = Field(max_length=128)


class UnlockOut(BaseModel):
    pass_: str = Field(alias="pass")
    model_config = ConfigDict(populate_by_name=True)


class TokenIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    token: str = Field(min_length=10, max_length=200)


class ConfirmOut(BaseModel):
    title: str


# ---- helpers -----------------------------------------------------------------------------------------------
def _guest_view(db, inv: Invitation, token: str | None) -> GuestView | None:
    guest = guests_rules.guest_from(db, inv, token)
    if guest is None:  # a wrong or old personal link simply looks like the ordinary one
        return None
    return GuestView(name=guest.name, max_people=guests_rules.allowed_people(guest), replied=guests_rules.reply_of(db, guest) is not None)


def _hint(email: str | None) -> str | None:
    if not email or "@" not in email:
        return None
    local, domain = email.rsplit("@", 1)
    return f"{local[:1]}***@{domain}"


def _view(r: RsvpResponse) -> ReplyView:
    return ReplyView(
        name=r.name,
        attending=r.attending,
        guests=r.guests,
        note=r.note,
        companions=list(r.companions or []),
        email_hint=_hint(r.email),
        email_state=r.email_state,
    )


def _open(db, request: Request, token: str, pass_value: str | None, *, limit: str = "invite.view"):
    """The invitation this link opens and its published content, or the one 404. A locked invitation
    (password set, no valid pass) answers 401 `password_required`."""
    enforce(db, limit, f"ip:{client_ip(request)}")
    found = rules.resolve(db, token)
    content = rules.parse(found[0].published) if found else None
    if found is None or content is None:
        raise _not_found()
    inv, event = found
    if not rules.pass_ok(inv, pass_value):
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED,
            {"code": "password_required", "message": "This invitation needs a password."},
        )
    return inv, event, content


def _public_content(db, event: Event, content: rules.InvitationContent) -> dict:
    """What the page may show: the published content, with only photos that are still ready."""
    wanted = list(content.photo_ids) + ([content.cover_asset_id] if content.cover_asset_id else [])
    ok = rules.valid_photo_ids(db, event.id, wanted)
    data = rules.dump(content)
    data["photo_ids"] = [str(i) for i in content.photo_ids if i in ok]
    data["cover_asset_id"] = (
        str(content.cover_asset_id) if content.cover_asset_id and content.cover_asset_id in ok else None
    )
    data["title"] = rules.title_of(event, content)
    return data


def _rules_out(db, inv: Invitation, content, now: datetime) -> RsvpRules:
    taken = rules.yes_guests(db, inv.event_id)
    is_open, reason = rules.rsvp_status(inv, content, now, taken)
    left = None if inv.capacity_total is None else max(inv.capacity_total - taken, 0)
    return RsvpRules(
        open=is_open,
        reason=reason,
        deadline_at=inv.rsvp_deadline_at,
        max_guests=inv.max_guests_per_reply,
        spots_left=left,
        can_decline=reason == "full",
    )


def _notify_new_reply(db, event: Event, now: datetime) -> None:
    """Tell the studio, but at most one unread notice per event per hour: a popular invitation must
    not bury the bell. The notice never names a guest."""
    link = f"/app/events/{event.id}/invitation/replies"
    recent = db.scalar(
        select(Notification.id)
        .where(
            Notification.org_id == event.org_id,
            Notification.kind == "rsvp.new",
            Notification.link == link,
            Notification.read_at.is_(None),
            Notification.created_at > now - timedelta(hours=1),
        )
        .limit(1)
    )
    if recent is None:
        notifications.notify(
            db,
            event.org_id,
            removals.recipients(db, event),
            "rsvp.new",
            "New RSVP replies",
            body=event.name,
            link=link,
        )


def _apply_email(
    db, inv, event, content, resp: RsvpResponse, body: _ReplyBase, request: Request, now
) -> str:
    """Handle the optional address. The answer is the same whatever the address is."""
    if body.email is None:
        return "none"
    if not mailer.configured():
        return "not_available"
    address = mailer.valid_address(str(body.email))
    if address is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "That e-mail address is not valid")
    enforce(db, "invite.rsvp_address", f"addr:{address}")
    rules.ask_to_confirm(db, inv, event, content, resp, address, now=now)
    return "check_your_inbox"


# ---- links in e-mails (registered before the /{token} routes) ------------------------------------------------
@router.post("/mail/confirm", response_model=ConfirmOut)
def confirm_mail(body: TokenIn, request: Request, db: DbSession) -> ConfirmOut:
    """A button on the page the e-mail links to (a plain GET must never switch anything on: mail
    scanners open links)."""
    enforce(db, "guest.mail_link", f"ip:{client_ip(request)}")
    rid = mailtokens.verify("rsvp_confirm", body.token)
    found = rules.confirm_email(db, rid) if rid else None
    db.commit()
    if found is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "This link is not valid any more")
    _resp, event, content = found
    return ConfirmOut(title=rules.title_of(event, content))


def _unsubscribe(request: Request, db, token: str) -> None:
    enforce(db, "guest.mail_link", f"ip:{client_ip(request)}")
    rid = mailtokens.verify("rsvp_unsub", token)
    resp = db.get(RsvpResponse, rid) if rid else None
    if resp is not None:
        deletion_register.note(
            db, "guest_unsubscribed", f"rsvp_{resp.id}", data={"what": "rsvp", "id": str(resp.id)},
            best_effort=True,
        )
        rules.drop_email(db, resp)
    db.commit()


@router.post("/mail/unsubscribe", status_code=status.HTTP_204_NO_CONTENT)
def unsubscribe(body: TokenIn, request: Request, db: DbSession) -> None:
    """Delete the address (the reply itself stays). Always 204 for a well-formed call."""
    _unsubscribe(request, db, body.token)


@router.post("/mail/one-click", status_code=status.HTTP_204_NO_CONTENT)
def unsubscribe_one_click(
    request: Request, db: DbSession, t: Annotated[str, Query(min_length=10, max_length=200)]
) -> None:
    """The RFC 8058 target named in `List-Unsubscribe`: mail apps POST here."""
    _unsubscribe(request, db, t)


# ---- the invitation ---------------------------------------------------------------------------------------------
@router.get("/{token}", response_model=PublicInvitation)
def get_invitation(
    token: str,
    request: Request,
    db: DbSession,
    x_invite_pass: PassHeader = None,
    g: Annotated[str | None, Query(max_length=200)] = None,
) -> PublicInvitation:
    enforce(db, "invite.view", f"ip:{client_ip(request)}")
    found = rules.resolve(db, token)
    content = rules.parse(found[0].published) if found else None
    if found is None or content is None:
        raise _not_found()
    inv, event = found
    if not rules.pass_ok(inv, x_invite_pass):
        return PublicInvitation(locked=True)
    now = datetime.now(UTC)
    return PublicInvitation(
        locked=False,
        title=rules.title_of(event, content),
        content=_public_content(db, event, content),
        version=inv.version,
        rsvp=_rules_out(db, inv, content, now),
        mail_available=mailer.configured(),
        guest=_guest_view(db, inv, g),
    )


@router.post("/{token}/unlock", response_model=UnlockOut, response_model_by_alias=True)
def unlock(token: str, body: UnlockIn, request: Request, db: DbSession) -> UnlockOut:
    ip_key = f"ip:{client_ip(request)}"
    if guest_entry_limiter.blocked(db, ip_key):
        raise RateLimited(guest_entry_limiter.retry_after(), "Too many attempts. Try again later.")
    enforce(db, "invite.view", ip_key)
    found = rules.resolve(db, token)
    if found is None:
        guest_entry_limiter.record_failure(db, ip_key)
        raise _not_found()
    inv, _event = found
    link_key = f"invite:{inv.event_id}"
    grant_password_limiter.raise_if_blocked(db, link_key)
    if inv.password_hash is not None and not verify_password(body.password, inv.password_hash):
        grant_password_limiter.record_failure(db, link_key)
        guest_entry_limiter.record_failure(db, ip_key)
        raise HTTPException(status.HTTP_403_FORBIDDEN, "That password is not right")
    return UnlockOut(pass_=rules.make_pass(inv))


@router.get("/{token}/photo/{asset_id}")
def get_photo(
    token: str,
    asset_id: uuid.UUID,
    request: Request,
    db: DbSession,
    storage: Storage,
    size: Literal["thumb", "preview"] = "preview",
    x_invite_pass: PassHeader = None,
) -> Response:
    """Web-size copy of ONE of the photos the host put on the page. Never an original, never any
    other photo of the event."""
    _inv, event, content = _open(db, request, token, x_invite_pass, limit="invite.file")
    chosen = set(content.photo_ids) | ({content.cover_asset_id} if content.cover_asset_id else set())
    if asset_id not in chosen or asset_id not in rules.valid_photo_ids(db, event.id, [asset_id]):
        raise _not_found()
    obj = db.scalar(
        select(StorageObject).where(StorageObject.asset_id == asset_id, StorageObject.kind == size)
    )
    if obj is None:
        raise _not_found()
    return file_response(storage, obj, {"Cache-Control": "private, max-age=300"})


@router.get("/{token}/calendar.ics")
def calendar(
    token: str, request: Request, db: DbSession, x_invite_pass: PassHeader = None
) -> Response:
    _inv, event, content = _open(db, request, token, x_invite_pass)
    if content.starts_at is None:
        raise _not_found()
    return Response(
        content=rules.calendar_file(event, content),
        media_type="text/calendar; charset=utf-8",
        headers={
            "Content-Disposition": 'attachment; filename="invitation.ics"',
            "Cache-Control": "no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )


# ---- replies ---------------------------------------------------------------------------------------------------------
@router.post("/{token}/rsvp", response_model=RsvpOut, status_code=status.HTTP_201_CREATED)
def send_reply(
    token: str, body: RsvpIn, request: Request, db: DbSession, x_invite_pass: PassHeader = None
) -> RsvpOut:
    inv, event, content = _open(db, request, token, x_invite_pass, limit="invite.rsvp")
    enforce(db, "invite.rsvp_link", f"link:{inv.event_id}")
    now = datetime.now(UTC)
    inv = rules.lock_invitation(db, event.id)  # capacity and the cap on replies are checked under this lock
    if not inv.live:
        raise _not_found()
    guest = guests_rules.guest_from(db, inv, body.guest, lock=True) if body.guest else None
    if body.guest and guest is None:
        raise _not_found()  # a personal link that no longer works
    companions = guests_rules.clean_companions(body.companions, body.guests, body.attending)
    existing = guests_rules.reply_of(db, guest) if guest else None
    if existing is None:
        rules.check_room_for_new(db, event.id)
    rules.check_can_reply(
        db, inv, content, attending=body.attending, guests=body.guests, now=now,
        skip=existing.id if existing else None,
        max_guests=guests_rules.allowed_people(guest) if guest else None,
    )
    if existing is not None:  # the same person answering again through their own link: change that reply
        resp = existing
        resp.name, resp.attending, resp.guests, resp.note = body.name, body.attending, body.guests, body.note
        resp.companions, resp.updated_at = companions, now
    else:
        resp = RsvpResponse(
            org_id=event.org_id,
            event_id=event.id,
            name=body.name,
            attending=body.attending,
            guests=body.guests,
            note=body.note,
            companions=companions,
            guest_id=guest.id if guest else None,
            created_at=now,
            updated_at=now,
        )
        db.add(resp)
    db.flush()
    email = _apply_email(db, inv, event, content, resp, body, request, now)
    audit(
        db,
        "invitation.reply",
        org_id=event.org_id,
        event_id=event.id,
        object_type="invitation",
        object_id=event.id,
        answer=body.attending,
    )
    _notify_new_reply(db, event, now)
    db.commit()
    return RsvpOut(edit_token=rules.edit_token(resp), reply=_view(resp), email=email)


def _own_reply(db, event: Event, edit: str | None, *, lock: bool = False) -> RsvpResponse:
    resp = rules.load_reply(db, event.id, edit or "", lock=lock)
    if resp is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Reply not found")
    return resp


@router.get("/{token}/reply", response_model=ReplyView)
def get_reply(
    token: str,
    request: Request,
    db: DbSession,
    x_invite_pass: PassHeader = None,
    x_rsvp_edit: EditHeader = None,
) -> ReplyView:
    _inv, event, _content = _open(db, request, token, x_invite_pass, limit="invite.reply")
    return _view(_own_reply(db, event, x_rsvp_edit))


@router.put("/{token}/reply", response_model=RsvpOut)
def change_reply(
    token: str,
    body: ReplyUpdateIn,
    request: Request,
    db: DbSession,
    x_invite_pass: PassHeader = None,
    x_rsvp_edit: EditHeader = None,
) -> RsvpOut:
    inv, event, content = _open(db, request, token, x_invite_pass, limit="invite.reply")
    now = datetime.now(UTC)
    inv = rules.lock_invitation(db, event.id)
    resp = _own_reply(db, event, x_rsvp_edit, lock=True)
    guest = db.get(InvitationGuest, resp.guest_id) if resp.guest_id else None
    rules.check_can_reply(
        db, inv, content, attending=body.attending, guests=body.guests, now=now, skip=resp.id,
        max_guests=guests_rules.allowed_people(guest) if guest else None,
    )
    resp.name, resp.attending, resp.guests, resp.note = body.name, body.attending, body.guests, body.note
    resp.companions = guests_rules.clean_companions(body.companions, body.guests, body.attending)
    resp.updated_at = now
    email = "none"
    if body.email is not None:
        email = _apply_email(db, inv, event, content, resp, body, request, now)
    elif body.remove_email:
        rules.drop_email(db, resp)
    elif resp.email is not None:
        email = "check_your_inbox" if resp.email_state == "pending" else "none"
    db.commit()
    return RsvpOut(edit_token=rules.edit_token(resp), reply=_view(resp), email=email)


@router.delete("/{token}/reply", status_code=status.HTTP_204_NO_CONTENT)
def withdraw_reply(
    token: str,
    request: Request,
    db: DbSession,
    x_invite_pass: PassHeader = None,
    x_rsvp_edit: EditHeader = None,
) -> None:
    """Withdraw the reply: the row, its note and its address are deleted. Allowed after the deadline
    too: nobody should be unable to take their own data back."""
    _inv, event, _content = _open(db, request, token, x_invite_pass, limit="invite.reply")
    resp = _own_reply(db, event, x_rsvp_edit, lock=True)
    address = resp.email
    db.delete(resp)
    db.flush()
    rules.forget_address(db, event.id, address)
    db.commit()
