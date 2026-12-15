"""Personal settings (Phase 8): active sessions, preferences, support entry points. Reuses the
existing authentication; nothing here weakens it."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import APIRouter, HTTPException, Request, status
from pydantic import BaseModel, ConfigDict, field_validator
from sqlalchemy import select

from app import mailer, sessions
from app.audit import audit
from app.config import get_settings
from app.deps import SESSION_COOKIE, CurrentUser, DbSession
from app.models import UserSession
from app.notifications import CATEGORIES, EMAIL_DEFAULTS
from app.security import token_hash

router = APIRouter(tags=["account-settings"])


class SessionOut(BaseModel):
    id: uuid.UUID
    label: str
    created_at: datetime
    expires_at: datetime
    current: bool


def _current_session_id(db, user, request: Request) -> uuid.UUID | None:
    token = request.cookies.get(SESSION_COOKIE)
    if not token:
        return None
    return db.scalar(
        select(UserSession.id).where(
            UserSession.token_hash == token_hash(token), UserSession.user_id == user.id
        )
    )


@router.get("/api/account/sessions", response_model=list[SessionOut])
def list_sessions(request: Request, user: CurrentUser, db: DbSession) -> list[SessionOut]:
    now = datetime.now(UTC)
    current = _current_session_id(db, user, request)
    rows = db.scalars(
        select(UserSession)
        .where(
            UserSession.user_id == user.id,
            UserSession.revoked_at.is_(None),
            UserSession.expires_at > now,
        )
        .order_by(UserSession.created_at.desc())
    ).all()
    return [
        SessionOut(
            id=s.id,
            label=s.label or "Unknown browser",
            created_at=s.created_at,
            expires_at=s.expires_at,
            current=s.id == current,
        )
        for s in rows
    ]


@router.delete("/api/account/sessions/{session_id}", status_code=status.HTTP_204_NO_CONTENT)
def end_session(session_id: uuid.UUID, request: Request, user: CurrentUser, db: DbSession) -> None:
    if session_id == _current_session_id(db, user, request):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Use Sign out to end this session.")
    if not sessions.revoke_session(db, user, session_id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Session not found")
    audit(db, "user.session_revoked", actor=user.id, object_type="session", object_id=session_id)
    db.commit()


@router.post("/api/account/sessions/revoke-others")
def end_other_sessions(request: Request, user: CurrentUser, db: DbSession) -> dict[str, int]:
    n = sessions.revoke_others(db, user, _current_session_id(db, user, request))
    audit(
        db, "user.sessions_revoked", actor=user.id, object_type="user", object_id=user.id, count=n
    )
    db.commit()
    return {"revoked": n}


# ---- preferences -------------------------------------------------------------------------------
class PreferencesOut(BaseModel):
    notifications: dict[str, bool]
    email: dict[str, bool]  # per category: also send me an e-mail copy
    email_configured: bool  # false = this installation cannot send e-mail yet (the copy is inert)
    timezone: str | None
    categories: dict[str, str]


class PreferencesPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    notifications: dict[str, bool] | None = None
    email: dict[str, bool] | None = None
    timezone: str | None = None

    @field_validator("notifications", "email")
    @classmethod
    def _cats(cls, v):
        if v is not None and set(v) - set(CATEGORIES):
            raise ValueError("Unknown notification category")
        return v

    @field_validator("timezone")
    @classmethod
    def _tz(cls, v):
        v = (v or "").strip()
        if v:
            try:
                ZoneInfo(v)
            except (ZoneInfoNotFoundError, ValueError, OSError):
                raise ValueError("Unknown time zone") from None
        return v


def _prefs_out(user) -> PreferencesOut:
    p = user.preferences or {}
    notes = {c: p.get("notifications", {}).get(c, True) for c in CATEGORIES}
    mails = {c: p.get("email", {}).get(c, EMAIL_DEFAULTS.get(c, True)) for c in CATEGORIES}
    return PreferencesOut(
        notifications=notes,
        email=mails,
        email_configured=mailer.configured(),
        timezone=p.get("timezone"),
        categories=CATEGORIES,
    )


@router.get("/api/account/preferences", response_model=PreferencesOut)
def get_preferences(user: CurrentUser) -> PreferencesOut:
    return _prefs_out(user)


@router.patch("/api/account/preferences", response_model=PreferencesOut)
def patch_preferences(body: PreferencesPatch, user: CurrentUser, db: DbSession) -> PreferencesOut:
    prefs = dict(user.preferences or {})
    changes = body.model_dump(exclude_unset=True)
    if "notifications" in changes:
        prefs["notifications"] = {**prefs.get("notifications", {}), **changes["notifications"]}
    if "email" in changes:
        prefs["email"] = {**prefs.get("email", {}), **changes["email"]}
    if "timezone" in changes:
        if changes["timezone"]:
            prefs["timezone"] = changes["timezone"]
        else:
            prefs.pop("timezone", None)
    user.preferences = prefs
    db.commit()
    return _prefs_out(user)


# ---- support ---------------------------------------------------------------------------------------
@router.get("/api/support")
def support(user: CurrentUser) -> dict:
    """What help channels actually exist. Nothing is claimed that is not configured."""
    email = get_settings().support_email.strip()
    return {
        "configured": bool(email),
        "email": email or None,
        "message": None
        if email
        else "No support e-mail is configured for this installation yet. "
        "The guides on this page work without it.",
    }
