"""22.7: the host's guest list for an invitation: add or import people, give each a personal link and
plus-ones, send the invitation or a reminder by e-mail, SMS or WhatsApp, and see what was sent.

Needs `invitation.manage` to change anything and `invitation.view` to look (a collaborator sees names
and who replied, never an address, a number or a link)."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from fastapi import APIRouter, HTTPException, Response, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select

from app import invitation_guests as rules
from app import invitations as inv_rules
from app.audit import audit
from app.billing import entitlements
from app.deps import CurrentUser, DbSession, event_has_perm, load_event
from app.messaging import providers
from app.models import (
    Event,
    Invitation,
    InvitationGuest,
    InvitationReminderLog,
    Organization,
    RsvpResponse,
)
from app.ratelimit import enforce

router = APIRouter(prefix="/api", tags=["invitation-guests"])

Channel = Literal["email", "sms", "whatsapp"]


class GuestIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=400)
    email: str | None = Field(default=None, max_length=320)
    phone: str | None = Field(default=None, max_length=32)
    plus_ones: int = Field(default=0, ge=0, le=rules.MAX_PLUS_ONES)


class GuestPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str | None = Field(default=None, min_length=1, max_length=400)
    email: str | None = Field(default=None, max_length=320)
    phone: str | None = Field(default=None, max_length=32)
    plus_ones: int | None = Field(default=None, ge=0, le=rules.MAX_PLUS_ONES)


class ImportIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: str = Field(min_length=1, max_length=200_000)


class SendIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    channel: Channel
    kind: Literal["invite", "reminder"] = "invite"
    guest_ids: list[uuid.UUID] | None = Field(default=None, max_length=rules.MAX_GUESTS)
    # without guest_ids: "invite" goes to people not yet invited; "reminder" to people who have not replied
    everyone: bool = False


class GuestOut(BaseModel):
    id: uuid.UUID
    name: str
    email: str | None
    phone: str | None
    plus_ones: int
    status: str  # not_invited | invited | yes | maybe | no
    reply_people: int | None
    companions: list[str]
    invited_at: datetime | None
    invited_via: str | None
    last_sent_at: datetime | None
    link: str | None  # the personal link; only for people who manage the invitation


class GuestsPage(BaseModel):
    total: int
    items: list[GuestOut]
    counts: dict
    channels: dict


class ImportOut(BaseModel):
    added: int
    problems: list[str]


class SendOut(BaseModel):
    queued: int
    skipped: dict[str, int]  # why the rest were not sent: no_address, suppressed, too_soon, not_configured, ...


class LogOut(BaseModel):
    id: uuid.UUID
    kind: str
    channel: str
    sent: int
    skipped: int
    at: datetime


def _load(db, user, event_id: uuid.UUID, need: str) -> tuple[Event, Invitation]:
    event = load_event(db, user, event_id, need=need)
    if event.kind != "event":
        raise HTTPException(status.HTTP_409_CONFLICT, "Invitations are for events, not standalone galleries")
    inv = db.get(Invitation, event.id)
    if inv is None:
        inv = Invitation(event_id=event.id, org_id=event.org_id)
        db.add(inv)
        db.flush()
    return event, inv


def _guest(db, event: Event, guest_id: uuid.UUID) -> InvitationGuest:
    g = db.get(InvitationGuest, guest_id)
    if g is None or g.event_id != event.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Guest not found")
    return g


def _out(db, inv: Invitation, g: InvitationGuest, reply: RsvpResponse | None, show_contact: bool) -> GuestOut:
    status_ = reply.attending if reply else ("invited" if g.invited_at else "not_invited")
    return GuestOut(
        id=g.id,
        name=g.name,
        email=g.email if show_contact else None,
        phone=g.phone if show_contact else None,
        plus_ones=g.plus_ones,
        status=status_,
        reply_people=reply.guests if reply else None,
        companions=list(reply.companions or []) if reply else [],
        invited_at=g.invited_at,
        invited_via=g.invited_via,
        last_sent_at=g.last_sent_at,
        link=rules.personal_url(inv, g) if show_contact else None,
    )


def _audit(db, event: Event, user, action: str, **meta) -> None:
    audit(db, action, org_id=event.org_id, event_id=event.id, actor=user.id, object_type="invitation", object_id=event.id, **meta)


def _bad(message: str) -> HTTPException:
    return HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, message)


def _guard_feature(db, event: Event) -> None:
    entitlements.require_feature(db, db.get(Organization, event.org_id), "invitations")


@router.get("/events/{event_id}/invitation/guests", response_model=GuestsPage)
def list_guests(event_id: uuid.UUID, user: CurrentUser, db: DbSession) -> GuestsPage:
    event, inv = _load(db, user, event_id, "invitation.view")
    show = event_has_perm(db, user, event, "invitation.manage")
    guests = list(db.scalars(select(InvitationGuest).where(InvitationGuest.event_id == event.id).order_by(InvitationGuest.created_at, InvitationGuest.id)))
    replies = {r.guest_id: r for r in db.scalars(select(RsvpResponse).where(RsvpResponse.event_id == event.id, RsvpResponse.guest_id.is_not(None)))}
    items = [_out(db, inv, g, replies.get(g.id), show) for g in guests]
    counts = {k: sum(1 for i in items if i.status == k) for k in ("not_invited", "invited", "yes", "maybe", "no")}
    channels = {c: providers.problem(c) is None for c in ("sms", "whatsapp")}
    from app import mailer

    channels["email"] = mailer.configured()
    return GuestsPage(total=len(items), items=items, counts=counts, channels=channels)


@router.post("/events/{event_id}/invitation/guests", response_model=GuestOut, status_code=status.HTTP_201_CREATED)
def add_guest(event_id: uuid.UUID, body: GuestIn, user: CurrentUser, db: DbSession) -> GuestOut:
    event, inv = _load(db, user, event_id, "invitation.manage")
    _guard_feature(db, event)
    total = db.scalar(select(func.count()).select_from(InvitationGuest).where(InvitationGuest.event_id == event.id)) or 0
    if total >= rules.MAX_GUESTS:
        raise HTTPException(status.HTTP_409_CONFLICT, f"At most {rules.MAX_GUESTS} guests on the list")
    try:
        g = rules.add(db, inv, event, name=body.name, email=body.email, phone=body.phone, plus_ones=body.plus_ones)
    except ValueError as exc:
        raise _bad(str(exc)) from None
    _audit(db, event, user, "invitation.guest_add")
    db.commit()
    return _out(db, inv, g, None, True)


@router.post("/events/{event_id}/invitation/guests/import", response_model=ImportOut)
def import_guests(event_id: uuid.UUID, body: ImportIn, user: CurrentUser, db: DbSession) -> ImportOut:
    """Paste lines like `Asha Mehta, asha@example.com, +91 98765 43210, 2`. Lines that cannot be used are
    listed, the rest are added."""
    event, inv = _load(db, user, event_id, "invitation.manage")
    _guard_feature(db, event)
    rows, problems = rules.parse_list(body.text)
    room = rules.MAX_GUESTS - (db.scalar(select(func.count()).select_from(InvitationGuest).where(InvitationGuest.event_id == event.id)) or 0)
    added = 0
    for r in rows:
        if added >= room:
            problems.append(f"Line {r['line']}: the list is full ({rules.MAX_GUESTS})")
            continue
        try:
            rules.add(db, inv, event, name=r["name"], email=r["email"], phone=r["phone"], plus_ones=r["plus_ones"])
            added += 1
        except ValueError as exc:
            problems.append(f"Line {r['line']}: {exc}")
    _audit(db, event, user, "invitation.guest_import", added=added)
    db.commit()
    return ImportOut(added=added, problems=problems[:50])


@router.patch("/events/{event_id}/invitation/guests/{guest_id}", response_model=GuestOut)
def edit_guest(event_id: uuid.UUID, guest_id: uuid.UUID, body: GuestPatch, user: CurrentUser, db: DbSession) -> GuestOut:
    event, inv = _load(db, user, event_id, "invitation.manage")
    g = _guest(db, event, guest_id)
    sent = body.model_fields_set
    try:
        if "name" in sent and body.name is not None:
            g.name = inv_rules.clean_line(body.name, 100) or g.name
        if "email" in sent:
            g.email = rules._email(body.email)
            if (body.email or "").strip() and g.email is None:
                raise ValueError("That e-mail address is not valid")
        if "phone" in sent:
            g.phone = rules._phone(body.phone)
            if (body.phone or "").strip() and g.phone is None:
                raise ValueError("That mobile number is not valid")
        if "plus_ones" in sent and body.plus_ones is not None:
            g.plus_ones = body.plus_ones
    except ValueError as exc:
        raise _bad(str(exc)) from None
    reply = rules.reply_of(db, g)
    db.commit()
    return _out(db, inv, g, reply, True)


@router.delete("/events/{event_id}/invitation/guests/{guest_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_guest(event_id: uuid.UUID, guest_id: uuid.UUID, user: CurrentUser, db: DbSession) -> Response:
    """Take a person off the list. Their reply, if any, stays as an ordinary one; the personal link stops working."""
    event, _inv = _load(db, user, event_id, "invitation.manage")
    g = _guest(db, event, guest_id)
    db.delete(g)
    _audit(db, event, user, "invitation.guest_remove")
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/events/{event_id}/invitation/guests/send", response_model=SendOut)
def send_guests(event_id: uuid.UUID, body: SendIn, user: CurrentUser, db: DbSession) -> SendOut:
    event, inv = _load(db, user, event_id, "invitation.manage")
    _guard_feature(db, event)
    enforce(db, "message.send", f"user:{user.id}")
    content = inv_rules.parse(inv.published)
    if not inv.live or content is None:
        raise HTTPException(status.HTTP_409_CONFLICT, {"code": "not_live", "message": "Publish the invitation first."})
    if body.channel != "email":
        problem = providers.problem(body.channel, "invitation_reminder" if body.kind == "reminder" else "invitation_invite")
        if problem:
            raise HTTPException(status.HTTP_409_CONFLICT, {"code": "not_configured", "message": problem})
    q = select(InvitationGuest).where(InvitationGuest.event_id == event.id)
    if body.guest_ids:
        q = q.where(InvitationGuest.id.in_(body.guest_ids))
    elif not body.everyone:
        if body.kind == "invite":
            q = q.where(InvitationGuest.invited_at.is_(None))
        else:
            q = q.where(~select(RsvpResponse.id).where(RsvpResponse.guest_id == InvitationGuest.id).exists())
    guests = list(db.scalars(q.order_by(InvitationGuest.created_at)))
    if not guests:
        raise HTTPException(status.HTTP_409_CONFLICT, {"code": "nobody", "message": "There is nobody to send to."})
    counts = rules.send_many(db, inv, event, content, guests, body.channel, reminder=body.kind == "reminder", by_user=user.id)
    queued = counts.pop("queued", 0)
    _audit(db, event, user, "invitation.guest_send", channel=body.channel, kind=body.kind, queued=queued)
    db.commit()
    return SendOut(queued=queued, skipped=counts)


@router.get("/events/{event_id}/invitation/reminders", response_model=list[LogOut])
def sent_log(event_id: uuid.UUID, user: CurrentUser, db: DbSession) -> list[LogOut]:
    """What the invitation has sent so far, newest first (guest-list messages, manual and automatic reminders)."""
    event, _inv = _load(db, user, event_id, "invitation.view")
    rows = db.scalars(select(InvitationReminderLog).where(InvitationReminderLog.event_id == event.id).order_by(InvitationReminderLog.at.desc()).limit(200))
    return [LogOut(id=r.id, kind=r.kind, channel=r.channel, sent=r.sent, skipped=r.skipped, at=r.at) for r in rows]
