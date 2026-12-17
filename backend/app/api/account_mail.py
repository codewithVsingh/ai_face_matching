"""Phase 22 (P14-2): confirming an e-mail address and resetting a forgotten password.

Both use signed, expiring links (no table: see `mailtokens.sign_timed`). A verification link is bound to
the address it confirms; a reset link is bound to the current password, so it works exactly once and
dies the moment the password changes. Asking for a reset always gets the same answer whether or not the
address has an account. A reset ends every session and every linked desktop computer. Delivery needs a
configured mail server (D10); until then the portal says plainly that nothing can be sent."""

from __future__ import annotations

import hashlib
import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, HTTPException, Request, status
from pydantic import BaseModel, ConfigDict, EmailStr, Field
from sqlalchemy import select, update

from app import devices, mailer, mailtext, mailtokens, outbox
from app import register as deletion_register
from app.audit import audit
from app.config import get_settings
from app.deps import CurrentUser, DbSession
from app.models import Membership, User, UserSession
from app.ratelimit import client_ip, enforce, login_limiter
from app.security import hash_password

router = APIRouter(prefix="/api/auth", tags=["account"])

VERIFY_HOURS = 48
RESET_MINUTES = 60
_BAD_LINK = "This link is not valid or has expired. Ask for a new one."


def _first_org(db, user_id: uuid.UUID) -> uuid.UUID | None:
    return db.scalar(
        select(Membership.org_id)
        .where(Membership.user_id == user_id)
        .order_by(Membership.created_at)
        .limit(1)
    )


def _fingerprint(user: User) -> str:
    return hashlib.sha256(user.password_hash.encode()).hexdigest()[:16]


def send_verification(db, user: User) -> str:
    """Queue the confirmation mail. Returns the outbox answer (`queued`, `not_configured`, ...). The
    caller commits."""
    token = mailtokens.sign_timed("verify", user.id, VERIFY_HOURS * 3600, extra=user.email)
    url = mailer.absolute_url(f"/verify-email#token={token}")
    subject, body = mailtext.verify_email(user.display_name, url, VERIFY_HOURS)
    return outbox.enqueue(
        db, kind="account.verify", to_email=user.email, subject=subject, body=body,
        org_id=_first_org(db, user.id), dedupe_key=f"verify:{user.id}", min_gap_seconds=60,
    )


class TokenIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    token: str = Field(min_length=10, max_length=400)


@router.post("/verify-email/send")
def resend_verification(user: CurrentUser, db: DbSession) -> dict:
    if user.email_verified_at is not None:
        return {"status": "already_verified"}
    enforce(db, "auth.verify_send", f"user:{user.id}")
    result = send_verification(db, user)
    db.commit()
    return {"status": result, "mail_configured": mailer.configured()}


@router.post("/verify-email")
def verify_email(body: TokenIn, request: Request, db: DbSession) -> dict:
    enforce(db, "auth.verify", client_ip(request))
    uid = mailtokens.peek(body.token)  # the id the link claims
    user = db.get(User, uid) if uid else None
    ok = (
        user is not None
        and user.is_active
        and mailtokens.verify_timed("verify", body.token, extra=user.email) == user.id
    )
    if not ok:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, _BAD_LINK)
    assert user is not None
    if user.email_verified_at is None:
        user.email_verified_at = datetime.now(UTC)
        audit(db, "user.email_verified", actor=user.id, object_type="user", object_id=user.id)
        db.commit()
    return {"status": "verified"}


class ForgotIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    email: EmailStr


@router.post("/forgot-password")
def forgot_password(body: ForgotIn, request: Request, db: DbSession) -> dict:
    email = str(body.email).lower()
    enforce(db, "auth.forgot", client_ip(request))
    enforce(db, "auth.forgot_address", f"email:{email}")
    configured = mailer.configured()
    user = db.scalar(select(User).where(User.email == email))
    if user is not None and user.is_active and configured:
        token = mailtokens.sign_timed("reset", user.id, RESET_MINUTES * 60, extra=_fingerprint(user))
        url = mailer.absolute_url(f"/reset-password#token={token}")
        subject, text = mailtext.password_reset(url, RESET_MINUTES)
        outbox.enqueue(
            db, kind="account.reset", to_email=user.email, subject=subject, body=text,
            org_id=_first_org(db, user.id), dedupe_key=f"reset:{user.id}", min_gap_seconds=60,
        )
        audit(db, "user.reset_requested", actor=user.id, object_type="user", object_id=user.id)
    db.commit()
    # the same answer for every address; it only says whether this server can send mail at all
    return {"status": "ok", "mail_configured": configured}


class ResetIn(TokenIn):
    new_password: str = Field(max_length=128)


@router.post("/reset-password", status_code=status.HTTP_204_NO_CONTENT)
def reset_password(body: ResetIn, request: Request, db: DbSession) -> None:
    enforce(db, "auth.reset", client_ip(request))
    uid = mailtokens.peek(body.token)
    user = db.get(User, uid) if uid else None
    ok = (
        user is not None
        and user.is_active
        and mailtokens.verify_timed("reset", body.token, extra=_fingerprint(user)) == user.id
    )
    if not ok:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, _BAD_LINK)
    assert user is not None
    s = get_settings()
    if len(body.new_password) < s.min_password_length:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            f"Password must be at least {s.min_password_length} characters",
        )
    user.password_hash = hash_password(body.new_password)
    if user.email_verified_at is None:  # the link reached the inbox, so the address is theirs
        user.email_verified_at = datetime.now(UTC)
    now = datetime.now(UTC)
    deletion_register.note(
        db, "user_sessions_revoked", f"{user.id}__{int(now.timestamp() * 1000)}",
        data={"user": str(user.id), "before": now.isoformat(), "keep": None}, best_effort=True,
    )
    db.execute(
        update(UserSession)
        .where(UserSession.user_id == user.id, UserSession.revoked_at.is_(None))
        .values(revoked_at=now)
    )
    devices.revoke_all_for_user(db, user.id)
    login_limiter.clear(db, f"email:{user.email}")
    audit(db, "user.password_reset", actor=user.id, object_type="user", object_id=user.id)
    db.commit()
