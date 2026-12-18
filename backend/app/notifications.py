"""Notifications (Phase 8 foundation, e-mail copy added in Phase 14). Rows are per user AND per
workspace, so a person who belongs to two studios sees each studio's notifications only while that
studio is active. A notification can also be copied to the person's e-mail (per category, their own
choice) - only when an SMTP server is configured; otherwise nothing is queued and nothing pretends to
be sent. Since 22.3 it can also go to the person's browsers (web push), and plan and payment notices
to their confirmed mobile number by SMS or WhatsApp, if they asked for that."""

from __future__ import annotations

import uuid
from collections.abc import Iterable

from sqlalchemy import select
from sqlalchemy.orm import Session

from app import mailer, mailtext, outbox
from app.models import Membership, Notification, PushSubscription, User

ADMIN_ROLES = ("owner", "admin")
CATEGORIES = {
    "team": "Team and members",
    "uploads": "Photos and uploads",
    "system": "Workspace and system",
    "guests": "Guest requests",
    "proofing": "Client selections",
    "rsvp": "RSVP replies",
    "crm": "Studio CRM",
    "billing": "Plan and billing",
}
# E-mail copies: on unless the person turns them off, except the noisy category (upload problems).
EMAIL_DEFAULTS = {
    "team": True,
    "uploads": False,
    "system": True,
    "guests": True,
    "proofing": True,
    "rsvp": False,  # a popular invitation would otherwise fill the inbox
    "crm": True,
    "billing": True,
}
EMAIL_MIN_GAP_SECONDS = 60  # one e-mail per person per category per minute; the rest stay in-app


def category_of(kind: str) -> str:
    return kind.split(".", 1)[0] if kind.split(".", 1)[0] in CATEGORIES else "system"


def wants_email(user: User, category: str) -> bool:
    chosen = (user.preferences or {}).get("email", {}).get(category)
    return EMAIL_DEFAULTS.get(category, True) if chosen is None else bool(chosen)


def notify(
    db: Session,
    org_id: uuid.UUID,
    user_ids: Iterable[uuid.UUID],
    kind: str,
    title: str,
    *,
    body: str | None = None,
    link: str | None = None,
    skip: uuid.UUID | None = None,
) -> int:
    """Add a notification for each user (honouring their in-app category preference). The caller
    commits. `link` must be an in-app path."""
    if link is not None and not link.startswith("/app"):
        raise ValueError("notification links are in-app paths")
    n = 0
    users = {u.id: u for u in db.scalars(select(User).where(User.id.in_(list(set(user_ids)))))}
    for uid, user in users.items():
        if uid == skip:
            continue
        prefs = (user.preferences or {}).get("notifications", {})
        if prefs.get(category_of(kind)) is False:
            continue
        db.add(
            Notification(org_id=org_id, user_id=uid, kind=kind, title=title, body=body, link=link)
        )
        n += 1
        category = category_of(kind)
        # plan and billing mail goes only to an address its owner has confirmed (P14-2)
        confirmed = category != "billing" or user.email_verified_at is not None
        if confirmed and wants_email(user, category) and mailer.configured():
            subject, text = mailtext.notification(title, body, link)
            outbox.enqueue(
                db,
                kind=f"notify.{category}",
                to_email=user.email,
                subject=subject,
                body=text,
                org_id=org_id,
                # a receipt is a record of money, each names its own invoice: never merged or dropped
                min_gap_seconds=None if category == "billing" else EMAIL_MIN_GAP_SECONDS,
            )
        _to_browsers_and_phone(db, org_id, user, category, title, body, link)
    return n


def _to_browsers_and_phone(
    db: Session, org_id: uuid.UUID, user: User, category: str, title: str, body: str | None, link: str | None
) -> None:
    for sub_id in db.scalars(select(PushSubscription.id).where(PushSubscription.user_id == user.id)):
        outbox.enqueue_push(
            db, kind=f"notify.{category}", title=title, body=body or "", url=link or "/app",
            push_subscription_id=sub_id, org_id=org_id,
        )
    if category != "billing" or not user.phone or user.phone_verified_at is None:
        return
    chosen = (user.preferences or {}).get("channels", {})
    url = mailer.absolute_url(link or "/app")
    for channel in ("sms", "whatsapp"):
        if chosen.get(channel):
            outbox.enqueue(
                db, kind=f"billing.{channel}", channel=channel, to_phone=user.phone,
                body=f"{title[:100]} {url}", purpose="billing", params={"title": title[:100], "link": url},
                org_id=org_id, metered=False,  # our own reminder to our customer, not the studio's message
            )


def admins_of(db: Session, org_id: uuid.UUID) -> list[uuid.UUID]:
    return list(
        db.scalars(
            select(Membership.user_id).where(
                Membership.org_id == org_id, Membership.role.in_(ADMIN_ROLES)
            )
        )
    )
