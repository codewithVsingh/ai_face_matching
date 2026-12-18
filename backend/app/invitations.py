"""Phase 17: digital invitations and RSVP - the rules shared by the studio and the public endpoints.

An invitation is a small public page for an event, shown *before* any photo exists. It is deliberately
separate from the photo gallery: a different link (`/i/...` instead of `/g/...`), different access
rules, and nothing on it can open a photo other than the handful the host chose for the page itself.

* **The link is derived**, not stored: `HMAC(secret_key, "invite:<event id>:<link version>")`
  (`app.mailtokens`). The studio can show it and print its QR code at any time; "Replace link" raises
  the version, which kills every old copy at once. Nothing secret is in the database.
* **Content** (look, texts, times, schedule, photos) goes draft -> publish. Guests read only the
  published snapshot, and only while the invitation is live. The **RSVP rules** (deadline, capacity,
  guests per reply, reminders) are live columns and apply at once.
* **A reply** belongs to whoever holds its *edit token* (derived from the reply id, so it is not
  stored either). The capacity is checked while the invitation row is locked, so two guests cannot
  both take the last place.
* **E-mail** is optional and only ever used for one confirmation and one reminder. The address stays
  `pending` until the guest presses Confirm in the first mail, is deleted when they unsubscribe or
  withdraw, 48 hours after an unconfirmed request, 14 days after the event, and with the event.
"""

from __future__ import annotations

import hashlib
import hmac
import re
import time
import unicodedata
import uuid
from datetime import UTC, datetime, timedelta
from typing import Annotated, Literal
from urllib.parse import urlparse
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import HTTPException, status
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    ValidationError,
    field_validator,
    model_validator,
)
from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session

from app import mailer, mailtext, mailtokens, outbox
from app.closed import workspace_closed
from app.config import get_settings
from app.gallery_design import HeadingFont, Mode
from app.models import (
    MAX_RSVP_NAME,
    MAX_RSVP_NOTE,
    MAX_RSVPS_PER_INVITATION,
    Event,
    Invitation,
    MediaAsset,
    OutboundMessage,
    RsvpResponse,
)

Template = Literal["wedding", "celebration", "corporate", "conference"]
CoverLayout = Literal["full", "split", "minimal"]

MAX_HOSTS = 4
MAX_SCHEDULE = 12
MAX_DETAILS = 4
MAX_PHOTOS = 6
EMAIL_KEEP_AFTER_EVENT = timedelta(days=14)
PENDING_TTL = timedelta(hours=48)
CONFIRM_MIN_GAP_SECONDS = 15 * 60
MANUAL_REMINDER_GAP = timedelta(hours=12)
PASS_TTL_SECONDS = 12 * 3600
DEFAULT_EVENT_LENGTH = timedelta(hours=12)  # when the host gave no end time

# A maps *link* only (never an embedded map: nothing third-party loads on the page).
MAPS_HOSTS = {
    "maps.google.com": None,
    "www.google.com": "/maps",
    "google.com": "/maps",
    "maps.app.goo.gl": None,
    "goo.gl": "/maps",
    "maps.apple.com": None,
    "www.openstreetmap.org": None,
    "openstreetmap.org": None,
    "osm.org": None,
}

_HEX = re.compile(r"^#[0-9a-fA-F]{6}$")
_CONTROL = re.compile(r"[\x00-\x1f\x7f]")


def clean_line(value: str | None, limit: int) -> str:
    """Plain text on one line: control and format characters dropped, white space collapsed."""
    out = []
    for ch in value or "":
        cat = unicodedata.category(ch)
        if cat in ("Cc", "Cf", "Cs", "Co") and ch not in "\t\n\r":
            continue
        out.append(" " if ch in "\t\n\r" or cat in ("Zl", "Zp") else ch)
    return re.sub(r" {2,}", " ", "".join(out)).strip()[:limit]


# ---- content -------------------------------------------------------------------------------------
Line = Annotated[str, StringConstraints(strip_whitespace=True, max_length=120)]
Short = Annotated[str, StringConstraints(strip_whitespace=True, max_length=80)]
Long = Annotated[str, StringConstraints(strip_whitespace=True, max_length=1500)]


class ScheduleItem(BaseModel):
    model_config = ConfigDict(extra="forbid")
    at: datetime  # the local wall-clock time at the venue (no offset: the time zone is the invitation's)
    title: Short = Field(min_length=1)
    place: Short | None = None

    @field_validator("at")
    @classmethod
    def _local(cls, v: datetime) -> datetime:
        if v.tzinfo is not None:
            raise ValueError("Give the local time without an offset, like 2026-12-20T18:30")
        return v.replace(second=0, microsecond=0)

    @field_validator("place")
    @classmethod
    def _blank(cls, v):
        return v or None


class DetailItem(BaseModel):
    model_config = ConfigDict(extra="forbid")
    label: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=40)]
    text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=300)]


def _naive(v: datetime | None) -> datetime | None:
    if v is None:
        return None
    if v.tzinfo is not None:
        raise ValueError("Give the local time without an offset, like 2026-12-20T18:30")
    return v.replace(second=0, microsecond=0)


class InvitationContent(BaseModel):
    """Everything the host chooses for the page. Strictly validated plain data: no HTML, no CSS, no
    free URLs (the one link, the maps link, must be https on a known maps site)."""

    model_config = ConfigDict(extra="forbid")

    v: Literal[1] = 1
    template: Template = "wedding"
    accent: str | None = None
    heading_font: HeadingFont = "theme"
    mode: Mode = "theme"
    cover_layout: CoverLayout = "full"
    title: Line | None = None  # None = the event's name
    tagline: Annotated[str, StringConstraints(strip_whitespace=True, max_length=160)] | None = None
    hosts: list[Short] = Field(default_factory=list, max_length=MAX_HOSTS)
    message: Long | None = None
    starts_at: datetime | None = None
    ends_at: datetime | None = None
    timezone: str = "UTC"
    venue_name: Line | None = None
    address: Annotated[str, StringConstraints(strip_whitespace=True, max_length=300)] | None = None
    maps_url: Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)] | None = None
    schedule: list[ScheduleItem] = Field(default_factory=list, max_length=MAX_SCHEDULE)
    details: list[DetailItem] = Field(default_factory=list, max_length=MAX_DETAILS)
    contact_line: Annotated[str, StringConstraints(strip_whitespace=True, max_length=160)] | None = None
    cover_asset_id: uuid.UUID | None = None
    photo_ids: list[uuid.UUID] = Field(default_factory=list, max_length=MAX_PHOTOS)

    _local = field_validator("starts_at", "ends_at")(_naive)

    @field_validator("title", "tagline", "message", "venue_name", "address", "contact_line")
    @classmethod
    def _tidy_text(cls, v):
        # multi-line only where it makes sense; everything else is one clean line
        return v or None

    @field_validator("hosts")
    @classmethod
    def _hosts(cls, v):
        return [h for h in (clean_line(x, 80) for x in v) if h]

    @field_validator("accent")
    @classmethod
    def _accent(cls, v):
        if v in (None, ""):
            return None
        if not _HEX.match(v):
            raise ValueError("Use a colour like #7a4b2a")
        return v.lower()

    @field_validator("timezone")
    @classmethod
    def _zone(cls, v: str) -> str:
        try:
            ZoneInfo(v)
        except (ZoneInfoNotFoundError, ValueError, OSError):
            raise ValueError("Unknown time zone (use a name like Asia/Kolkata)") from None
        return v

    @field_validator("maps_url")
    @classmethod
    def _maps(cls, v):
        if not v:
            return None
        u = urlparse(v)
        host = (u.hostname or "").lower()
        if u.scheme != "https" or host not in MAPS_HOSTS or u.username or u.password or u.port:
            raise ValueError("Use an https link from Google Maps, Apple Maps or OpenStreetMap")
        needed = MAPS_HOSTS[host]
        if needed and not u.path.startswith(needed):
            raise ValueError("That looks like a link to something other than a map")
        return v

    @field_validator("photo_ids")
    @classmethod
    def _photos(cls, v):
        return list(dict.fromkeys(v))

    @model_validator(mode="after")
    def _order(self):
        if self.starts_at and self.ends_at and self.ends_at < self.starts_at:
            raise ValueError("The end cannot be before the start")
        return self


def parse(raw: dict | None) -> InvitationContent | None:
    """A stored snapshot, or None when it does not validate (the public page then answers 404 rather
    than failing)."""
    if not raw:
        return None
    try:
        return InvitationContent.model_validate(raw)
    except ValidationError:
        return None


def dump(content: InvitationContent) -> dict:
    return content.model_dump(mode="json")


def zone(content: InvitationContent) -> ZoneInfo:
    return ZoneInfo(content.timezone)


def starts_utc(content: InvitationContent) -> datetime | None:
    return (
        content.starts_at.replace(tzinfo=zone(content)).astimezone(UTC)
        if content.starts_at
        else None
    )


def ends_utc(content: InvitationContent) -> datetime | None:
    """When the event is over: the end time if given, otherwise twelve hours after the start."""
    if content.ends_at:
        return content.ends_at.replace(tzinfo=zone(content)).astimezone(UTC)
    s = starts_utc(content)
    return s + DEFAULT_EVENT_LENGTH if s else None


def valid_photo_ids(db: Session, event_id: uuid.UUID, ids: list[uuid.UUID]) -> set[uuid.UUID]:
    """Of these, the ids that are ready, not-trashed photos of this event."""
    if not ids:
        return set()
    return set(
        db.scalars(
            select(MediaAsset.id).where(
                MediaAsset.event_id == event_id,
                MediaAsset.id.in_(ids),
                MediaAsset.status == "ready",
                MediaAsset.deleted_at.is_(None),
            )
        )
    )


def check_references(db: Session, event_id: uuid.UUID, content: InvitationContent) -> str | None:
    """A message if the content points at a photo that is not a ready photo of this event."""
    wanted = list(content.photo_ids)
    if content.cover_asset_id:
        wanted.append(content.cover_asset_id)
    if wanted and valid_photo_ids(db, event_id, wanted) != set(wanted):
        return "The invitation photos must be ready photos of this event"
    return None


def publish_problem(content: InvitationContent) -> str | None:
    if content.starts_at is None:
        return "Give the date and time before publishing"
    return None


# ---- the link and the password gate ---------------------------------------------------------------
def link_token(inv: Invitation) -> str:
    return mailtokens.sign("invite", inv.event_id, str(inv.link_version))


def link_path(inv: Invitation) -> str:
    return f"/i/{link_token(inv)}"


def resolve(db: Session, token: str) -> tuple[Invitation, Event] | None:
    """The invitation this link opens, or None. Unknown, forged, replaced (old version), not live,
    event archived or deleted: all the same `None`, so nothing can be told apart from outside."""
    event_id = mailtokens.peek(token)
    inv = db.get(Invitation, event_id) if event_id else None
    if inv is None or mailtokens.verify("invite", token, str(inv.link_version)) is None:
        return None
    event = db.get(Event, inv.event_id)
    if event is None or event.state != "active" or not inv.live or not inv.published:
        return None
    if workspace_closed(db, event.org_id):
        return None
    return inv, event


def _pass_key(inv: Invitation) -> str:
    seed = hashlib.sha256((inv.password_hash or "").encode()).hexdigest()[:16]
    return f"invite_pass:{inv.event_id}:{inv.link_version}:{seed}"


def _pass_mac(inv: Invitation, exp: int) -> str:
    key = get_settings().secret_key.encode()
    return hmac.new(key, f"{_pass_key(inv)}:{exp}".encode(), hashlib.sha256).hexdigest()[:40]


def make_pass(inv: Invitation, *, now: float | None = None) -> str:
    exp = int((now if now is not None else time.time()) + PASS_TTL_SECONDS)
    return f"{exp}.{_pass_mac(inv, exp)}"


def pass_ok(inv: Invitation, value: str | None, *, now: float | None = None) -> bool:
    """No password set = open. Otherwise the signed pass from `/unlock` is needed; changing or
    clearing the password, or replacing the link, invalidates every pass at once."""
    if inv.password_hash is None:
        return True
    try:
        exp_s, mac = (value or "").split(".", 1)
        exp = int(exp_s)
    except ValueError:
        return False
    if exp < (now if now is not None else time.time()):
        return False
    return hmac.compare_digest(mac, _pass_mac(inv, exp))


# ---- RSVP ------------------------------------------------------------------------------------------
def refuse(code: str, message: str, http: int = status.HTTP_409_CONFLICT, **more) -> HTTPException:
    return HTTPException(http, {"code": code, "message": message, **more})


def edit_token(resp: RsvpResponse) -> str:
    return mailtokens.sign("rsvp", resp.id, str(resp.event_id))


def load_reply(db: Session, event_id: uuid.UUID, token: str, *, lock: bool = False):
    """The reply this edit token belongs to, if it belongs to THIS invitation, else None."""
    rid = mailtokens.verify("rsvp", token, str(event_id)) if token else None
    if rid is None:
        return None
    q = select(RsvpResponse).where(RsvpResponse.id == rid, RsvpResponse.event_id == event_id)
    return db.scalar(q.with_for_update() if lock else q)


def yes_guests(db: Session, event_id: uuid.UUID, *, skip: uuid.UUID | None = None) -> int:
    q = select(func.coalesce(func.sum(RsvpResponse.guests), 0)).where(
        RsvpResponse.event_id == event_id, RsvpResponse.attending == "yes"
    )
    if skip is not None:
        q = q.where(RsvpResponse.id != skip)
    return int(db.scalar(q) or 0)


def totals(db: Session, event_id: uuid.UUID, inv: Invitation) -> dict:
    rows = dict(
        db.execute(
            select(RsvpResponse.attending, func.count()).where(RsvpResponse.event_id == event_id)
            .group_by(RsvpResponse.attending)
        ).all()
    )
    sums = dict(
        db.execute(
            select(RsvpResponse.attending, func.coalesce(func.sum(RsvpResponse.guests), 0))
            .where(RsvpResponse.event_id == event_id)
            .group_by(RsvpResponse.attending)
        ).all()
    )
    taken = int(sums.get("yes", 0))
    cap = inv.capacity_total
    return {
        "replies": sum(rows.values()),
        "yes": int(rows.get("yes", 0)),
        "yes_guests": taken,
        "maybe": int(rows.get("maybe", 0)),
        "maybe_guests": int(sums.get("maybe", 0)),
        "no": int(rows.get("no", 0)),
        "capacity": cap,
        "capacity_left": None if cap is None else max(cap - taken, 0),
    }


def totals_empty() -> dict:
    return {
        "replies": 0,
        "yes": 0,
        "yes_guests": 0,
        "maybe": 0,
        "maybe_guests": 0,
        "no": 0,
        "capacity": None,
        "capacity_left": None,
    }


def rsvp_status(
    inv: Invitation, content: InvitationContent | None, now: datetime, taken: int
) -> tuple[bool, str | None]:
    """(open, reason). The reason is stable text for the portal: disabled | deadline_passed |
    event_over | full."""
    if not inv.rsvp_enabled:
        return False, "disabled"
    if inv.rsvp_deadline_at is not None and now >= inv.rsvp_deadline_at:
        return False, "deadline_passed"
    over = ends_utc(content) if content else None
    if over is not None and now >= over:
        return False, "event_over"
    if inv.capacity_total is not None and taken >= inv.capacity_total:
        return False, "full"
    return True, None


def lock_invitation(db: Session, event_id: uuid.UUID) -> Invitation:
    inv = db.scalar(select(Invitation).where(Invitation.event_id == event_id).with_for_update())
    if inv is None:  # deleted between resolve() and here
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not found")
    return inv


def check_can_reply(
    db: Session,
    inv: Invitation,
    content: InvitationContent | None,
    *,
    attending: str,
    guests: int,
    now: datetime,
    skip: uuid.UUID | None = None,
    max_guests: int | None = None,
) -> None:
    """Refuse (with a code the portal can explain) a reply the rules do not allow. Call it with the
    invitation row locked."""
    if not inv.rsvp_enabled:
        raise refuse("rsvp_closed", "Replies are closed for this invitation.")
    if inv.rsvp_deadline_at is not None and now >= inv.rsvp_deadline_at:
        raise refuse("deadline_passed", "The reply deadline has passed.")
    over = ends_utc(content) if content else None
    if over is not None and now >= over:
        raise refuse("rsvp_closed", "This event is over.")
    if attending == "no":
        return
    limit = inv.max_guests_per_reply if max_guests is None else max_guests  # a guest-list entry has its own
    if guests > limit:
        raise refuse(
            "too_many_guests",
            f"At most {limit} people per reply.",
            http=status.HTTP_422_UNPROCESSABLE_CONTENT,
            max=limit,
        )
    if attending == "yes" and inv.capacity_total is not None:
        left = max(inv.capacity_total - yes_guests(db, inv.event_id, skip=skip), 0)
        if guests > left:
            raise refuse(
                "full",
                "There is no room for that many." if left else "The invitation is full.",
                left=left,
            )


def count_replies(db: Session, event_id: uuid.UUID) -> int:
    return int(
        db.scalar(
            select(func.count()).select_from(RsvpResponse).where(RsvpResponse.event_id == event_id)
        )
        or 0
    )


def check_room_for_new(db: Session, event_id: uuid.UUID) -> None:
    if count_replies(db, event_id) >= MAX_RSVPS_PER_INVITATION:
        raise refuse(
            "rsvp_closed", "This invitation has received the most replies it can take."
        )


# ---- e-mail ------------------------------------------------------------------------------------------
ANSWER_WORDS = {"yes": "Yes, I will come", "maybe": "Maybe", "no": "No, I cannot come"}


def when_text(content: InvitationContent) -> str:
    """"Saturday 20 December 2026, 18:30 (Asia/Kolkata)" - the wall-clock time at the venue."""
    s = content.starts_at
    if s is None:
        return ""
    return f"{s.strftime('%A')} {s.day} {s.strftime('%B %Y, %H:%M')} ({content.timezone})"


def where_text(content: InvitationContent) -> str:
    return ", ".join(x for x in (content.venue_name, content.address) if x)


def unsubscribe_page_url(resp_id: uuid.UUID) -> str:
    return mailer.absolute_url(f"/i/mail/unsubscribe?t={mailtokens.sign('rsvp_unsub', resp_id)}")


def unsubscribe_post_url(resp_id: uuid.UUID) -> str:
    return mailer.absolute_url(
        f"/api/invite/mail/one-click?t={mailtokens.sign('rsvp_unsub', resp_id)}"
    )


def confirm_url(resp_id: uuid.UUID) -> str:
    return mailer.absolute_url(f"/i/mail/confirm?t={mailtokens.sign('rsvp_confirm', resp_id)}")


def invitation_url(inv: Invitation, resp: RsvpResponse | None = None) -> str:
    base = mailer.absolute_url(link_path(inv))
    return f"{base}?e={edit_token(resp)}" if resp is not None else base


def title_of(event: Event, content: InvitationContent) -> str:
    return content.title or event.name


def ask_to_confirm(
    db: Session,
    inv: Invitation,
    event: Event,
    content: InvitationContent,
    resp: RsvpResponse,
    address: str,
    *,
    now: datetime,
) -> None:
    """Start (or repeat) the double opt-in for this reply. The caller answers the guest the same way
    whatever happens here, so addresses cannot be probed."""
    if resp.email == address and resp.email_state in ("pending", "active"):
        return
    old = resp.email
    resp.email, resp.email_state = address, "pending"
    resp.email_requested_at, resp.confirmed_at, resp.reminded_at = now, None, None
    db.flush()
    forget_address(db, event.id, old)  # a mail still queued for the address they replaced must not go out
    subject, body = mailtext.rsvp_confirm(
        title_of(event, content),
        when_text(content),
        ANSWER_WORDS[resp.attending],
        resp.guests,
        invitation_url(inv, resp),
        confirm_url(resp.id),
        unsubscribe_page_url(resp.id),
    )
    outbox.enqueue(
        db,
        kind="invitation.confirm",
        to_email=address,
        subject=subject,
        body=body,
        org_id=event.org_id,
        event_id=event.id,
        unsubscribe_url=unsubscribe_post_url(resp.id),
        min_gap_seconds=CONFIRM_MIN_GAP_SECONDS,
        now=now,
    )


_QUEUED_KINDS = ("invitation.confirm", "invitation.reminder")


def cancel_queued_mail(db: Session, event_id: uuid.UUID, address: str | None = None) -> None:
    """Take back mails of this invitation that are still waiting (an address that was withdrawn,
    replaced or deleted must not be written to afterwards)."""
    q = delete(OutboundMessage).where(
        OutboundMessage.event_id == event_id,
        OutboundMessage.kind.in_(_QUEUED_KINDS),
        OutboundMessage.state == "queued",
    )
    db.execute(q.where(OutboundMessage.to_email == address) if address else q)


def forget_address(db: Session, event_id: uuid.UUID, address: str | None) -> None:
    """Call after the row that held `address` was changed or deleted and flushed: cancels queued mail
    unless another reply of this invitation still uses the same address."""
    if not address:
        return
    still_used = db.scalar(
        select(RsvpResponse.id)
        .where(RsvpResponse.event_id == event_id, func.lower(RsvpResponse.email) == address.lower())
        .limit(1)
    )
    if still_used is None:
        cancel_queued_mail(db, event_id, address)


def drop_email(db: Session, resp: RsvpResponse) -> None:
    address = resp.email
    resp.email, resp.email_state = None, "none"
    resp.email_requested_at = resp.confirmed_at = None
    db.flush()
    forget_address(db, resp.event_id, address)


def confirm_email(db: Session, resp_id: uuid.UUID, *, now: datetime | None = None):
    """Switch the confirmation + reminder on. None = the link is no good (unknown, too old, the
    reply withdrawn, the event archived or the invitation not live)."""
    now = now or datetime.now(UTC)
    resp = db.scalar(select(RsvpResponse).where(RsvpResponse.id == resp_id).with_for_update())
    if resp is None or resp.email is None:
        return None
    inv = db.get(Invitation, resp.event_id)
    event = db.get(Event, resp.event_id)
    if inv is None or event is None or event.state != "active" or not inv.live:
        return None
    if resp.email_state == "pending":
        if resp.email_requested_at is None or resp.email_requested_at < now - PENDING_TTL:
            drop_email(db, resp)
            return None
        resp.email_state, resp.confirmed_at = "active", now
    content = parse(inv.published)
    return (resp, event, content) if content else None


def reminder_for(
    inv: Invitation, event: Event, content: InvitationContent, resp: RsvpResponse
) -> tuple[str, str]:
    return mailtext.rsvp_reminder(
        title_of(event, content),
        when_text(content),
        where_text(content),
        invitation_url(inv, resp),
        unsubscribe_page_url(resp.id),
    )


def queue_reminder(
    db: Session,
    inv: Invitation,
    event: Event,
    content: InvitationContent,
    resp: RsvpResponse,
    *,
    now: datetime,
) -> bool:
    subject, body = reminder_for(inv, event, content, resp)
    result = outbox.enqueue(
        db,
        kind="invitation.reminder",
        to_email=resp.email or "",
        subject=subject,
        body=body,
        org_id=event.org_id,
        event_id=event.id,
        unsubscribe_url=unsubscribe_post_url(resp.id),
        dedupe_key=f"rsvp-remind:{resp.id}",
        now=now,
    )
    if result in ("queued", "duplicate"):
        resp.reminded_at = now
        return True
    return False


def remindable(db: Session, event_id: uuid.UUID) -> list[RsvpResponse]:
    return list(
        db.scalars(
            select(RsvpResponse).where(
                RsvpResponse.event_id == event_id,
                RsvpResponse.email_state == "active",
                RsvpResponse.attending.in_(("yes", "maybe")),
            )
        )
    )


def manual_reminder_problem(inv: Invitation, now: datetime) -> str | None:
    if not mailer.configured():
        return "email_not_configured"
    if inv.last_manual_reminder_at and now - inv.last_manual_reminder_at < MANUAL_REMINDER_GAP:
        return "too_soon"
    return None


# ---- calendar ------------------------------------------------------------------------------------------
def _esc(value: str) -> str:
    return (
        value.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,")
        .replace("\r\n", "\\n").replace("\n", "\\n").replace("\r", "\\n")
    )


def _fold(line: str) -> list[str]:
    """RFC 5545: lines are at most 75 octets; continuation lines start with one space."""
    raw = line.encode("utf-8")
    if len(raw) <= 75:
        return [line]
    out, cur, size = [], "", 0
    for ch in line:
        n = len(ch.encode("utf-8"))
        if size + n > (75 if not out else 74):
            out.append(cur)
            cur, size = ch, n
        else:
            cur, size = cur + ch, size + n
    out.append(cur)
    return [out[0], *[" " + x for x in out[1:]]]


def calendar_file(event: Event, content: InvitationContent, *, now: datetime | None = None) -> bytes:
    """An .ics for the event. No guest data and no secret in it: just the title, time and place."""
    start, end = starts_utc(content), ends_utc(content)
    assert start is not None and end is not None
    now = now or datetime.now(UTC)
    fmt = "%Y%m%dT%H%M%SZ"
    props = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//EventLens//Invitation//EN",
        "CALSCALE:GREGORIAN",
        "METHOD:PUBLISH",
        "BEGIN:VEVENT",
        f"UID:invitation-{event.id}@eventlens",
        f"DTSTAMP:{now.astimezone(UTC).strftime(fmt)}",
        f"DTSTART:{start.strftime(fmt)}",
        f"DTEND:{end.strftime(fmt)}",
        f"SUMMARY:{_esc(clean_line(title_of(event, content), 120))}",
    ]
    where = where_text(content)
    if where:
        props.append(f"LOCATION:{_esc(clean_line(where, 400))}")
    if content.tagline:
        props.append(f"DESCRIPTION:{_esc(clean_line(content.tagline, 160))}")
    props += ["END:VEVENT", "END:VCALENDAR"]
    return ("\r\n".join(x for p in props for x in _fold(p)) + "\r\n").encode("utf-8")


# ---- the worker's pass ---------------------------------------------------------------------------------
def sweep(db: Session, *, now: datetime | None = None) -> dict[str, int]:
    """Send the automatic reminders that are due and delete addresses that must not be kept:
    unconfirmed after 48 hours, all of them 14 days after the event, and when the event is archived.
    Sending needs a mail server; deleting never does."""
    now = now or datetime.now(UTC)
    queued = purged = 0
    rows = db.execute(
        select(Invitation, Event).join(Event, Event.id == Invitation.event_id)
    ).all()
    from app.models import InvitationGuest, InvitationReminderLog
    for inv, event in rows:
        content = parse(inv.published) or parse(inv.draft)
        gone = event.state != "active"
        end = ends_utc(content) if content else None
        if gone or (end is not None and now > end + EMAIL_KEEP_AFTER_EVENT):
            purged += _drop_all(db, inv.event_id)
            # the host's guest list keeps names, not addresses or numbers, once the event is over
            db.execute(
                update(InvitationGuest)
                .where(InvitationGuest.event_id == inv.event_id, (InvitationGuest.email.is_not(None)) | (InvitationGuest.phone.is_not(None)))
                .values(email=None, phone=None)
            )
            continue
        purged += _drop_stale_pending(db, inv.event_id, now)
        if not (mailer.configured() and inv.live and content and inv.published):
            continue
        published = parse(inv.published)
        start = starts_utc(published) if published else None
        if (
            published is None
            or start is None
            or inv.remind_days_before is None
            or now >= start
            or now < start - timedelta(days=inv.remind_days_before)
        ):
            continue
        sent_here = 0
        for resp in remindable(db, inv.event_id):
            if resp.reminded_at is None and queue_reminder(db, inv, event, published, resp, now=now):
                queued += 1
                sent_here += 1
        if sent_here:
            db.add(InvitationReminderLog(org_id=event.org_id, event_id=event.id, kind="auto", channel="email", sent=sent_here, skipped=0, at=now))
    db.commit()
    return {"queued": queued, "purged": purged}


def _drop_all(db: Session, event_id: uuid.UUID) -> int:
    cancel_queued_mail(db, event_id)
    return db.execute(
        update(RsvpResponse)
        .where(RsvpResponse.event_id == event_id, RsvpResponse.email_state != "none")
        .values(email=None, email_state="none", email_requested_at=None, confirmed_at=None)
    ).rowcount


def _drop_stale_pending(db: Session, event_id: uuid.UUID, now: datetime) -> int:
    return db.execute(
        update(RsvpResponse)
        .where(
            RsvpResponse.event_id == event_id,
            RsvpResponse.email_state == "pending",
            RsvpResponse.email_requested_at < now - PENDING_TTL,
        )
        .values(email=None, email_state="none", email_requested_at=None, confirmed_at=None)
    ).rowcount


__all__ = [
    "ANSWER_WORDS",
    "MAX_RSVP_NAME",
    "MAX_RSVP_NOTE",
    "InvitationContent",
    "calendar_file",
    "clean_line",
    "dump",
    "link_path",
    "parse",
    "resolve",
    "sweep",
]
