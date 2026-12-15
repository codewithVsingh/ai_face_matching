from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from typing import Annotated

from fastapi import APIRouter, HTTPException, Request, Response, status
from pydantic import BaseModel, ConfigDict, EmailStr, Field, StringConstraints
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError

from app import register as deletion_register
from app.audit import audit
from app.config import get_settings
from app.deps import SESSION_COOKIE, CurrentUser, DbSession
from app.models import Membership, Organization, User, UserSession
from app.ratelimit import client_ip, enforce, login_limiter
from app.security import hash_password, needs_rehash, new_token, token_hash, verify_password

router = APIRouter(prefix="/api/auth", tags=["auth"])

ShortText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]


class RegisterIn(BaseModel):
    email: EmailStr
    password: str = Field(max_length=128)
    display_name: ShortText
    org_name: ShortText | None = None


class LoginIn(BaseModel):
    email: EmailStr
    password: str = Field(max_length=128)


class MembershipOut(BaseModel):
    org_id: uuid.UUID
    org_name: str
    role: str


class MeOut(BaseModel):
    id: uuid.UUID
    email: str
    display_name: str
    memberships: list[MembershipOut]


def _start_session(db, response: Response, user_id: uuid.UUID) -> None:
    settings = get_settings()
    token = new_token()
    db.add(
        UserSession(
            user_id=user_id,
            token_hash=token_hash(token),
            expires_at=datetime.now(UTC) + timedelta(days=settings.session_ttl_days),
        )
    )
    response.set_cookie(
        SESSION_COOKIE,
        token,
        max_age=settings.session_ttl_days * 86400,
        httponly=True,
        samesite="lax",
        secure=settings.cookie_secure,
        path="/",
    )


def _revoke_presented_session(db, request: Request) -> None:
    old = request.cookies.get(SESSION_COOKIE)
    if old:
        db.execute(
            update(UserSession)
            .where(UserSession.token_hash == token_hash(old), UserSession.revoked_at.is_(None))
            .values(revoked_at=datetime.now(UTC))
        )


def _me(db, user: User) -> MeOut:
    rows = db.execute(
        select(Membership.org_id, Organization.name, Membership.role)
        .join(Organization, Organization.id == Membership.org_id)
        .where(Membership.user_id == user.id)
        .order_by(Organization.name)
    ).all()
    return MeOut(
        id=user.id,
        email=user.email,
        display_name=user.display_name,
        memberships=[MembershipOut(org_id=r[0], org_name=r[1], role=r[2]) for r in rows],
    )


@router.post("/register", response_model=MeOut, status_code=status.HTTP_201_CREATED)
def register(body: RegisterIn, request: Request, response: Response, db: DbSession) -> MeOut:
    settings = get_settings()
    enforce(db, "register", client_ip(request))
    if not settings.allow_registration:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Registration is disabled")
    if len(body.password) < settings.min_password_length:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            f"Password must be at least {settings.min_password_length} characters",
        )
    email = body.email.lower()
    org = Organization(
        id=uuid.uuid4(), name=(body.org_name or f"{body.display_name}'s studio").strip()
    )
    user = User(
        id=uuid.uuid4(),
        email=email,
        password_hash=hash_password(body.password),
        display_name=body.display_name.strip(),
    )
    db.add_all([org, user])
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status.HTTP_409_CONFLICT, "An account with this e-mail already exists"
        ) from None
    db.add(Membership(org_id=org.id, user_id=user.id, role="owner"))
    _start_session(db, response, user.id)
    audit(db, "user.register", org_id=org.id, actor=user.id, object_type="user", object_id=user.id)
    db.commit()
    return _me(db, user)


@router.post("/login", response_model=MeOut)
def login(body: LoginIn, request: Request, response: Response, db: DbSession) -> MeOut:
    email = body.email.lower()
    ip = client_ip(request)
    enforce(db, "auth.any", ip)
    keys = [f"email:{email}", f"ip:{ip}"]
    for k in keys:
        login_limiter.raise_if_blocked(db, k)
    user = db.scalar(select(User).where(User.email == email))
    ok = verify_password(body.password, user.password_hash if user else None)
    if not (ok and user and user.is_active):
        for k in keys:
            login_limiter.record_failure(db, k)
        audit(db, "user.login", actor=user.id if user else None, decision="deny")
        db.commit()
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid e-mail or password")
    login_limiter.clear(db, f"email:{email}")
    if needs_rehash(user.password_hash):
        user.password_hash = hash_password(body.password)
    # Session fixation hygiene: a token the browser already holds is retired, never promoted.
    _revoke_presented_session(db, request)
    _start_session(db, response, user.id)
    audit(db, "user.login", actor=user.id, object_type="user", object_id=user.id)
    db.commit()
    return _me(db, user)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(request: Request, response: Response, db: DbSession) -> None:
    token = request.cookies.get(SESSION_COOKIE)
    if token:
        db.execute(
            update(UserSession)
            .where(UserSession.token_hash == token_hash(token), UserSession.revoked_at.is_(None))
            .values(revoked_at=datetime.now(UTC))
        )
        db.commit()
    response.delete_cookie(SESSION_COOKIE, path="/")


@router.get("/me", response_model=MeOut)
def me(user: CurrentUser, db: DbSession) -> MeOut:
    return _me(db, user)


class ProfilePatch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    display_name: ShortText


@router.patch("/me", response_model=MeOut)
def update_profile(body: ProfilePatch, user: CurrentUser, db: DbSession) -> MeOut:
    user.display_name = body.display_name
    audit(db, "user.profile_updated", actor=user.id, object_type="user", object_id=user.id)
    db.commit()
    return _me(db, user)


class PasswordChange(BaseModel):
    model_config = ConfigDict(extra="forbid")
    current_password: str = Field(max_length=128)
    new_password: str = Field(max_length=128)


@router.post("/password", status_code=status.HTTP_204_NO_CONTENT)
def change_password(
    body: PasswordChange, request: Request, user: CurrentUser, db: DbSession
) -> None:
    key = f"password-change:{user.id}"
    login_limiter.raise_if_blocked(db, key)
    if not verify_password(body.current_password, user.password_hash):
        login_limiter.record_failure(db, key)
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Current password is incorrect")
    if len(body.new_password) < get_settings().min_password_length:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            f"Password must be at least {get_settings().min_password_length} characters",
        )
    if body.new_password == body.current_password:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Choose a different password")
    user.password_hash = hash_password(body.new_password)
    # Preserve this authenticated visit; invalidate every other photographer session. (D8: also
    # noted outside the database so a restored older backup cannot revive the old sessions.)
    current_hash = token_hash(request.cookies.get(SESSION_COOKIE, ""))
    keep = db.scalar(select(UserSession.id).where(UserSession.token_hash == current_hash))
    deletion_register.note(
        db,
        "user_sessions_revoked",
        f"{user.id}__{int(datetime.now(UTC).timestamp() * 1000)}",
        data={
            "user": str(user.id),
            "before": datetime.now(UTC).isoformat(),
            "keep": str(keep) if keep else None,
        },
        best_effort=True,
    )
    db.execute(
        update(UserSession)
        .where(
            UserSession.user_id == user.id,
            UserSession.token_hash != current_hash,
            UserSession.revoked_at.is_(None),
        )
        .values(revoked_at=datetime.now(UTC))
    )
    audit(db, "user.password_changed", actor=user.id, object_type="user", object_id=user.id)
    db.commit()
    login_limiter.clear(db, key)
