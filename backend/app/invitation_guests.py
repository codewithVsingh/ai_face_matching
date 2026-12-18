"""22.7: the host's guest list for an invitation (P17-2, P17-4, P17-10, P223-3).

A guest-list entry has a *personal link*: the invitation's own link plus `?g=<signature>`. The
signature is an HMAC of the entry and the invitation's link version, so nothing is stored, "Replace
link" ends every personal link at once, and a link cannot be turned into another guest's. A reply made
through it belongs to that entry (one reply per entry), may bring the plus-ones the host allowed, and
shows the guest's own name. Everything the host sent is logged (kind, channel, how many, by whom).

Messages go through the outbox like every other message: an unconfigured channel says so, a person who
asked to stop is not written to, SMS and WhatsApp count against the plan's monthly allowance."""

from __future__ import annotations

import csv
import io
import re
import uuid
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app import invitations as rules
from app import mailer, mailtext, mailtokens, outbox
from app.messaging import addresses
from app.models import Event, Invitation, InvitationGuest, InvitationReminderLog, RsvpResponse

MAX_GUESTS = 500
MAX_PLUS_ONES = 5
MAX_COMPANION_NAME = 80
SAME_AGAIN_AFTER = 12 * 3600


# ---- the personal link ----------------------------------------------------------------------
def personal_token(inv: Invitation, g: InvitationGuest) -> str:
    return mailtokens.sign("invite_guest", g.id, str(inv.link_version))


def personal_url(inv: Invitation, g: InvitationGuest) -> str:
    return f"{mailer.absolute_url(rules.link_path(inv))}?g={personal_token(inv, g)}"


def guest_from(db: Session, inv: Invitation, token: str | None, *, lock: bool = False) -> InvitationGuest | None:
    """The list entry a personal-link signature belongs to, on THIS invitation, else None."""
    gid = mailtokens.verify("invite_guest", token, str(inv.link_version)) if token else None
    if gid is None:
        return None
    q = select(InvitationGuest).where(InvitationGuest.id == gid, InvitationGuest.event_id == inv.event_id)
    return db.scalar(q.with_for_update() if lock else q)


def reply_of(db: Session, g: InvitationGuest) -> RsvpResponse | None:
    return db.scalar(select(RsvpResponse).where(RsvpResponse.guest_id == g.id))


def allowed_people(g: InvitationGuest) -> int:
    """The person and the plus-ones the host allowed."""
    return 1 + g.plus_ones


def clean_companions(names: list[str] | None, guests: int, attending: str) -> list[str]:
    """Names of the plus-ones: only for a "yes" or "maybe", at most `guests - 1`, plain one-line text."""
    if attending == "no" or not names:
        return []
    out = []
    for n in names:
        n = rules.clean_line(n, MAX_COMPANION_NAME)
        if n:
            out.append(n)
    return out[: max(guests - 1, 0)]


# ---- adding people ----------------------------------------------------------------------------
def _email(raw: str | None) -> str | None:
    return mailer.valid_address(raw) if (raw or "").strip() else None


def _phone(raw: str | None) -> str | None:
    return addresses.normalize_phone(raw) if (raw or "").strip() else None


def add(db: Session, inv: Invitation, event: Event, *, name: str, email: str | None, phone: str | None, plus_ones: int) -> InvitationGuest:
    name = rules.clean_line(name, 100)
    if not name:
        raise ValueError("Give the guest's name")
    if not 0 <= plus_ones <= MAX_PLUS_ONES:
        raise ValueError(f"Plus-ones are 0 to {MAX_PLUS_ONES}")
    e, p = _email(email), _phone(phone)
    if (email or "").strip() and e is None:
        raise ValueError("That e-mail address is not valid")
    if (phone or "").strip() and p is None:
        raise ValueError("That mobile number is not valid")
    g = InvitationGuest(org_id=event.org_id, event_id=event.id, name=name, email=e, phone=p, plus_ones=plus_ones, created_at=datetime.now(UTC))  # own time, so the list keeps the order it was typed in
    db.add(g)
    db.flush()
    return g


def parse_list(text: str) -> tuple[list[dict], list[str]]:
    """Pasted lines: `name, e-mail, mobile, plus-ones` (e-mail, mobile and plus-ones optional, a header
    line is skipped). Returns the rows and one message for every line that cannot be used."""
    rows, problems = [], []
    reader = csv.reader(io.StringIO(text.strip()), skipinitialspace=True)
    for n, cols in enumerate(reader, 1):
        cols = [c.strip() for c in cols]
        if not any(cols):
            continue
        if n == 1 and cols[0].lower() in ("name", "guest", "guest name"):
            continue
        name = cols[0]
        email = next((c for c in cols[1:] if "@" in c), None)
        phone = next((c for c in cols[1:] if c and "@" not in c and re.fullmatch(r"[+\d][\d\s()-]{6,}", c)), None)
        plus = next((int(c) for c in cols[1:] if re.fullmatch(r"\d", c)), 0)
        odd = [c for c in cols[1:] if c and c != email and c != phone and not re.fullmatch(r"\d", c)]
        if odd:
            problems.append(f"Line {n}: could not read \u201c{odd[0][:40]}\u201d as an e-mail, a mobile number or plus-ones")
            continue
        if not name or len(rows) >= MAX_GUESTS:
            problems.append(f"Line {n}: " + ("no name" if not name else f"at most {MAX_GUESTS} guests"))
            continue
        rows.append({"name": name, "email": email, "phone": phone, "plus_ones": plus, "line": n})
    return rows, problems


# ---- sending ----------------------------------------------------------------------------------
def log(db: Session, event: Event, kind: str, channel: str, sent: int, skipped: int, by_user: uuid.UUID | None, now: datetime | None = None) -> None:
    if sent or skipped:
        db.add(InvitationReminderLog(org_id=event.org_id, event_id=event.id, kind=kind, channel=channel, sent=sent, skipped=skipped, by_user=by_user, at=now or datetime.now(UTC)))


def send_one(db: Session, inv: Invitation, event: Event, content: rules.InvitationContent, g: InvitationGuest, channel: str, *, reminder: bool, now: datetime | None = None) -> str:
    """Queue one message with the guest's personal link. Returns the outbox's answer. Caller commits."""
    now = now or datetime.now(UTC)
    title, when, where = rules.title_of(event, content), rules.when_text(content), rules.where_text(content)
    link = personal_url(inv, g)
    stop = mailer.absolute_url(f"/stop-messages#token={mailtokens.sign('stop', g.id)}")
    kind = "invitation.guest_reminder" if reminder else "invitation.guest_invite"
    common = {"kind": kind, "org_id": event.org_id, "event_id": event.id, "min_gap_seconds": SAME_AGAIN_AFTER, "now": now}
    if channel == "email":
        if not g.email:
            return "no_address"
        subject, body = mailtext.guest_invitation(g.name, title, when, where, link, reminder=reminder)
        return outbox.enqueue(db, to_email=g.email, subject=subject, body=body + mailtext.stop_line(stop), **common)
    if not g.phone:
        return "no_address"
    text = mailtext.guest_invitation_short(title, when, link, reminder=reminder)
    if channel == "sms" and not g.email:
        text += f" Stop: {stop}"
    return outbox.enqueue(
        db, channel=channel, to_phone=g.phone, body=text,
        purpose="invitation_reminder" if reminder else "invitation_invite",
        params={"name": g.name, "title": title, "when": when, "link": link, "stop": stop}, **common,
    )


def send_many(
    db: Session, inv: Invitation, event: Event, content: rules.InvitationContent, guests: list[InvitationGuest],
    channel: str, *, reminder: bool, by_user: uuid.UUID | None, now: datetime | None = None,
) -> dict[str, int]:
    """Send to each guest; count what was queued and why the rest were not. Caller commits."""
    now = now or datetime.now(UTC)
    counts: dict[str, int] = {}
    for g in guests:
        result = send_one(db, inv, event, content, g, channel, reminder=reminder, now=now)
        counts[result] = counts.get(result, 0) + 1
        if result == "queued":
            g.last_sent_at = now
            if not reminder and g.invited_at is None:
                g.invited_at, g.invited_via = now, channel
    sent = counts.get("queued", 0)
    log(db, event, "reminder" if reminder else "invite", channel, sent, len(guests) - sent, by_user, now)
    return counts
