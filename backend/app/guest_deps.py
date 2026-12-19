"""Guest authentication and the ONE definition of "which photos may this guest see".

Every guest endpoint that lists, serves, favourites, searches or downloads a photo builds its query
from `visible_asset_filter`, and every request re-validates the session, its grant and the event.
Revoking a grant therefore cuts access on the very next request. Face search only ever ranks
photos inside this set; it cannot widen it.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Annotated

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy import ColumnElement, select

from app import collections, gallery_access, leads, register
from app.billing import keepsake
from app.closed import workspace_closed
from app.deps import DbSession
from app.models import AccessGrant, Event, GuestSession, MediaAsset, ProofClient
from app.security import token_hash

GUEST_COOKIE = "afm_guest"
GUEST_COOKIE_PATH = "/api/guest"  # the browser never sends it to photographer endpoints
# what a visit may still call while the studio is asking for its details (Phase 27)
GATE_OPEN_PATHS = frozenset({"/api/guest/session", "/api/guest/corporate", "/api/guest/lead", "/api/guest/exit"})


@dataclass(frozen=True)
class GuestContext:
    session: GuestSession
    grant: AccessGrant
    event: Event


def ensure_gate_open(db) -> None:
    """D8: after a restore, guests stay out until the deletion/revocation register is reconciled.
    Unreadable register, bad records or an unavailable database also close it (fail closed)."""
    state = register.gate_state(db)
    if not state.open:
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            {
                "code": "reconciliation_pending",
                "message": "This gallery is temporarily unavailable. Please try again later.",
            },
            headers={"Retry-After": "60"},
        )


def ensure_not_paused(event: Event, grant: AccessGrant | None = None) -> None:
    """Phase 18: while the host has paused guest access nobody gets in or keeps browsing. A staff
    preview (a photographer looking at what guests see) is not a guest and keeps working."""
    if event.guest_paused_at is None or (grant is not None and grant.preview):
        return
    raise HTTPException(
        status.HTTP_503_SERVICE_UNAVAILABLE,
        {
            "code": "guest_paused",
            "message": event.guest_pause_note
            or "This gallery is paused for a moment. Please try again soon.",
        },
        headers={"Retry-After": "60"},
    )


def current_guest(request: Request, db: DbSession) -> GuestContext:
    ensure_gate_open(db)
    unauth = HTTPException(status.HTTP_401_UNAUTHORIZED, "Guest session is not valid")
    token = request.cookies.get(GUEST_COOKIE)
    if not token:
        raise unauth
    now = datetime.now(UTC)
    row = db.execute(
        select(GuestSession, AccessGrant, Event)
        .join(AccessGrant, AccessGrant.id == GuestSession.grant_id)
        .join(Event, Event.id == GuestSession.event_id)
        .where(
            GuestSession.token_hash == token_hash(token),
            GuestSession.revoked_at.is_(None),
            GuestSession.expires_at > now,
            AccessGrant.revoked_at.is_(None),
            (AccessGrant.expires_at.is_(None)) | (AccessGrant.expires_at > now),
            AccessGrant.event_id == GuestSession.event_id,
            Event.state == "active",
        )
    ).first()
    if row is None or workspace_closed(db, row[2].org_id):
        raise unauth
    ensure_not_paused(row[2], row[1])
    keepsake.ensure_open(db, row[2], preview=row[1].preview)
    gallery_access.ensure_not_expired(row[2], preview=row[1].preview)
    if request.url.path not in GATE_OPEN_PATHS and leads.gate_pending(db, row[0], row[1], row[2]):
        raise HTTPException(  # Phase 27: the studio asks for name and e-mail before the gallery opens
            status.HTTP_403_FORBIDDEN,
            {"code": "lead_gate", "message": "Please give your details to open this gallery."},
        )
    return GuestContext(session=row[0], grant=row[1], event=row[2])


Guest = Annotated[GuestContext, Depends(current_guest)]


def upload_allowed(db, ctx: GuestContext) -> bool:
    """Phase 27.1: whether this visit may add photos. The link allows it, and it is a real album or
    whole-gallery link: never a staff preview, a one-photo link or a proofing client's link."""
    g = ctx.grant
    if not g.can_upload or g.preview or g.asset_id is not None:
        return False
    return not db.scalar(select(ProofClient.id).where(ProofClient.grant_id == g.id).limit(1))


def scope_filter(
    event_id: uuid.UUID,
    album_id: uuid.UUID | None,
    collection_id: uuid.UUID | None = None,
    asset_id: uuid.UUID | None = None,
) -> list[ColumnElement[bool]]:
    """The photos a link may ever show, whatever their processing state (not hidden, not trashed,
    inside the link's album or collection, and obeying the private-collection rule)."""
    return collections.scope_clauses(event_id, album_id, collection_id, asset_id)


def visible_filter(
    event_id: uuid.UUID,
    album_id: uuid.UUID | None,
    collection_id: uuid.UUID | None = None,
    asset_id: uuid.UUID | None = None,
) -> list[ColumnElement[bool]]:
    """WHERE clauses selecting the photos a link for this event (and optional album or collection)
    may show: the scope above, and processed."""
    return [
        *scope_filter(event_id, album_id, collection_id, asset_id),
        MediaAsset.status == "ready",
    ]


def visible_asset_filter(ctx: GuestContext) -> list[ColumnElement[bool]]:
    """WHERE clauses selecting exactly the photos this guest is allowed to see."""
    return visible_filter(
        ctx.event.id, ctx.grant.album_id, ctx.grant.collection_id, ctx.grant.asset_id
    )


def load_visible_asset(db, ctx: GuestContext, asset_id: uuid.UUID) -> MediaAsset:
    """The asset, or 404 - the same answer whether it does not exist, belongs to another event,
    is hidden, is outside the link's album, or is not processed yet."""
    asset = db.scalar(
        select(MediaAsset).where(MediaAsset.id == asset_id, *visible_asset_filter(ctx))
    )
    if asset is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Photo not found")
    return asset
