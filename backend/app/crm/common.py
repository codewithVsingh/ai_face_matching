"""Small helpers every CRM route shares: the permission gate, text cleaning, settings and audit."""

from __future__ import annotations

import re
import uuid

from fastapi import HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from app import permissions
from app.audit import audit
from app.billing import entitlements
from app.deps import CurrentUser, DbSession, load_membership
from app.models import CrmSettings, Event, Membership, Organization, User

_WS = re.compile(r"[ \t\f\v]+")


def gate(db: Session, user: User, org_id: uuid.UUID, perm: str) -> Membership:
    """The caller's membership if they hold `perm` in this workspace. Outsiders get 404, members
    without the permission 403. Event-scoped roles can never hold a CRM permission."""
    return load_membership(db, user, org_id, perm=perm)


# removing something, or sending money back, is never refused
_ALWAYS = ("/erase", "/void", "/archive", "/refund", "/gateway/remove", "/enquiry/replace", "/enquiry")


def plan_writes(request: Request, user: CurrentUser, db: DbSession) -> None:
    """22.5, on every CRM router: making or changing needs a plan with the CRM; reading and deleting
    do not. Runs after membership is established, so an outsider still learns nothing (404)."""
    if request.method not in ("POST", "PUT", "PATCH") or request.url.path.endswith(_ALWAYS):
        return
    org_id = request.path_params.get("org_id")
    if org_id is None:  # the two routes under an event
        event = db.get(Event, _uuid(request.path_params.get("event_id")))
        org_id = event.org_id if event else None
    org_id = _uuid(org_id)
    if org_id is None or db.scalar(
        select(Membership.org_id).where(Membership.org_id == org_id, Membership.user_id == user.id)
    ) is None:
        return  # the route itself answers
    entitlements.require_feature(db, db.get(Organization, org_id), "crm")


def _uuid(value) -> uuid.UUID | None:
    try:
        return value if isinstance(value, uuid.UUID) else uuid.UUID(str(value))
    except ValueError:
        return None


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
