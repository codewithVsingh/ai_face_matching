"""Small helpers every CRM route shares: the permission gate, text cleaning, settings and audit."""

from __future__ import annotations

import re
import uuid

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from app import permissions
from app.audit import audit
from app.deps import load_membership
from app.models import CrmSettings, Membership, User

_WS = re.compile(r"[ \t\f\v]+")


def gate(db: Session, user: User, org_id: uuid.UUID, perm: str) -> Membership:
    """The caller's membership if they hold `perm` in this workspace. Outsiders get 404, members
    without the permission 403. Event-scoped roles can never hold a CRM permission."""
    return load_membership(db, user, org_id, perm=perm)


def holds(m: Membership, perm: str) -> bool:
    return permissions.has_perm(m.role, m.permissions, perm)


def line(value: str | None, limit: int) -> str:
    """One line of plain text: whitespace collapsed, control characters removed, shortened."""
    text = "".join(ch if ch >= " " and ch != "\x7f" else " " for ch in (value or ""))
    return " ".join(text.split())[:limit]


def block(value: str | None, limit: int) -> str:
    """Several lines of plain text: line breaks kept, control characters removed, trailing space trimmed."""
    text = (value or "").replace("\r\n", "\n").replace("\r", "\n")
    text = "".join(ch for ch in text if ch == "\n" or (ch >= " " and ch != "\x7f"))
    return "\n".join(_WS.sub(" ", ln).rstrip() for ln in text.split("\n")).strip()[:limit]


def opt_line(value: str | None, limit: int) -> str | None:
    return line(value, limit) or None


def opt_block(value: str | None, limit: int) -> str | None:
    return block(value, limit) or None


def settings_of(db: Session, org_id: uuid.UUID, *, lock: bool = False) -> CrmSettings:
    q = select(CrmSettings).where(CrmSettings.org_id == org_id)
    if lock:
        q = q.with_for_update()
    row = db.scalar(q)
    if row is None:
        # two first requests can arrive together (the settings page asks for several things at once):
        # the insert is idempotent, then whoever lost the race reads the winner's row
        db.execute(pg_insert(CrmSettings).values(org_id=org_id).on_conflict_do_nothing())
        row = db.scalar(q)
    return row


def log(db: Session, user: User, org_id: uuid.UUID, action: str, obj_type: str, obj_id, **meta) -> None:
    """Audit with ids and counts only: never a name, address, message or amount."""
    audit(
        db,
        action,
        org_id=org_id,
        actor=user.id,
        object_type=obj_type,
        object_id=obj_id,
        **meta,
    )


def not_found(what: str) -> HTTPException:
    return HTTPException(status.HTTP_404_NOT_FOUND, f"{what} not found")


def conflict(message: str) -> HTTPException:
    return HTTPException(status.HTTP_409_CONFLICT, message)


def invalid(message: str) -> HTTPException:
    return HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, message)
