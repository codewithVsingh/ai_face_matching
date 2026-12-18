"""Sending a proofing client their own private link (P16-1), reminding them as the deadline nears
(only if the studio asked for it) and telling the studio when it has passed (P16-6)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app import mailer, mailtext, mailtokens, notifications, outbox
from app.closed import workspace_closed
from app.mailtokens import recoverable_grant_token
from app.models import AccessGrant, Event, Organization, ProofClient, Proofing

REMIND_BEFORE = timedelta(hours=48)
SAME_AGAIN_AFTER = 10 * 60  # seconds before the same message may go to the same person again


class CannotSend(Exception):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code, self.message = code, message


def link_for(grant: AccessGrant | None, now: datetime) -> str:
    if grant is None or grant.revoked_at is not None or (grant.expires_at and grant.expires_at <= now):
        raise CannotSend("link_not_active", "This client's link is not active. Replace it first.")
    token = recoverable_grant_token(grant.id, grant.token_hash)
    if token is None:
        raise CannotSend("link_not_recoverable", "This older link cannot be sent. Replace it first.")
    return mailer.absolute_url(f"/g/{token}")


def send(
    db: Session, proofing: Proofing, client: ProofClient, channel: str, *, reminder: bool,
    now: datetime | None = None,
) -> str:
    """Queue one message to one client. Returns the outbox's answer. The caller commits."""
    now = now or datetime.now(UTC)
    link = link_for(db.get(AccessGrant, client.grant_id) if client.grant_id else None, now)
    studio = db.scalar(select(Organization.name).where(Organization.id == proofing.org_id)) or "Your photographer"
    stop = mailer.absolute_url(f"/stop-messages#token={mailtokens.sign('stop', client.id)}")
    deadline = f"{proofing.deadline_at:%d %B %Y}" if proofing.deadline_at else None
    kind = "proofing.reminder" if reminder else "proofing.invite"
    common = {
        "kind": kind, "org_id": proofing.org_id, "event_id": proofing.event_id, "min_gap_seconds": SAME_AGAIN_AFTER,
        "now": now,
    }
    if channel == "email":
        if not client.email:
            raise CannotSend("no_address", "This client has no e-mail address.")
        subject, body = (
            mailtext.proofing_reminder(client.name, studio, proofing.title, link, deadline)
            if reminder else mailtext.proofing_invite(client.name, studio, proofing.title, link)
        )
        return outbox.enqueue(
            db, to_email=client.email, subject=subject, body=body + mailtext.stop_line(stop), **common
        )
    if not client.phone:
        raise CannotSend("no_address", "This client has no mobile number.")
    text = mailtext.proofing_short(studio, proofing.title, link, reminder=reminder)
    if channel == "sms" and not client.email:  # a client we also e-mail already has the stop link there
        text += f" Stop: {stop}"
    return outbox.enqueue(
        db, channel=channel, to_phone=client.phone, body=text,
        purpose="proofing_reminder" if reminder else "proofing_invite",
        params={"name": client.name, "studio": studio, "title": proofing.title, "link": link, "stop": stop}, **common,
    )


def sweep(db: Session, *, now: datetime | None = None) -> dict[str, int]:
    """Worker step: due reminders, and one notice to the studio when a deadline has passed."""
    now = now or datetime.now(UTC)
    reminded = noticed = 0
    open_events = select(Event.id).where(Event.state == "active")
    for p in db.scalars(
        select(Proofing).where(
            Proofing.auto_remind.is_(True), Proofing.deadline_at > now,
            Proofing.deadline_at <= now + REMIND_BEFORE, Proofing.event_id.in_(open_events),
        )
    ).all():
        if workspace_closed(db, p.org_id):
            continue
        window = p.deadline_at - REMIND_BEFORE
        for client in db.scalars(
            select(ProofClient).where(
                ProofClient.proofing_id == p.id, ProofClient.state == "open",
                or_(ProofClient.reminded_at.is_(None), ProofClient.reminded_at < window),
            )
        ).all():
            channel = "email" if client.email else "sms" if client.phone else None
            client.reminded_at = now  # tried once, whatever happens: never a reminder every half minute
            if channel is None:
                continue
            try:
                reminded += send(db, p, client, channel, reminder=True, now=now) == "queued"
            except CannotSend:
                continue
        db.commit()
    for p in db.scalars(
        select(Proofing).where(
            Proofing.deadline_at <= now, Proofing.deadline_at > now - timedelta(days=7),
            or_(Proofing.deadline_notice_at.is_(None), Proofing.deadline_notice_at < Proofing.deadline_at),
        )
    ).all():
        waiting = db.scalars(
            select(ProofClient.name).where(ProofClient.proofing_id == p.id, ProofClient.state == "open")
        ).all()
        p.deadline_notice_at = now
        if waiting and not workspace_closed(db, p.org_id):
            notifications.notify(
                db, p.org_id, notifications.admins_of(db, p.org_id), "proofing.deadline_passed",
                f"The deadline for “{p.title}” has passed",
                body=f"Still waiting for: {', '.join(waiting)[:200]}",
                link=f"/app/events/{p.event_id}/proofing",
            )
            noticed += 1
        db.commit()
    return {"reminded": reminded, "noticed": noticed}
