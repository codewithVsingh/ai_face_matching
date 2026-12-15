"""Staff session helpers shared by the password change and the account's session list (Phase 8)."""

from __future__ import annotations

import re
import uuid
from datetime import UTC, datetime

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app import register as deletion_register
from app.models import User, UserSession

_BROWSERS = (
    ("Edg/", "Edge"),
    ("OPR/", "Opera"),
    ("Firefox/", "Firefox"),
    ("Chrome/", "Chrome"),
    ("Safari/", "Safari"),
)
_SYSTEMS = (
    ("Windows", "Windows"),
    ("Android", "Android"),
    ("iPhone", "iPhone"),
    ("iPad", "iPad"),
    ("Mac OS X", "macOS"),
    ("Macintosh", "macOS"),
    ("CrOS", "ChromeOS"),
    ("Linux", "Linux"),
)


def label_from_user_agent(ua: str | None) -> str | None:
    """A coarse "Chrome on Windows". Only the browser family and system are kept: no version, no
    IP address, nothing that identifies a device more precisely than that."""
    if not ua:
        return None
    browser = next((name for needle, name in _BROWSERS if needle in ua), None)
    system = next((name for needle, name in _SYSTEMS if needle in ua), None)
    if not browser and not system:
        return None
    return re.sub(r"\s+", " ", f"{browser or 'Browser'} on {system or 'unknown system'}")[:60]


def revoke_session(db: Session, user: User, session_id: uuid.UUID) -> bool:
    """End one of the user's other sessions. Recorded in the D8 register so that restoring an older
    database does not bring it back."""
    s = db.scalar(
        select(UserSession).where(
            UserSession.id == session_id,
            UserSession.user_id == user.id,
            UserSession.revoked_at.is_(None),
        )
    )
    if s is None:
        return False
    deletion_register.note(
        db,
        "user_session_revoked",
        str(session_id),
        data={"user": str(user.id)},
        best_effort=True,
    )
    s.revoked_at = datetime.now(UTC)
    return True


def revoke_others(db: Session, user: User, current_session_id: uuid.UUID | None) -> int:
    deletion_register.note(
        db,
        "user_sessions_revoked",
        f"{user.id}__{int(datetime.now(UTC).timestamp() * 1000)}",
        data={
            "user": str(user.id),
            "before": datetime.now(UTC).isoformat(),
            "keep": str(current_session_id) if current_session_id else None,
        },
        best_effort=True,
    )
    conds = [UserSession.user_id == user.id, UserSession.revoked_at.is_(None)]
    if current_session_id:
        conds.append(UserSession.id != current_session_id)
    return db.execute(
        update(UserSession).where(*conds).values(revoked_at=datetime.now(UTC))
    ).rowcount
