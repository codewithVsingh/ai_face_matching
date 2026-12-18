"""Linked computers (Phase 20): the portal side that pairs and revokes them, and the small surface
the desktop uploader may call with its bearer token.

The upload routes here are thin: they check that the event / session belongs to the computer's own
workspace and then run the very same functions the browser uses, so quota, duplicate detection,
malware scanning, image policy and auditing stay one code path. Nothing here ever returns a token,
a pairing code (after it was shown) or a signed URL to anyone but the computer that asked.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Header, HTTPException, Query, Request, Response, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select

from app import devices, outbox
from app.api import uploads as up
from app.audit import audit
from app.billing import entitlements
from app.deps import CurrentUser, DbSession, load_event, load_membership
from app.models import (
    UPLOAD_ACTIVE_STATES,
    Album,
    DesktopDevice,
    Event,
    Folder,
    MediaAsset,
    MessageUsage,
    Organization,
    UploadSession,
    User,
)
from app.ratelimit import client_ip, enforce

router = APIRouter(prefix="/api", tags=["devices"])
NO_STORE = {"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"}


# ---- portal (cookie session): pair and revoke ---------------------------------------------------
class PairingOut(BaseModel):
    code: str
    expires_at: datetime


class DeviceOut(BaseModel):
    id: uuid.UUID
    label: str
    owner_name: str
    mine: bool
    client_version: str | None
    created_at: datetime
    last_seen_at: datetime | None
    expires_at: datetime
    revoked_at: datetime | None


def _device_out(d: DesktopDevice, owner: str, mine: bool) -> DeviceOut:
    return DeviceOut(
        id=d.id,
        label=d.label,
        owner_name=owner,
        mine=mine,
        client_version=d.client_version,
        created_at=d.created_at,
        last_seen_at=d.last_seen_at,
        expires_at=d.expires_at,
        revoked_at=d.revoked_at,
    )


@router.post(
    "/workspaces/{org_id}/devices/pairings",
    response_model=PairingOut,
    status_code=status.HTTP_201_CREATED,
)
def create_pairing(org_id: uuid.UUID, response: Response, user: CurrentUser, db: DbSession):
    response.headers.update(NO_STORE)
    member = load_membership(db, user, org_id, perm=devices.NEED)
    entitlements.require_feature(db, db.get(Organization, org_id), "desktop")
    enforce(db, "device.create", str(user.id))
    try:
        code, expires = devices.create_pairing(db, member)
    except devices.DeviceError as exc:
        raise HTTPException(exc.status, exc.message, headers=NO_STORE) from None
    audit(db, "device.pairing_created", org_id=org_id, actor=user.id)  # never the code
    db.commit()
    return PairingOut(code=code, expires_at=expires)


@router.get("/workspaces/{org_id}/devices", response_model=list[DeviceOut])
def list_devices(org_id: uuid.UUID, response: Response, user: CurrentUser, db: DbSession):
    response.headers.update(NO_STORE)
    member = load_membership(db, user, org_id)
    q = (
        select(DesktopDevice, User.display_name)
        .join(User, User.id == DesktopDevice.user_id)
        .where(DesktopDevice.org_id == org_id, DesktopDevice.revoked_at.is_(None))
        .order_by(DesktopDevice.created_at.desc())
    )
    if member.role not in ("owner", "admin"):
        q = q.where(DesktopDevice.user_id == user.id)  # everyone else sees only their own
    return [
        _device_out(d, name or "", d.user_id == user.id) for d, name in db.execute(q).all()
    ]


@router.delete("/workspaces/{org_id}/devices/{device_id}", status_code=status.HTTP_204_NO_CONTENT)
def revoke_device(org_id: uuid.UUID, device_id: uuid.UUID, user: CurrentUser, db: DbSession):
    member = load_membership(db, user, org_id)
    d = db.scalar(
        select(DesktopDevice).where(DesktopDevice.id == device_id, DesktopDevice.org_id == org_id)
    )
    if d is None or (d.user_id != user.id and member.role not in ("owner", "admin")):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Computer not found")
    if devices.revoke(db, d):
        audit(
            db,
            "device.revoked",
            org_id=org_id,
            actor=user.id,
            object_type="desktop_device",
            object_id=d.id,
        )
    db.commit()


# ---- the computer itself (bearer token) ---------------------------------------------------------
class PairIn(BaseModel):
    code: str = Field(min_length=6, max_length=40)
    label: str | None = Field(default=None, max_length=120)
    client_version: str | None = Field(default=None, max_length=40)


class PairOut(BaseModel):
    token: str
    device_id: uuid.UUID
    workspace_name: str
    user_name: str


@router.post("/device/pair", response_model=PairOut)
def pair(body: PairIn, request: Request, response: Response, db: DbSession):
    """Public: the one-time code is the credential. Wrong, used and expired codes all answer the
    same way, and the per-address limit makes guessing a ten-character code hopeless."""
    response.headers.update(NO_STORE)
    enforce(db, "device.pair", client_ip(request))
    got = devices.redeem(db, body.code, body.label, body.client_version)
    if got is None:
        db.rollback()
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            "That code is not valid. Make a new one in the portal.",
            headers=NO_STORE,
        )
    device, token = got
    org = db.get(Organization, device.org_id)
    user = db.get(User, device.user_id)
    audit(
        db,
        "device.linked",
        org_id=device.org_id,
        actor=device.user_id,
        object_type="desktop_device",
        object_id=device.id,
    )
    db.commit()
    return PairOut(
        token=token,
        device_id=device.id,
        workspace_name=org.name if org else "",
        user_name=(user.display_name if user else "") or "",
    )


class MeOut(BaseModel):
    device_id: uuid.UUID
    label: str
    workspace_id: uuid.UUID
    workspace_name: str
    user_name: str


@router.get("/device/me", response_model=MeOut)
def me(ctx: devices.CurrentDevice, response: Response, db: DbSession):
    response.headers.update(NO_STORE)
    enforce(db, "device.call", str(ctx.device.id))
    org = db.get(Organization, ctx.device.org_id)
    return MeOut(
        device_id=ctx.device.id,
        label=ctx.device.label,
        workspace_id=ctx.device.org_id,
        workspace_name=org.name if org else "",
        user_name=ctx.user.display_name or "",
    )


class FolderBrief(BaseModel):
    id: uuid.UUID
    parent_id: uuid.UUID | None
    name: str
    depth: int


class AlbumBrief(BaseModel):
    id: uuid.UUID
    title: str
    folders: list[FolderBrief] = []


class EventBrief(BaseModel):
    id: uuid.UUID
    name: str
    event_date: str | None
    albums: list[AlbumBrief] = []


@router.get("/device/events", response_model=list[EventBrief])
def my_events(ctx: devices.CurrentDevice, response: Response, db: DbSession):
    """Active events this person may upload to, with their albums and folders (to assign a folder)."""
    response.headers.update(NO_STORE)
    enforce(db, "device.call", str(ctx.device.id))
    out: list[EventBrief] = []
    events = db.scalars(
        select(Event)
        .where(Event.org_id == ctx.device.org_id, Event.state == "active")
        .order_by(Event.created_at.desc())
        .limit(500)
    ).all()
    for ev in events:
        try:
            load_event(db, ctx.user, ev.id, need=devices.NEED)
        except HTTPException:
            continue  # an assigned-events-only member sees only their events
        albums = db.scalars(
            select(Album).where(Album.event_id == ev.id).order_by(Album.position, Album.title)
        ).all()
        folders = db.scalars(
            select(Folder).where(Folder.event_id == ev.id).order_by(Folder.depth, Folder.name)
        ).all()
        by_album: dict[uuid.UUID, list[FolderBrief]] = {}
        for f in folders:
            by_album.setdefault(f.album_id, []).append(
                FolderBrief(id=f.id, parent_id=f.parent_id, name=f.name, depth=f.depth)
            )
        out.append(
            EventBrief(
                id=ev.id,
                name=ev.name,
                event_date=ev.event_date.isoformat() if ev.event_date else None,
                albums=[
                    AlbumBrief(id=a.id, title=a.title, folders=by_album.get(a.id, []))
                    for a in albums
                ],
            )
        )
    return out


def _event(db, ctx: devices.DeviceContext, event_id: uuid.UUID) -> Event:
    ev = load_event(db, ctx.user, event_id, need=devices.NEED)
    if ev.org_id != ctx.device.org_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Event not found", headers=NO_STORE)
    return ev


def _session(db, ctx: devices.DeviceContext, session_id: uuid.UUID) -> UploadSession:
    s = db.get(UploadSession, session_id)
    if s is None or s.org_id != ctx.device.org_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Upload not found", headers=NO_STORE)
    return s


class ReconcileItem(BaseModel):
    sha256: str = Field(pattern=r"^[0-9a-fA-F]{64}$")
    size: int = Field(gt=0, le=2**40)


class ReconcileIn(BaseModel):
    items: list[ReconcileItem] = Field(min_length=1, max_length=500)


class ReconcileResult(BaseModel):
    sha256: str
    status: str  # uploaded | in_trash | in_progress | missing


class ReconcileOut(BaseModel):
    results: list[ReconcileResult]


@router.post("/device/events/{event_id}/reconcile", response_model=ReconcileOut)
def reconcile(
    event_id: uuid.UUID,
    body: ReconcileIn,
    ctx: devices.CurrentDevice,
    response: Response,
    db: DbSession,
):
    """Which of these files does THIS event already hold? Asked by content hash, answered only for
    the files listed: it never lists the event's other photos."""
    response.headers.update(NO_STORE)
    enforce(db, "device.call", str(ctx.device.id))
    ev = _event(db, ctx, event_id)
    wanted = {i.sha256.lower() for i in body.items}
    live: dict[str, bool] = {}  # hash -> is in trash
    for sha, deleted in db.execute(
        select(MediaAsset.sha256, MediaAsset.deleted_at).where(
            MediaAsset.event_id == ev.id, MediaAsset.sha256.in_(wanted)
        )
    ).all():
        live[sha] = deleted is not None
    pending = {
        h.lower()
        for (h,) in db.execute(
            select(UploadSession.declared_sha256).where(
                UploadSession.event_id == ev.id,
                UploadSession.state.in_(UPLOAD_ACTIVE_STATES),
                UploadSession.declared_sha256.in_(wanted),
            )
        ).all()
        if h
    }
    results = []
    for i in body.items:
        h = i.sha256.lower()
        if h in live:
            st = "in_trash" if live[h] else "uploaded"
        elif h in pending:
            st = "in_progress"
        else:
            st = "missing"
        results.append(ReconcileResult(sha256=h, status=st))
    return ReconcileOut(results=results)


@router.post(
    "/device/events/{event_id}/uploads",
    response_model=up.UploadOut,
    status_code=status.HTTP_201_CREATED,
)
def create_upload(
    event_id: uuid.UUID,
    body: up.UploadCreate,
    response: Response,
    ctx: devices.CurrentDevice,
    db: DbSession,
    registry: up.Registry,
    idempotency_key: Annotated[str, Header(alias="Idempotency-Key")],
):
    ev = _event(db, ctx, event_id)
    entitlements.require_feature(db, db.get(Organization, ev.org_id), "desktop")
    return up.create_upload(ev.id, body, response, ctx.user, db, registry, idempotency_key)


@router.get("/device/events/{event_id}/uploads", response_model=list[up.UploadOut])
def list_uploads(
    event_id: uuid.UUID,
    response: Response,
    ctx: devices.CurrentDevice,
    db: DbSession,
    active: Annotated[bool, Query()] = True,
    limit: Annotated[int, Query(ge=1, le=200)] = 100,
):
    ev = _event(db, ctx, event_id)
    return up.list_uploads(ev.id, response, ctx.user, db, active, limit)


@router.get("/device/uploads/{session_id}", response_model=up.UploadOut)
def get_upload(
    session_id: uuid.UUID,
    response: Response,
    ctx: devices.CurrentDevice,
    db: DbSession,
    registry: up.Registry,
):
    _session(db, ctx, session_id)
    return up.get_upload(session_id, response, ctx.user, db, registry)


@router.post("/device/uploads/{session_id}/urls", response_model=up.UploadOut)
def renew_urls(
    session_id: uuid.UUID,
    body: up.UrlRequest,
    response: Response,
    ctx: devices.CurrentDevice,
    db: DbSession,
    registry: up.Registry,
):
    _session(db, ctx, session_id)
    return up.renew_urls(session_id, body, response, ctx.user, db, registry)


@router.post("/device/uploads/{session_id}/complete", response_model=up.UploadOut)
def complete_upload(
    session_id: uuid.UUID,
    response: Response,
    ctx: devices.CurrentDevice,
    db: DbSession,
    registry: up.Registry,
):
    _session(db, ctx, session_id)
    return up.complete_upload(session_id, response, ctx.user, db, registry)


@router.post("/device/uploads/{session_id}/cancel", response_model=up.UploadOut)
def cancel_upload(
    session_id: uuid.UUID,
    response: Response,
    ctx: devices.CurrentDevice,
    db: DbSession,
    registry: up.Registry,
):
    _session(db, ctx, session_id)
    return up.cancel_upload(session_id, response, ctx.user, db, registry)


class CullIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    photos: int = Field(ge=1, le=200_000)


@router.post("/device/cull")
def take_cull_allowance(body: CullIn, ctx: devices.CurrentDevice, response: Response, db: DbSession) -> dict:
    """22.5: the desktop app asks before it culls a folder, and the photos are counted for the month.
    Culling itself runs on the studio's computer, so this is a meter, not a lock."""
    response.headers.update(NO_STORE)
    enforce(db, "device.call", str(ctx.device.id))
    org = db.get(Organization, ctx.device.org_id, with_for_update=True)
    entitlements.require_feature(db, org, "desktop")
    limit = entitlements.effective(db, org).cull_allowance
    month = outbox.month_of(datetime.now(UTC))
    row = db.get(MessageUsage, (org.id, month, "cull"))
    used = row.count if row else 0
    if limit is not None and used + body.photos > limit:
        raise entitlements.PlanLimit(
            "plan_limit",
            f"Your plan culls {limit:,} photos a month and {max(limit - used, 0):,} are left. "
            "A larger plan has more.",
            what="cull", limit=limit, used=used,
        )
    if row is None:
        db.add(MessageUsage(org_id=org.id, month=month, channel="cull", count=body.photos))
    else:
        row.count = used + body.photos
    db.commit()
    return {"allowed": True, "used": used + body.photos, "limit": limit}
