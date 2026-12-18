"""Phase 17: the studio's side of digital invitations.

Build the invitation (draft -> publish), set the RSVP rules, share the link, watch the replies,
export them and send a reminder. A collaborator may look at the invitation and the replies
(`invitation.view`) but not change anything or see guests' e-mail addresses (`invitation.manage`)."""

from __future__ import annotations

import csv
import io
import re
import uuid
from datetime import UTC, datetime
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Query, Response, status
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import delete, func, or_, select
from sqlalchemy.exc import IntegrityError

from app import invitation_guests as guests_rules
from app import invitations as rules
from app import mailer
from app.audit import audit
from app.billing import entitlements
from app.deps import CurrentUser, DbSession, event_has_perm, load_event
from app.models import Event, Invitation, Organization, RsvpResponse
from app.proofing_export import neutralise
from app.ratelimit import enforce
from app.security import hash_password

router = APIRouter(prefix="/api", tags=["invitation"])

Attending = Literal["yes", "maybe", "no"]


# ---- schemas -------------------------------------------------------------------------------------
class RulesOut(BaseModel):
    rsvp_enabled: bool
    rsvp_deadline_at: datetime | None
    max_guests_per_reply: int
    capacity_total: int | None
    remind_days_before: int | None
    has_password: bool


class RemindOut(BaseModel):
    ok: bool
    reason: str | None  # email_not_configured | not_live | too_soon | event_over | nobody
    recipients: int
    next_at: datetime | None = None


class InvitationOut(BaseModel):
    event_id: uuid.UUID
    exists: bool
    status: str  # none | draft | published | changes | unpublished
    live: bool
    draft: dict | None
    published: dict | None
    version: int
    link_path: str | None
    rules: RulesOut
    totals: dict
    mail_configured: bool
    remind: RemindOut
    draft_updated_at: datetime | None
    published_at: datetime | None
    can_manage: bool


class SettingsIn(BaseModel):
    """Only what is sent changes (null clears a deadline, capacity or reminder)."""

    model_config = ConfigDict(extra="forbid")
    rsvp_enabled: bool | None = None
    rsvp_deadline_at: datetime | None = None
    max_guests_per_reply: int | None = Field(default=None, ge=1, le=10)
    capacity_total: int | None = Field(default=None, ge=1, le=5000)
    remind_days_before: int | None = Field(default=None, ge=0, le=14)
    password: str | None = Field(default=None, min_length=4, max_length=128)
    clear_password: bool = False

    @field_validator("rsvp_deadline_at")
    @classmethod
    def _tz(cls, v):
        if v is not None and v.tzinfo is None:
            raise ValueError("Give the time with a time zone (for example ...Z)")
        return v


class ReplyOut(BaseModel):
    id: uuid.UUID
    name: str
    attending: str
    guests: int
    note: str | None
    companions: list[str] = []  # names of the plus-ones
    from_guest_list: bool = False  # came through a personal link
    email: str | None  # only for people who may manage the invitation
    email_state: str
    created_at: datetime
    updated_at: datetime


class RepliesPage(BaseModel):
    total: int
    items: list[ReplyOut]
    totals: dict


class ReminderResult(BaseModel):
    queued: int


# ---- helpers ---------------------------------------------------------------------------------------
def _manages(db, user, event: Event) -> bool:
    return event_has_perm(db, user, event, "invitation.manage")


def _not_an_event(event: Event) -> HTTPException | None:
    if event.kind != "event":
        return HTTPException(
            status.HTTP_409_CONFLICT, "Invitations are for events, not standalone galleries"
        )
    return None


def _audit(db, event: Event, user, action: str, **meta) -> None:
    # what happened, never a guest's name, note, address or any link
    audit(
        db,
        action,
        org_id=event.org_id,
        event_id=event.id,
        actor=user.id,
        object_type="invitation",
        object_id=event.id,
        **meta,
    )


def _get_or_create(db, event: Event) -> Invitation:
    inv = db.get(Invitation, event.id)
    if inv is None:
        inv = Invitation(event_id=event.id, org_id=event.org_id)
        db.add(inv)
        try:
            db.flush()
        except IntegrityError:  # another request created it first
            db.rollback()
            inv = db.get(Invitation, event.id)
            assert inv is not None
    return inv


def _status(inv: Invitation | None) -> str:
    if inv is None:
        return "none"
    if inv.published is None:
        return "draft"
    if not inv.live:
        return "unpublished"
    return "changes" if inv.draft is not None and inv.draft != inv.published else "published"


def _remind_state(db, inv: Invitation | None, now: datetime) -> RemindOut:
    if inv is None or not inv.live:
        return RemindOut(ok=False, reason="not_live", recipients=0)
    n = len(rules.remindable(db, inv.event_id))
    problem = rules.manual_reminder_problem(inv, now)
    content = rules.parse(inv.published)
    over = rules.ends_utc(content) if content else None
    if problem == "email_not_configured":
        return RemindOut(ok=False, reason=problem, recipients=n)
    if over is not None and now >= over:
        return RemindOut(ok=False, reason="event_over", recipients=n)
    if problem == "too_soon":
        assert inv.last_manual_reminder_at is not None
        return RemindOut(
            ok=False,
            reason=problem,
            recipients=n,
            next_at=inv.last_manual_reminder_at + rules.MANUAL_REMINDER_GAP,
        )
    if n == 0:
        return RemindOut(ok=False, reason="nobody", recipients=0)
    return RemindOut(ok=True, reason=None, recipients=n)


def _out(db, event: Event, inv: Invitation | None, user) -> InvitationOut:
    now = datetime.now(UTC)
    blank = Invitation(event_id=event.id, org_id=event.org_id)
    blank.rsvp_enabled, blank.max_guests_per_reply, blank.remind_days_before = True, 4, 2
    shown = inv or blank
    manages = _manages(db, user, event)
    return InvitationOut(
        event_id=event.id,
        exists=inv is not None,
        status=_status(inv),
        live=bool(inv and inv.live),
        draft=inv.draft if inv else None,
        published=inv.published if inv else None,
        version=inv.version if inv else 0,
        # the link is a capability: only people who may share the invitation get to see it
        link_path=rules.link_path(inv) if inv and manages else None,
        rules=RulesOut(
            rsvp_enabled=shown.rsvp_enabled,
            rsvp_deadline_at=shown.rsvp_deadline_at,
            max_guests_per_reply=shown.max_guests_per_reply,
            capacity_total=shown.capacity_total,
            remind_days_before=shown.remind_days_before,
            has_password=shown.password_hash is not None,
        ),
        totals=rules.totals(db, event.id, shown) if inv else rules.totals_empty(),
        mail_configured=mailer.configured(),
        remind=_remind_state(db, inv, now),
        draft_updated_at=inv.draft_updated_at if inv else None,
        published_at=inv.published_at if inv else None,
        can_manage=manages,
    )


def _like(text: str) -> str:
    return "%" + re.sub(r"([\\%_])", r"\\\1", text) + "%"


def _reply_out(r: RsvpResponse, show_email: bool) -> ReplyOut:
    return ReplyOut(
        id=r.id,
        name=r.name,
        attending=r.attending,
        guests=r.guests,
        note=r.note,
        companions=list(r.companions or []),
        from_guest_list=r.guest_id is not None,
        email=r.email if show_email else None,
        email_state=r.email_state,
        created_at=r.created_at,
        updated_at=r.updated_at,
    )


# ---- the invitation ----------------------------------------------------------------------------------
@router.get("/events/{event_id}/invitation", response_model=InvitationOut)
def get_invitation(event_id: uuid.UUID, user: CurrentUser, db: DbSession) -> InvitationOut:
    event = load_event(db, user, event_id, need="invitation.view")
    if (bad := _not_an_event(event)) is not None:
        raise bad
    return _out(db, event, db.get(Invitation, event.id), user)


@router.put("/events/{event_id}/invitation/draft", response_model=InvitationOut)
def save_draft(
    event_id: uuid.UUID, body: rules.InvitationContent, user: CurrentUser, db: DbSession
) -> InvitationOut:
    event = load_event(db, user, event_id, need="invitation.manage")
    entitlements.require_feature(db, db.get(Organization, event.org_id), "invitations")
    if (bad := _not_an_event(event)) is not None:
        raise bad
    if event.state != "active":
        raise HTTPException(status.HTTP_409_CONFLICT, "Event is archived")
    if (problem := rules.check_references(db, event.id, body)) is not None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, problem)
    inv = _get_or_create(db, event)
    inv.draft = rules.dump(body)
    inv.draft_updated_at, inv.draft_updated_by = datetime.now(UTC), user.id
    _audit(db, event, user, "invitation.save")
    db.commit()
    return _out(db, event, inv, user)


@router.post("/events/{event_id}/invitation/publish", response_model=InvitationOut)
def publish(event_id: uuid.UUID, user: CurrentUser, db: DbSession) -> InvitationOut:
    event = load_event(db, user, event_id, need="invitation.manage")
    entitlements.require_feature(db, db.get(Organization, event.org_id), "invitations")
    if (bad := _not_an_event(event)) is not None:
        raise bad
    if event.state != "active":
        raise HTTPException(status.HTTP_409_CONFLICT, "Event is archived")
    inv = db.get(Invitation, event.id)
    content = rules.parse(inv.draft) if inv else None
    if inv is None or content is None:
        raise HTTPException(status.HTTP_409_CONFLICT, "Save the invitation first")
    if (problem := rules.publish_problem(content)) is not None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, problem)
    if (problem := rules.check_references(db, event.id, content)) is not None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, problem)
    inv.published, inv.live = inv.draft, True
    inv.version += 1
    inv.published_at, inv.published_by = datetime.now(UTC), user.id
    _audit(db, event, user, "invitation.publish", version=inv.version)
    db.commit()
    return _out(db, event, inv, user)


@router.post("/events/{event_id}/invitation/unpublish", response_model=InvitationOut)
def unpublish(event_id: uuid.UUID, user: CurrentUser, db: DbSession) -> InvitationOut:
    event = load_event(db, user, event_id, need="invitation.manage")
    inv = db.get(Invitation, event.id)
    if inv is None or not inv.live:
        raise HTTPException(status.HTTP_409_CONFLICT, "The invitation is not published")
    inv.live = False
    _audit(db, event, user, "invitation.unpublish")
    db.commit()
    return _out(db, event, inv, user)


@router.patch("/events/{event_id}/invitation/settings", response_model=InvitationOut)
def update_settings(
    event_id: uuid.UUID, body: SettingsIn, user: CurrentUser, db: DbSession
) -> InvitationOut:
    """The RSVP rules and the password. They apply at once: they are not part of the draft."""
    event = load_event(db, user, event_id, need="invitation.manage")
    entitlements.require_feature(db, db.get(Organization, event.org_id), "invitations")
    if (bad := _not_an_event(event)) is not None:
        raise bad
    sent = body.model_fields_set
    if body.password is not None and body.clear_password:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, "Set a password or clear it, not both"
        )
    inv = _get_or_create(db, event)
    changed: list[str] = []
    if "rsvp_enabled" in sent and body.rsvp_enabled is not None:
        inv.rsvp_enabled = body.rsvp_enabled
        changed.append("rsvp_enabled")
    if "rsvp_deadline_at" in sent:
        inv.rsvp_deadline_at = body.rsvp_deadline_at
        changed.append("deadline")
    if "max_guests_per_reply" in sent and body.max_guests_per_reply is not None:
        inv.max_guests_per_reply = body.max_guests_per_reply
        changed.append("max_guests")
    if "capacity_total" in sent:
        inv.capacity_total = body.capacity_total
        changed.append("capacity")
    if "remind_days_before" in sent:
        inv.remind_days_before = body.remind_days_before
        changed.append("reminders")
    if body.password is not None:
        inv.password_hash = hash_password(body.password)
        changed.append("password_set")
    elif body.clear_password:
        inv.password_hash = None
        changed.append("password_cleared")
    _audit(db, event, user, "invitation.settings", changed=changed)
    db.commit()
    return _out(db, event, inv, user)


@router.post("/events/{event_id}/invitation/replace-link", response_model=InvitationOut)
def replace_link(event_id: uuid.UUID, user: CurrentUser, db: DbSession) -> InvitationOut:
    """A new link; every earlier copy stops working at once. Replies are kept."""
    event = load_event(db, user, event_id, need="invitation.manage")
    inv = db.get(Invitation, event.id)
    if inv is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No invitation yet")
    inv.link_version += 1
    _audit(db, event, user, "invitation.replace_link")
    db.commit()
    return _out(db, event, inv, user)


# ---- replies ---------------------------------------------------------------------------------------------
def _replies_query(event_id: uuid.UUID, attending: str | None, q: str | None):
    stmt = select(RsvpResponse).where(RsvpResponse.event_id == event_id)
    if attending:
        stmt = stmt.where(RsvpResponse.attending == attending)
    if q:
        like = _like(q.strip())
        stmt = stmt.where(
            or_(RsvpResponse.name.ilike(like, escape="\\"), RsvpResponse.note.ilike(like, escape="\\"))
        )
    return stmt


@router.get("/events/{event_id}/invitation/replies", response_model=RepliesPage)
def list_replies(
    event_id: uuid.UUID,
    user: CurrentUser,
    db: DbSession,
    attending: Attending | None = None,
    q: Annotated[str | None, Query(max_length=100)] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 100,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> RepliesPage:
    event = load_event(db, user, event_id, need="invitation.view")
    inv = db.get(Invitation, event.id)
    if inv is None:
        return RepliesPage(total=0, items=[], totals=rules.totals_empty())
    base = _replies_query(event.id, attending, q)
    total = db.scalar(select(func.count()).select_from(base.subquery())) or 0
    rows = db.scalars(
        base.order_by(RsvpResponse.created_at.desc(), RsvpResponse.id).limit(limit).offset(offset)
    ).all()
    show = _manages(db, user, event)
    return RepliesPage(
        total=total,
        items=[_reply_out(r, show) for r in rows],
        totals=rules.totals(db, event.id, inv),
    )


@router.delete(
    "/events/{event_id}/invitation/replies/{reply_id}", status_code=status.HTTP_204_NO_CONTENT
)
def delete_reply(event_id: uuid.UUID, reply_id: uuid.UUID, user: CurrentUser, db: DbSession) -> None:
    event = load_event(db, user, event_id, need="invitation.manage")
    resp = db.scalar(
        select(RsvpResponse).where(RsvpResponse.id == reply_id, RsvpResponse.event_id == event.id)
    )
    if resp is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Reply not found")
    address = resp.email
    db.delete(resp)
    db.flush()
    rules.forget_address(db, event.id, address)
    _audit(db, event, user, "invitation.reply_delete")
    db.commit()


@router.delete("/events/{event_id}/invitation/replies", status_code=status.HTTP_204_NO_CONTENT)
def delete_all_replies(event_id: uuid.UUID, user: CurrentUser, db: DbSession) -> None:
    """Wipe the guest list (names, notes, addresses) - for example once the event is over."""
    event = load_event(db, user, event_id, need="invitation.manage")
    rules.cancel_queued_mail(db, event.id)
    n = db.execute(delete(RsvpResponse).where(RsvpResponse.event_id == event.id)).rowcount
    _audit(db, event, user, "invitation.reply_delete", replies=n, all=True)
    db.commit()


CSV_COLUMNS = ("name", "answer", "guests", "note", "email", "email_status", "replied_at", "changed_at", "plus_one_names")


def replies_csv(rows: list[RsvpResponse]) -> bytes:
    """UTF-8 with a byte-order mark (so Excel reads accents and Indic scripts), CRLF, and every cell
    that starts like a formula neutralised: names and notes come from strangers."""
    out = io.StringIO(newline="")
    w = csv.writer(out, lineterminator="\r\n")
    w.writerow(CSV_COLUMNS)
    for r in rows:
        w.writerow(
            [
                neutralise(r.name),
                r.attending,
                r.guests,
                neutralise(r.note),
                neutralise(r.email),
                {"none": "", "pending": "not confirmed", "active": "confirmed"}[r.email_state],
                r.created_at.isoformat(timespec="seconds"),
                r.updated_at.isoformat(timespec="seconds"),
                neutralise("; ".join(r.companions or [])),
            ]
        )
    return b"\xef\xbb\xbf" + out.getvalue().encode("utf-8")


@router.get("/events/{event_id}/invitation/replies/export.csv")
def export_replies(event_id: uuid.UUID, user: CurrentUser, db: DbSession) -> Response:
    """The guest list as a file, built now and never stored. Needs `invitation.manage`: it carries
    the e-mail addresses guests left."""
    event = load_event(db, user, event_id, need="invitation.manage")
    rows = list(
        db.scalars(
            select(RsvpResponse)
            .where(RsvpResponse.event_id == event.id)
            .order_by(RsvpResponse.created_at, RsvpResponse.id)
        )
    )
    slug = re.sub(r"[^a-z0-9]+", "-", event.name.lower()).strip("-")[:40] or "event"
    _audit(db, event, user, "invitation.export", rows=len(rows))
    db.commit()
    return Response(
        content=replies_csv(rows),
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="{slug}-rsvp.csv"',
            "Cache-Control": "no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.post("/events/{event_id}/invitation/remind", response_model=ReminderResult)
def remind_now(event_id: uuid.UUID, user: CurrentUser, db: DbSession) -> ReminderResult:
    """Send the reminder now to every guest who said yes or maybe and confirmed an address."""
    event = load_event(db, user, event_id, need="invitation.manage")
    entitlements.require_feature(db, db.get(Organization, event.org_id), "invitations")
    enforce(db, "invite.remind", f"user:{user.id}")
    inv = db.get(Invitation, event.id)
    now = datetime.now(UTC)
    state = _remind_state(db, inv, now)
    if not state.ok or inv is None:
        code = state.reason or "nobody"
        raise HTTPException(
            status.HTTP_409_CONFLICT, {"code": code, "message": _REMIND_WORDS.get(code, code)}
        )
    content = rules.parse(inv.published)
    assert content is not None
    queued = 0
    for resp in rules.remindable(db, event.id):
        if rules.queue_reminder(db, inv, event, content, resp, now=now):
            queued += 1
    inv.last_manual_reminder_at = now
    guests_rules.log(db, event, "manual", "email", queued, 0, user.id, now)
    _audit(db, event, user, "invitation.remind", recipients=queued)
    db.commit()
    return ReminderResult(queued=queued)


_REMIND_WORDS = {
    "email_not_configured": "E-mail is not set up on this server, so nothing can be sent.",
    "not_live": "Publish the invitation first.",
    "too_soon": "A reminder was sent a moment ago. Try again later.",
    "event_over": "The event is over.",
    "nobody": "Nobody has confirmed an e-mail address with a yes or maybe reply.",
}
