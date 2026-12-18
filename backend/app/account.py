"""The person's own account (22.2): changing the address, deleting the account, ending sessions.

An address change needs the password, takes effect only from the link sent to the NEW address, and the
OLD address can cancel it or, for 14 days, undo it. Deleting an account is scheduled 14 days ahead and
can be called off by signing in; then the row is anonymised rather than removed, so records that have
to be kept (invoices, activity) still point somewhere."""

from __future__ import annotations

import logging
import uuid
from datetime import UTC, datetime, timedelta

from fastapi import HTTPException, status
from sqlalchemy import delete, func, or_, select, update
from sqlalchemy.orm import Session

from app import devices, mailer, mailtext, mailtokens, outbox, security
from app import register as deletion_register
from app.audit import audit
from app.models import (
    EventAssignment,
    Membership,
    Notification,
    Organization,
    OutboundMessage,
    PushSubscription,
    User,
    UserSession,
    WorkspaceInvitation,
)

log = logging.getLogger("afm.account")

GRACE_DAYS = 14
UNDO_EMAIL_DAYS = 14
CONFIRM_EMAIL_HOURS = 24
BAD_LINK = "This link is not valid or has expired."
DELETED_DOMAIN = "deleted.invalid"


def _bad_link() -> HTTPException:
    return HTTPException(status.HTTP_400_BAD_REQUEST, BAD_LINK)


def first_org(db: Session, user_id: uuid.UUID) -> uuid.UUID | None:
    return db.scalar(
        select(Membership.org_id)
        .where(Membership.user_id == user_id)
        .order_by(Membership.created_at)
        .limit(1)
    )


def mail_account(db: Session, user: User, kind: str, message: tuple[str, str], to: str | None = None) -> str:
    """Queue one mail about the account itself; says honestly whether it could be."""
    subject, body = message
    return outbox.enqueue(
        db, kind=kind, to_email=to or user.email, subject=subject, body=body,
        org_id=first_org(db, user.id),
    )


def end_sessions(db: Session, user_id: uuid.UUID, *, keep: uuid.UUID | None = None) -> None:
    """Sign out everywhere (optionally keeping one session) and unlink desktop computers. Also noted
    outside the database, so a restored older backup cannot revive them (D8)."""
    now = datetime.now(UTC)
    deletion_register.note(
        db, "user_sessions_revoked", f"{user_id}__{int(now.timestamp() * 1000)}",
        data={"user": str(user_id), "before": now.isoformat(), "keep": str(keep) if keep else None},
        best_effort=True,
    )
    q = update(UserSession).where(UserSession.user_id == user_id, UserSession.revoked_at.is_(None))
    if keep is not None:
        q = q.where(UserSession.id != keep)
    db.execute(q.values(revoked_at=now))
    devices.revoke_all_for_user(db, user_id)


def address_taken(db: Session, email: str, *, but: uuid.UUID | None = None) -> bool:
    """Is the address in use, or reserved because its owner may still undo a change away from it?"""
    q = select(User.id).where(
        or_(
            User.email == email,
            (User.previous_email == email) & (User.previous_email_until > datetime.now(UTC)),
        )
    )
    if but is not None:
        q = q.where(User.id != but)
    return db.scalar(q.limit(1)) is not None


# ---- changing the address -------------------------------------------------------------------------
def request_email_change(db: Session, user: User, new_email: str) -> None:
    if not mailer.configured():
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            {"code": "mail_not_configured",
             "message": "E-mail is not set up on this server, so the address cannot be changed."},
        )
    if new_email == user.email:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "That is already your address.")
    if address_taken(db, new_email, but=user.id):
        raise HTTPException(status.HTTP_409_CONFLICT, "An account with this e-mail already exists")
    user.pending_email = new_email
    token = mailtokens.sign_timed(
        "email_change", user.id, CONFIRM_EMAIL_HOURS * 3600, extra=f"{user.email}>{new_email}"
    )
    mail_account(
        db, user, "account.email_change",
        mailtext.email_change_confirm(
            user.display_name, mailer.absolute_url(f"/confirm-email#token={token}"), CONFIRM_EMAIL_HOURS
        ),
        to=new_email,
    )
    cancel = mailtokens.sign_timed("email_cancel", user.id, CONFIRM_EMAIL_HOURS * 3600, extra=new_email)
    mail_account(
        db, user, "account.email_change_notice",
        mailtext.email_change_notice(
            user.display_name, mask(new_email),
            mailer.absolute_url(f"/cancel-email-change#token={cancel}"),
        ),
    )
    audit(db, "user.email_change_requested", actor=user.id, object_type="user", object_id=user.id)


def mask(email: str) -> str:
    name, _, domain = email.partition("@")
    return f"{name[:1]}***@{domain}"


def _user_from(db: Session, token: str) -> User:
    uid = mailtokens.peek(token)
    user = db.get(User, uid, with_for_update=True) if uid else None
    if user is None or not user.is_active:
        raise _bad_link()
    return user


def confirm_email_change(db: Session, token: str) -> None:
    user = _user_from(db, token)
    new = user.pending_email
    if not new or mailtokens.verify_timed("email_change", token, extra=f"{user.email}>{new}") != user.id:
        raise _bad_link()
    if address_taken(db, new, but=user.id):
        raise HTTPException(status.HTTP_409_CONFLICT, "An account with this e-mail already exists")
    old = user.email
    until = datetime.now(UTC) + timedelta(days=UNDO_EMAIL_DAYS)
    user.email, user.pending_email = new, None
    user.previous_email, user.previous_email_until = old, until
    user.email_verified_at = datetime.now(UTC)
    end_sessions(db, user.id)
    undo = mailtokens.sign_timed("email_undo", user.id, UNDO_EMAIL_DAYS * 86400, extra=f"{old}<{new}")
    mail_account(
        db, user, "account.email_changed",
        mailtext.email_changed(
            user.display_name, mask(new), mailer.absolute_url(f"/undo-email-change#token={undo}"),
            UNDO_EMAIL_DAYS,
        ),
        to=old,
    )
    audit(db, "user.email_changed", actor=user.id, object_type="user", object_id=user.id)


def cancel_email_change(db: Session, token: str) -> None:
    """From the link sent to the current address: somebody asked for a change its owner did not."""
    user = _user_from(db, token)
    new = user.pending_email
    if not new or mailtokens.verify_timed("email_cancel", token, extra=new) != user.id:
        raise _bad_link()
    user.pending_email = None
    end_sessions(db, user.id)  # whoever asked had the password open somewhere
    audit(db, "user.email_change_cancelled", actor=user.id, object_type="user", object_id=user.id)


def undo_email_change(db: Session, token: str) -> None:
    user = _user_from(db, token)
    old, new = user.previous_email, user.email
    if (
        not old
        or user.previous_email_until is None
        or user.previous_email_until <= datetime.now(UTC)
        or mailtokens.verify_timed("email_undo", token, extra=f"{old}<{new}") != user.id
    ):
        raise _bad_link()
    if db.scalar(select(User.id).where(User.email == old, User.id != user.id)):
        raise HTTPException(status.HTTP_409_CONFLICT, "That address now belongs to another account.")
    user.email, user.pending_email = old, None
    user.previous_email = user.previous_email_until = None
    # the person who changed the address knew the password: it must not keep working
    user.password_hash = security.hash_password(security.new_token())
    end_sessions(db, user.id)
    audit(db, "user.email_change_undone", actor=user.id, object_type="user", object_id=user.id)


# ---- deleting the account -------------------------------------------------------------------------
def sole_owned(db: Session, user_id: uuid.UUID) -> list[Organization]:
    """Workspaces that would be left without an owner: not deleted or already being deleted, and no
    other active owner."""
    mine = db.scalars(
        select(Organization)
        .join(Membership, Membership.org_id == Organization.id)
        .where(
            Membership.user_id == user_id,
            Membership.role == "owner",
            Organization.deleted_at.is_(None),
            Organization.deletion_due_at.is_(None),
        )
    ).all()
    out = []
    for org in mine:
        other = db.scalar(
            select(Membership.user_id)
            .join(User, User.id == Membership.user_id)
            .where(
                Membership.org_id == org.id, Membership.role == "owner", Membership.user_id != user_id,
                User.is_active.is_(True), User.deletion_due_at.is_(None),
            )
            .limit(1)
        )
        if other is None:
            out.append(org)
    return out


def request_deletion(db: Session, user: User, *, keep_session: uuid.UUID | None) -> datetime:
    owned = sole_owned(db, user.id)
    if owned:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            {"code": "owns_workspaces",
             "message": "You are the only owner of a workspace. Give it to someone else or delete it first.",
             "workspaces": [{"org_id": str(o.id), "name": o.name} for o in owned]},
        )
    if user.is_platform_admin and not db.scalar(
        select(func.count()).select_from(User).where(
            User.is_platform_admin.is_(True), User.is_active.is_(True), User.id != user.id,
            User.deletion_due_at.is_(None),
        )
    ):
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            {"code": "last_admin", "message": "You are the only platform administrator."},
        )
    now = datetime.now(UTC)
    user.deletion_requested_at, user.deletion_due_at = now, now + timedelta(days=GRACE_DAYS)
    user.pending_email = None
    end_sessions(db, user.id, keep=keep_session)
    mail_account(
        db, user, "account.deletion_scheduled",
        mailtext.account_deletion(
            user.display_name, f"{user.deletion_due_at:%d %B %Y}", mailer.absolute_url("/login")
        ),
    )
    audit(db, "user.deletion_requested", actor=user.id, object_type="user", object_id=user.id)
    return user.deletion_due_at


def cancel_deletion(db: Session, user: User) -> None:
    if user.deletion_due_at is None:
        return
    user.deletion_requested_at = user.deletion_due_at = None
    audit(db, "user.deletion_cancelled", actor=user.id, object_type="user", object_id=user.id)


def anonymise(db: Session, user: User) -> None:
    """Remove the person. Idempotent (also used when a restored backup is reconciled)."""
    addresses = [a for a in (user.email, user.previous_email, user.pending_email) if a]
    db.execute(delete(EventAssignment).where(EventAssignment.user_id == user.id))
    db.execute(delete(Membership).where(Membership.user_id == user.id))  # linked computers cascade
    db.execute(delete(Notification).where(Notification.user_id == user.id))
    db.execute(delete(PushSubscription).where(PushSubscription.user_id == user.id))
    user.phone = user.phone_verified_at = None
    db.execute(delete(UserSession).where(UserSession.user_id == user.id))
    db.execute(
        delete(OutboundMessage).where(
            or_(OutboundMessage.to_email.in_(addresses), OutboundMessage.to_phone == (user.phone or "-")),
            OutboundMessage.state != "sending",
        )
    )
    db.execute(
        update(WorkspaceInvitation)
        .where(WorkspaceInvitation.email.in_(addresses), WorkspaceInvitation.accepted_at.is_(None),
               WorkspaceInvitation.revoked_at.is_(None))
        .values(revoked_at=datetime.now(UTC))
    )
    user.email = f"deleted-{user.id.hex}@{DELETED_DOMAIN}"
    user.display_name = "Deleted account"
    user.password_hash = security.hash_password(security.new_token())
    user.is_active = user.is_platform_admin = False
    user.account_type = user.email_verified_at = None
    user.preferences = {}
    user.pending_email = user.previous_email = user.previous_email_until = None
    user.totp_secret_enc = user.totp_enabled_at = user.totp_last_step = None
    user.recovery_codes = []
    user.deletion_requested_at = user.deletion_due_at = None
    user.deleted_at = datetime.now(UTC)


def sweep(db: Session, *, now: datetime | None = None) -> dict[str, int]:
    """Worker step: carry out account deletions that are due."""
    now = now or datetime.now(UTC)
    done = held = 0
    for uid in db.scalars(select(User.id).where(User.deletion_due_at <= now)).all():
        user = db.get(User, uid, with_for_update=True)
        if user is None or user.deletion_due_at is None or user.deletion_due_at > now:
            continue
        if sole_owned(db, user.id):  # became the only owner since asking: never orphan a studio
            user.deletion_requested_at = user.deletion_due_at = None
            mail_account(db, user, "account.deletion_held", mailtext.account_deletion_held(user.display_name))
            held += 1
        else:
            deletion_register.note(db, "account_deleted", str(user.id), best_effort=False)
            audit(db, "user.deleted", actor=user.id, object_type="user", object_id=user.id)
            anonymise(db, user)
            done += 1
        db.commit()
    return {"deleted": done, "held": held}
