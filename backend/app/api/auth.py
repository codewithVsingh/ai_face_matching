from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Request, Response, status
from pydantic import BaseModel, ConfigDict, EmailStr, Field, StringConstraints
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError

from app import account, permissions, team
from app.api.account_mail import send_verification
from app.api.account_security import check_code
from app.audit import audit
from app.billing import entitlements
from app.billing import service as billing_service
from app.config import get_settings
from app.deps import SESSION_COOKIE, CurrentUser, DbSession
from app.models import Membership, Organization, User, UserSession
from app.ratelimit import client_ip, enforce, login_limiter
from app.security import hash_password, needs_rehash, new_token, token_hash, verify_password
from app.sessions import label_from_user_agent

router = APIRouter(prefix="/api/auth", tags=["auth"])

ShortText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]


class RegisterIn(BaseModel):
    email: EmailStr
    password: str = Field(max_length=128)
    display_name: ShortText
    org_name: ShortText | None = None
    # Phase 8: what kind of account this is, and (optionally) the invitation being accepted. With
    # an invitation the person joins that workspace and no workspace of their own is created.
    account_type: Literal["photographer", "studio", "organizer"] = "photographer"
    invite_token: str | None = Field(default=None, max_length=200)


class LoginIn(BaseModel):
    email: EmailStr
    password: str = Field(max_length=128)
    code: str | None = Field(default=None, max_length=20)  # one-time code, when the account uses them


class MembershipOut(BaseModel):
    org_id: uuid.UUID
    org_name: str
    role: str
    role_label: str = ""
    onboarding_status: str = "completed"
    logo_url: str | None = None
    capabilities: list[str] = []
    deletion_due_at: datetime | None = None
    features: list[str] = []  # 22.5: what the workspace's plan includes


class MeOut(BaseModel):
    id: uuid.UUID
    email: str
    display_name: str
    memberships: list[MembershipOut]
    account_type: str | None = None
    can_create_workspace: bool = False
    timezone: str | None = None
    email_verified: bool = False
    is_platform_admin: bool = False
    deletion_due_at: datetime | None = None
    totp_enabled: bool = False


def _start_session(
    db, response: Response, user_id: uuid.UUID, request: Request | None = None
) -> None:
    settings = get_settings()
    token = new_token()
    db.add(
        UserSession(
            user_id=user_id,
            token_hash=token_hash(token),
            reauth_at=datetime.now(UTC),  # the password was just typed
            expires_at=datetime.now(UTC) + timedelta(days=settings.session_ttl_days),
            label=label_from_user_agent(request.headers.get("user-agent")) if request else None,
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
        select(Organization, Membership)
        .join(Membership, Membership.org_id == Organization.id)
        .where(Membership.user_id == user.id)
        .order_by(Membership.created_at, Organization.name)
    ).all()
    return MeOut(
        id=user.id,
        email=user.email,
        display_name=user.display_name,
        account_type=user.account_type,
        can_create_workspace=permissions.can_create_workspace(user.account_type),
        timezone=(user.preferences or {}).get("timezone"),
        email_verified=user.email_verified_at is not None,
        is_platform_admin=user.is_platform_admin,
        deletion_due_at=user.deletion_due_at,
        totp_enabled=user.totp_enabled_at is not None,
        memberships=[
            MembershipOut(
                org_id=o.id,
                org_name=o.name,
                role=m.role,
                role_label=permissions.ROLE_LABELS[m.role],
                onboarding_status=o.onboarding_status,
                logo_url=f"/api/workspaces/{o.id}/logo?v={o.logo_sha256[:12]}"
                if o.logo_sha256
                else None,
                capabilities=permissions.capabilities_of(m.role, m.permissions),
                deletion_due_at=o.deletion_due_at,
                features=sorted(entitlements.effective(db, o).features),
            )
            for o, m in rows
        ],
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
    invitation = None
    if body.invite_token:
        invitation = team.find_invitation(db, body.invite_token, lock=True)
        team.check_usable(invitation)
        if invitation.email != email:
            raise HTTPException(
                status.HTTP_403_FORBIDDEN,
                "This invitation was sent to a different e-mail address.",
            )
    if account.address_taken(db, email):
        raise HTTPException(status.HTTP_409_CONFLICT, "An account with this e-mail already exists")
    user = User(
        id=uuid.uuid4(),
        email=email,
        password_hash=hash_password(body.password),
        display_name=body.display_name.strip(),
        account_type=None if invitation is not None else body.account_type,
    )
    org = None
    if invitation is None:
        org = Organization(
            id=uuid.uuid4(),
            name=(body.org_name or f"{body.display_name}'s studio").strip(),
            business_type={"photographer": "individual", "studio": "studio",
                           "organizer": "event_organizer"}[body.account_type],
            onboarding_status="pending",
        )  # fmt: skip
        db.add(org)
    db.add(user)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status.HTTP_409_CONFLICT, "An account with this e-mail already exists"
        ) from None
    if invitation is not None:
        team.accept(db, invitation, user)
    else:
        db.add(Membership(org_id=org.id, user_id=user.id, role="owner"))
        db.flush()
        billing_service.start_workspace_plan(db, org)  # Phase 22: a new workspace starts on Pinhole
    db.flush()
    send_verification(db, user)  # P14-2: a confirmation link (queued only when mail is configured)
    _start_session(db, response, user.id, request)
    audit(
        db,
        "user.register",
        org_id=org.id if org else invitation.org_id,
        actor=user.id,
        object_type="user",
        object_id=user.id,
        account_type=body.account_type,
        invited=invitation is not None,
    )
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
    if user.totp_enabled_at is not None:
        if not body.code:  # the password was right: ask for the code (not counted as a failure)
            raise HTTPException(
                status.HTTP_401_UNAUTHORIZED,
                {"code": "totp_required", "message": "Enter the code from your authenticator app."},
            )
        if not check_code(user, body.code):
            for k in keys:
                login_limiter.record_failure(db, k)
            audit(db, "user.login", actor=user.id, decision="deny")
            db.commit()
            raise HTTPException(
                status.HTTP_401_UNAUTHORIZED,
                {"code": "totp_invalid", "message": "That code is not right."},
            )
    login_limiter.clear(db, f"email:{email}")
    if needs_rehash(user.password_hash):
        user.password_hash = hash_password(body.password)
    # Session fixation hygiene: a token the browser already holds is retired, never promoted.
    _revoke_presented_session(db, request)
    _start_session(db, response, user.id, request)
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
    account.end_sessions(db, user.id, keep=request.state.session_id)
    audit(db, "user.password_changed", actor=user.id, object_type="user", object_id=user.id)
    db.commit()
    login_limiter.clear(db, key)
