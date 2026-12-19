"""Consent-based lead capture (Phase 18).

An event's host may show guests a card: "stay in touch with {host} (and, if the host says so, a named
sponsor)". Nothing about it is a gate - entering, searching and downloading never depend on it - and
nothing about it is linked to what a guest looked at: a lead has no guest-session id, no search, no
photo and no face data, so it cannot be joined to any of those.

* The guest sees the exact wording (`notice_text`), ticks an unticked box and gives an address. The
  wording that was shown is stored with the lead.
* With mail set up the address is verified by double opt-in (a button on a page, not a link that does
  something when opened, so mail scanners cannot confirm). Without mail the lead is stored as
  `unverified` and the host sees it labelled that way.
* Retention: unconfirmed addresses are deleted after 48 hours; everything is deleted 90 days after the
  event (or 90 days after it was given when the event has no date), when the event is archived and
  with the event. A guest can withdraw at any time from the mail, which deletes the row.
* This phase transmits nothing to a sponsor or any third party. Export is the host's own act."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, time, timedelta

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app import mailer, mailtext, mailtokens, outbox
from app.models import (
    MAX_LEAD_NAME,
    MAX_LEADS_PER_EVENT,
    Event,
    EventSponsor,
    Lead,
    LeadCapture,
    Organization,
    OutboundMessage,
)

KEEP_AFTER_EVENT = timedelta(days=90)
PENDING_TTL = timedelta(hours=48)
CONFIRM_MIN_GAP_SECONDS = 15 * 60
QUEUED_KINDS = ("lead.confirm",)


def clean_line(value: str | None, limit: int = MAX_LEAD_NAME) -> str:
    """One line of plain text: whitespace collapsed, control characters removed, shortened."""
    text = "".join(" " if ch.isspace() else ch for ch in (value or "") if ch.isspace() or (ch >= " " and ch != "\x7f"))
    return " ".join(text.split())[:limit]


def get_or_create(db: Session, event: Event) -> LeadCapture:
    row = db.get(LeadCapture, event.id)
    if row is None:
        row = LeadCapture(event_id=event.id, org_id=event.org_id)
        db.add(row)
        db.flush()
        db.refresh(row)
    return row


def recipient_name(db: Session, event: Event, cfg: LeadCapture) -> str:
    if cfg.recipient_label:
        return cfg.recipient_label
    org = db.get(Organization, event.org_id)
    return org.name if org is not None else "the host"


def sponsor_name(db: Session, event: Event, cfg: LeadCapture) -> str | None:
    if cfg.share_with_sponsor_id is None:
        return None
    sp = db.get(EventSponsor, cfg.share_with_sponsor_id)
    return sp.name if sp is not None and sp.event_id == event.id else None


def notice_text(db: Session, event: Event, cfg: LeadCapture) -> str:
    """The sentence the guest ticks. Built from the host's settings so it always names who receives
    the details and why; it changes (and `notice_version` rises) whenever those settings change."""
    who = recipient_name(db, event, cfg)
    sponsor = sponsor_name(db, event, cfg)
    both = f"{who} and {sponsor}" if sponsor else who
    what = cfg.purpose.strip().rstrip(".") if cfg.purpose.strip() else ""
    about = f" about {what}" if what else ""
    return (
        f"I agree that {both} may contact me at the e-mail address I give here{about}. "
        "My details are kept for at most 90 days after the event and I can withdraw them at any time. "
        "They are not linked to the photos I looked at or searched for."
    )


def gate_notice_text(db: Session, event: Event, cfg: LeadCapture) -> str:
    """Phase 27, gate on: what the guest agrees to in order to OPEN the gallery. This is not a marketing
    consent: being contacted is a separate, unticked box (`notice_text`) the guest may leave empty."""
    who = recipient_name(db, event, cfg)
    return (
        f"I give my name and e-mail address to open this gallery. {who} keeps them for at most 90 days "
        "after the event and I can withdraw them at any time. They are not linked to the photos I looked "
        "at or searched for."
    )


def gate_pending(db: Session, session, grant, event: Event) -> bool:
    """True while this visit must still give its details before the gallery opens. A staff preview and a
    proofing client's own link are never asked."""
    if session.lead_gate_passed_at is not None or grant.preview:
        return False
    cfg = db.get(LeadCapture, event.id)
    if cfg is None or not (cfg.enabled and cfg.gate):
        return False
    from app.models import (
        ProofClient,  # local: models import is heavy at module load for mail-only paths
    )

    return db.scalar(select(ProofClient.id).where(ProofClient.grant_id == grant.id).limit(1)) is None


def notice_fingerprint(cfg: LeadCapture) -> tuple:
    """Everything the guest agrees to. If any of it changes, the version rises."""
    return (
        cfg.purpose.strip(),
        cfg.recipient_label.strip(),
        cfg.share_with_sponsor_id,
        bool(cfg.ask_name),
        bool(cfg.ask_company),
        bool(cfg.gate),
    )


# ---- the double opt-in ------------------------------------------------------------------------------------
def confirm_url(lead_id: uuid.UUID) -> str:
    return mailer.absolute_url(f"/l/mail/confirm?t={mailtokens.sign('lead_confirm', lead_id)}")


def withdraw_page_url(lead_id: uuid.UUID) -> str:
    return mailer.absolute_url(f"/l/mail/withdraw?t={mailtokens.sign('lead_unsub', lead_id)}")


def withdraw_post_url(lead_id: uuid.UUID) -> str:
    return mailer.absolute_url(f"/api/lead/mail/one-click?t={mailtokens.sign('lead_unsub', lead_id)}")


def ask_to_confirm(db: Session, event: Event, cfg: LeadCapture, lead: Lead, *, now: datetime) -> str:
    """Queue the confirmation mail. Returns the outbox result (`queued`, `not_configured`, ...)."""
    subject, body = mailtext.lead_confirm(
        event.name,
        recipient_name(db, event, cfg),
        sponsor_name(db, event, cfg),
        lead.notice_text,
        confirm_url(lead.id),
        withdraw_page_url(lead.id),
    )
    return outbox.enqueue(
        db,
        kind="lead.confirm",
        to_email=lead.email,
        subject=subject,
        body=body,
        org_id=event.org_id,
        event_id=event.id,
        unsubscribe_url=withdraw_post_url(lead.id),
        min_gap_seconds=CONFIRM_MIN_GAP_SECONDS,
        now=now,
    )


def cancel_queued_mail(db: Session, event_id: uuid.UUID, address: str | None = None) -> None:
    q = delete(OutboundMessage).where(
        OutboundMessage.event_id == event_id,
        OutboundMessage.kind.in_(QUEUED_KINDS),
        OutboundMessage.state == "queued",
    )
    db.execute(q.where(OutboundMessage.to_email == address.lower()) if address else q)


def confirm(db: Session, lead_id: uuid.UUID, *, now: datetime | None = None):
    """Switch a lead to confirmed. None = the link is no good (unknown, withdrawn, too old, the
    event archived or the card switched off)."""
    now = now or datetime.now(UTC)
    lead = db.scalar(select(Lead).where(Lead.id == lead_id).with_for_update())
    if lead is None:
        return None
    event = db.get(Event, lead.event_id)
    cfg = db.get(LeadCapture, lead.event_id)
    if event is None or event.state != "active" or cfg is None:
        return None
    if lead.state == "pending":
        if lead.created_at < now - PENDING_TTL:
            db.delete(lead)
            return None
        lead.state, lead.confirmed_at = "confirmed", now
    return lead, event, cfg


def withdraw(db: Session, lead_id: uuid.UUID) -> None:
    """Delete the lead (name, address, company, everything) and any mail still waiting for it."""
    lead = db.get(Lead, lead_id)
    if lead is None:
        return
    address, event_id = lead.email, lead.event_id
    db.delete(lead)
    db.flush()
    cancel_queued_mail(db, event_id, address)


def count(db: Session, event_id: uuid.UUID) -> int:
    return int(db.scalar(select(func.count()).select_from(Lead).where(Lead.event_id == event_id)) or 0)


def has_room(db: Session, event_id: uuid.UUID) -> bool:
    return count(db, event_id) < MAX_LEADS_PER_EVENT


def totals(db: Session, event_id: uuid.UUID) -> dict[str, int]:
    rows = dict(
        db.execute(
            select(Lead.state, func.count()).where(Lead.event_id == event_id).group_by(Lead.state)
        ).all()
    )
    out = {s: int(rows.get(s, 0)) for s in ("confirmed", "pending", "unverified")}
    out["total"] = sum(out.values())
    return out


# ---- the worker's pass --------------------------------------------------------------------------------------
def sweep(db: Session, *, now: datetime | None = None) -> dict[str, int]:
    """Delete what must not be kept: unconfirmed addresses after 48 hours, everything 90 days after
    the event, and everything of an archived event. Deleting never needs a mail server."""
    now = now or datetime.now(UTC)
    stale = db.execute(
        delete(Lead).where(Lead.state == "pending", Lead.created_at < now - PENDING_TTL)
    ).rowcount
    gone = 0
    rows = db.execute(
        select(Lead.event_id, Event.state, Event.end_date, Event.event_date, func.min(Lead.created_at))
        .join(Event, Event.id == Lead.event_id)
        .group_by(Lead.event_id, Event.state, Event.end_date, Event.event_date)
    ).all()
    for event_id, state, end_date, event_date, first_seen in rows:
        day = end_date or event_date
        reference = datetime.combine(day, time.max, tzinfo=UTC) if day else first_seen
        if state != "active":
            gone += db.execute(delete(Lead).where(Lead.event_id == event_id)).rowcount
            cancel_queued_mail(db, event_id)
        elif day is not None and now > reference + KEEP_AFTER_EVENT:
            gone += db.execute(delete(Lead).where(Lead.event_id == event_id)).rowcount
        elif day is None:  # an undated event: each lead is kept 90 days from the day it was given
            gone += db.execute(
                delete(Lead).where(Lead.event_id == event_id, Lead.created_at < now - KEEP_AFTER_EVENT)
            ).rowcount
    db.commit()
    return {"stale": stale, "deleted": gone}

