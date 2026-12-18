"""Phase 25: the studio's gallery access settings (view PIN, download PIN, expiry, view-only).

One read and one write. Who may use them: the members who may switch downloads on a link
(`links.download_toggle`), because a PIN and view-only are part of the same decision. The PINs are
shown to those members only (the gallery list leaves them out for everybody else)."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel, Field

from app import gallery_access
from app.audit import audit
from app.deps import CurrentUser, DbSession, load_event
from app.models import Event

router = APIRouter(prefix="/api", tags=["gallery-access"])

_NEED = "links.download_toggle"


class AccessOut(BaseModel):
    view_pin: str | None
    download_pin: str | None
    gallery_expires_at: datetime | None
    view_only: bool


class AccessPatch(BaseModel):
    # present = change it; null or blank = remove the PIN / the date
    view_pin: str | None = Field(default=None, max_length=16)
    download_pin: str | None = Field(default=None, max_length=16)
    gallery_expires_at: datetime | None = None
    view_only: bool | None = None


def access_out(event: Event) -> AccessOut:
    return AccessOut(
        view_pin=gallery_access.get_pin(event, "view"),
        download_pin=gallery_access.get_pin(event, "download"),
        gallery_expires_at=event.gallery_expires_at,
        view_only=event.view_only,
    )


@router.get("/events/{event_id}/access", response_model=AccessOut)
def get_access(event_id: uuid.UUID, user: CurrentUser, db: DbSession) -> AccessOut:
    return access_out(load_event(db, user, event_id, need=_NEED))


@router.put("/events/{event_id}/access", response_model=AccessOut)
def put_access(
    event_id: uuid.UUID, body: AccessPatch, user: CurrentUser, db: DbSession
) -> AccessOut:
    event = load_event(db, user, event_id, need=_NEED)
    changes = body.model_dump(exclude_unset=True)
    changed: list[str] = []
    for kind in ("view", "download"):
        key = f"{kind}_pin"
        if key in changes:
            try:
                gallery_access.set_pin(event, kind, changes[key])
            except ValueError as exc:
                raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from None
            changed.append(key)
    if "gallery_expires_at" in changes:
        when = changes["gallery_expires_at"]
        if when is not None:
            if when.tzinfo is None:
                raise HTTPException(
                    status.HTTP_422_UNPROCESSABLE_CONTENT,
                    "gallery_expires_at needs a time zone (e.g. ...Z)",
                )
            if when <= datetime.now(UTC):
                raise HTTPException(
                    status.HTTP_422_UNPROCESSABLE_CONTENT,
                    "The expiry date is in the past. Choose a later date, or clear it.",
                )
        event.gallery_expires_at = when
        changed.append("gallery_expires_at")
    if changes.get("view_only") is not None:
        event.view_only = changes["view_only"]
        changed.append("view_only")
    if changed:
        # the audit trail records WHAT changed, never a PIN
        audit(
            db,
            "event.access_settings",
            org_id=event.org_id,
            event_id=event.id,
            actor=user.id,
            changed=changed,
        )
    db.commit()
    return access_out(event)
