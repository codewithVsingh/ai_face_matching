"""Account security (22.2): the address, deleting the account, one-time codes and typing the password
again before a risky action. Every change to the account asks for the password, is rate limited and is
recorded. Links from e-mails work without being signed in; each does one thing."""

from __future__ import annotations

from datetime import UTC, datetime

from fastapi import APIRouter, HTTPException, Request, status
from pydantic import BaseModel, ConfigDict, EmailStr, Field
from sqlalchemy import update

from app import account, mailer, secretbox, totp
from app.audit import audit
from app.deps import CurrentUser, DbSession
from app.models import User, UserSession
from app.ratelimit import client_ip, enforce, login_limiter
from app.security import verify_password

router = APIRouter(prefix="/api/auth", tags=["account"])

ISSUER = "EventLens"


def require_password(db, user: User, password: str) -> None:
    key = f"password-change:{user.id}"
    login_limiter.raise_if_blocked(db, key)
    if not verify_password(password, user.password_hash):
        login_limiter.record_failure(db, key)
        db.commit()
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Current password is incorrect")
    login_limiter.clear(db, key)


def check_code(user: User, code: str) -> bool:
    """A current authenticator code (never the same one twice) or an unused recovery code."""
    if not user.totp_secret_enc:
        return False
    step = totp.verify(secretbox.decrypt(user.totp_secret_enc), code, last_step=user.totp_last_step)
    if step is not None:
        user.totp_last_step = step
        return True
    digest = totp.recovery_hash(code)
    if digest in (user.recovery_codes or []):
        user.recovery_codes = [c for c in user.recovery_codes if c != digest]
        return True
    return False


class SecurityOut(BaseModel):
    pending_email: str | None
    deletion_due_at: datetime | None
    mail_configured: bool
    totp_enabled: bool
    recovery_codes_left: int


@router.get("/security", response_model=SecurityOut)
def security_state(user: CurrentUser) -> SecurityOut:
    return SecurityOut(
        pending_email=user.pending_email,
        deletion_due_at=user.deletion_due_at,
        mail_configured=mailer.configured(),
        totp_enabled=user.totp_enabled_at is not None,
        recovery_codes_left=len(user.recovery_codes or []) if user.totp_enabled_at else 0,
    )


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class PasswordIn(Strict):
    current_password: str = Field(max_length=128)


class EmailChangeIn(PasswordIn):
    new_email: EmailStr


@router.post("/email", status_code=status.HTTP_202_ACCEPTED)
def change_email(body: EmailChangeIn, user: CurrentUser, db: DbSession) -> dict:
    enforce(db, "account.security", f"user:{user.id}")
    require_password(db, user, body.current_password)
    account.request_email_change(db, user, str(body.new_email).lower())
    db.commit()
    return {"status": "sent"}


@router.delete("/email/pending", status_code=status.HTTP_204_NO_CONTENT)
def drop_email_change(user: CurrentUser, db: DbSession) -> None:
    user.pending_email = None
    db.commit()


class LinkIn(Strict):
    token: str = Field(min_length=10, max_length=400)


def _link(request: Request, db, token: str, action) -> dict:
    enforce(db, "auth.email_link", client_ip(request))
    action(db, token)
    db.commit()
    return {"status": "ok"}


@router.post("/email/confirm")
def confirm_email(body: LinkIn, request: Request, db: DbSession) -> dict:
    return _link(request, db, body.token, account.confirm_email_change)


@router.post("/email/cancel")
def cancel_email(body: LinkIn, request: Request, db: DbSession) -> dict:
    return _link(request, db, body.token, account.cancel_email_change)


@router.post("/email/undo")
def undo_email(body: LinkIn, request: Request, db: DbSession) -> dict:
    return _link(request, db, body.token, account.undo_email_change)


@router.post("/delete-account")
def delete_account(body: PasswordIn, request: Request, user: CurrentUser, db: DbSession) -> dict:
    enforce(db, "account.security", f"user:{user.id}")
    require_password(db, user, body.current_password)
    due = account.request_deletion(db, user, keep_session=request.state.session_id)
    db.commit()
    return {"deletion_due_at": due}


@router.post("/delete-account/cancel", status_code=status.HTTP_204_NO_CONTENT)
def keep_account(user: CurrentUser, db: DbSession) -> None:
    account.cancel_deletion(db, user)
    db.commit()


# ---- one-time codes -------------------------------------------------------------------------------
@router.post("/totp/setup")
def totp_setup(body: PasswordIn, user: CurrentUser, db: DbSession) -> dict:
    enforce(db, "account.security", f"user:{user.id}")
    require_password(db, user, body.current_password)
    if user.totp_enabled_at is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, "One-time codes are already on.")
    secret = totp.new_secret()
    user.totp_secret_enc, user.totp_last_step = secretbox.encrypt(secret), None
    db.commit()
    return {"secret": secret, "otpauth_uri": totp.otpauth_uri(secret, user.email, ISSUER)}


class CodeIn(Strict):
    code: str = Field(min_length=6, max_length=20)


@router.post("/totp/enable")
def totp_enable(body: CodeIn, request: Request, user: CurrentUser, db: DbSession) -> dict:
    enforce(db, "account.security", f"user:{user.id}")
    if user.totp_enabled_at is not None or not user.totp_secret_enc:
        raise HTTPException(status.HTTP_409_CONFLICT, "Start the set-up again.")
    step = totp.verify(secretbox.decrypt(user.totp_secret_enc), body.code)
    if step is None:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "That code is not right. Check the phone's clock.")
    codes = totp.new_recovery_codes()
    user.totp_enabled_at, user.totp_last_step = datetime.now(UTC), step
    user.recovery_codes = [totp.recovery_hash(c) for c in codes]
    account.end_sessions(db, user.id, keep=request.state.session_id)
    audit(db, "user.totp_enabled", actor=user.id, object_type="user", object_id=user.id)
    db.commit()
    return {"recovery_codes": codes}  # shown once


class DisableIn(PasswordIn):
    code: str = Field(min_length=6, max_length=20)


@router.post("/totp/disable", status_code=status.HTTP_204_NO_CONTENT)
def totp_disable(body: DisableIn, user: CurrentUser, db: DbSession) -> None:
    enforce(db, "account.security", f"user:{user.id}")
    require_password(db, user, body.current_password)
    if user.totp_enabled_at is None:
        return
    if not check_code(user, body.code):
        db.commit()
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "That code is not right.")
    user.totp_secret_enc = user.totp_enabled_at = user.totp_last_step = None
    user.recovery_codes = []
    audit(db, "user.totp_disabled", actor=user.id, object_type="user", object_id=user.id)
    db.commit()


class ReauthIn(Strict):
    password: str = Field(max_length=128)
    code: str | None = Field(default=None, max_length=20)


@router.post("/reauth", status_code=status.HTTP_204_NO_CONTENT)
def reauth(body: ReauthIn, request: Request, user: CurrentUser, db: DbSession) -> None:
    """Prove again who is at the keyboard, before an action that cannot easily be taken back."""
    enforce(db, "account.security", f"user:{user.id}")
    require_password(db, user, body.password)
    if user.totp_enabled_at is not None and not check_code(user, body.code or ""):
        login_limiter.record_failure(db, f"password-change:{user.id}")
        db.commit()
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "That code is not right.")
    db.execute(
        update(UserSession)
        .where(UserSession.id == request.state.session_id)
        .values(reauth_at=datetime.now(UTC))
    )
    db.commit()
