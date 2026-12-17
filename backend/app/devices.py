"""Linked computers for the desktop uploader (Phase 20).

A photographer asks the portal for a one-time pairing code, types it into the desktop app, and the
app receives a bearer token. The token belongs to ONE workspace member, can only call /api/device/*
and is re-checked on every call: the person must still be a member holding `assets.upload`.

Only SHA-256 digests of codes and tokens are stored. Neither is ever logged or audited.
"""

from __future__ import annotations

import re
import secrets
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Annotated

from fastapi import Depends, Header, HTTPException, status
from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from app import permissions
from app.deps import DbSession
from app.models import DesktopDevice, DesktopPairing, Membership, User
from app.security import new_token, token_hash

PAIRING_MINUTES = 10
DEVICE_DAYS = 90  # sliding: every use pushes it out, ...
DEVICE_MAX_DAYS = 365  # ... but never past a year from pairing
SEEN_EVERY = timedelta(minutes=5)  # last_seen_at is written at most this often
MAX_ACTIVE_PAIRINGS = 5
MAX_DEVICES_PER_MEMBER = 10
NEED = "assets.upload"

# no 0/O/1/I/L: the code is read off a screen and typed
_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"
_CODE_LEN = 10


def _now() -> datetime:
    return datetime.now(UTC)


def new_code() -> str:
    raw = "".join(secrets.choice(_ALPHABET) for _ in range(_CODE_LEN))
    return f"{raw[:5]}-{raw[5:]}"


def normalise_code(raw: str) -> str:
    return re.sub(r"[^A-Z0-9]", "", (raw or "").upper())


def _code_hash(raw: str) -> str:
    return token_hash("pair:" + normalise_code(raw))


def clean_label(raw: str | None) -> str:
    label = re.sub(r"[\x00-\x1f\x7f]", "", (raw or "")).strip()
    return (label or "Desktop computer")[:60]


class DeviceError(Exception):
    def __init__(self, status_code: int, message: str):
        super().__init__(message)
        self.status, self.message = status_code, message


def create_pairing(db: Session, member: Membership) -> tuple[str, datetime]:
    """A new code for `member`. Returns (code, expires_at); the code is not recoverable later."""
    now = _now()
    db.execute(delete(DesktopPairing).where(DesktopPairing.expires_at < now - timedelta(hours=1)))
    open_codes = db.scalars(
        select(DesktopPairing.id).where(
            DesktopPairing.org_id == member.org_id,
            DesktopPairing.user_id == member.user_id,
            DesktopPairing.used_at.is_(None),
            DesktopPairing.expires_at > now,
        )
    ).all()
    if len(open_codes) >= MAX_ACTIVE_PAIRINGS:
        raise DeviceError(429, "Several codes are already waiting. Use or wait for one to expire.")
    n_devices = len(
        db.scalars(
            select(DesktopDevice.id).where(
                DesktopDevice.org_id == member.org_id,
                DesktopDevice.user_id == member.user_id,
                DesktopDevice.revoked_at.is_(None),
                DesktopDevice.expires_at > now,
            )
        ).all()
    )
    if n_devices >= MAX_DEVICES_PER_MEMBER:
        raise DeviceError(409, "Too many computers are linked. Remove one you no longer use first.")
    code = new_code()
    expires = now + timedelta(minutes=PAIRING_MINUTES)
    db.add(
        DesktopPairing(
            org_id=member.org_id,
            user_id=member.user_id,
            code_hash=_code_hash(code),
            expires_at=expires,
        )
    )
    return code, expires


def redeem(
    db: Session, code: str, label: str | None, client_version: str | None
) -> tuple[DesktopDevice, str] | None:
    """Spend a code. Returns (device, token) - the token exists only in this return value - or None
    for any code that is wrong, used or expired (the caller answers all of them the same way)."""
    now = _now()
    # one atomic spend: two computers racing for the same code cannot both win
    row = db.execute(
        update(DesktopPairing)
        .where(
            DesktopPairing.code_hash == _code_hash(code),
            DesktopPairing.used_at.is_(None),
            DesktopPairing.expires_at > now,
        )
        .values(used_at=now)
        .returning(DesktopPairing.org_id, DesktopPairing.user_id)
    ).first()
    if row is None:
        return None
    token = new_token()
    device = DesktopDevice(
        org_id=row.org_id,
        user_id=row.user_id,
        label=clean_label(label),
        token_hash=token_hash(token),
        client_version=(client_version or "")[:40] or None,
        last_seen_at=now,
        expires_at=now + timedelta(days=DEVICE_DAYS),
    )
    db.add(device)
    db.flush()
    return device, token


@dataclass
class DeviceContext:
    device: DesktopDevice
    user: User


def _unauth() -> HTTPException:
    return HTTPException(
        status.HTTP_401_UNAUTHORIZED,
        "This computer is not linked (any more). Link it again from the portal.",
        headers={"WWW-Authenticate": "Bearer"},
    )


def device_context(
    db: DbSession, authorization: Annotated[str | None, Header()] = None
) -> DeviceContext:
    """The linked computer behind a bearer token. Cookies are never read here, and this is the only
    dependency that reads a bearer token, so a device can reach nothing outside /api/device."""
    scheme, _, token = (authorization or "").partition(" ")
    if scheme.lower() != "bearer" or not token.strip():
        raise _unauth()
    now = _now()
    device = db.scalar(
        select(DesktopDevice).where(
            DesktopDevice.token_hash == token_hash(token.strip()),
            DesktopDevice.revoked_at.is_(None),
            DesktopDevice.expires_at > now,
        )
    )
    if device is None:
        raise _unauth()
    user = db.get(User, device.user_id)
    member = db.scalar(
        select(Membership).where(
            Membership.org_id == device.org_id, Membership.user_id == device.user_id
        )
    )
    if (
        user is None
        or not user.is_active
        or member is None
        or not permissions.has_perm(member.role, member.permissions, NEED)
    ):
        raise _unauth()  # left the workspace or lost the permission: the computer stops at once
    if device.last_seen_at is None or now - device.last_seen_at > SEEN_EVERY:
        device.last_seen_at = now
        device.expires_at = min(
            now + timedelta(days=DEVICE_DAYS), device.created_at + timedelta(days=DEVICE_MAX_DAYS)
        )
        db.commit()
    return DeviceContext(device=device, user=user)


CurrentDevice = Annotated[DeviceContext, Depends(device_context)]


def revoke(db: Session, device: DesktopDevice) -> bool:
    if device.revoked_at is not None:
        return False
    device.revoked_at = _now()
    return True


def revoke_all_for_user(db: Session, user_id: uuid.UUID) -> int:
    """Every computer of this person stops working (their password changed)."""
    return db.execute(
        update(DesktopDevice)
        .where(DesktopDevice.user_id == user_id, DesktopDevice.revoked_at.is_(None))
        .values(revoked_at=_now())
    ).rowcount


def sweep(db: Session) -> dict[str, int]:
    """Housekeeping for the worker: spent / expired codes and long-dead computers go away."""
    now = _now()
    codes = db.execute(
        delete(DesktopPairing).where(DesktopPairing.expires_at < now - timedelta(hours=1))
    ).rowcount
    gone = db.execute(
        delete(DesktopDevice).where(
            (DesktopDevice.expires_at < now - timedelta(days=30))
            | (DesktopDevice.revoked_at < now - timedelta(days=30))
        )
    ).rowcount
    db.commit()
    return {"codes": codes, "devices": gone}
