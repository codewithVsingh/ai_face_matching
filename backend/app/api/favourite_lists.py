"""Phase 27.2: "e-mail me my favourites".

Three small routers:
* guest   `POST /api/guest/favorites/email`: the guest's hearts as a list, e-mailed to the address they type
  (and, only if they also tick a separate box, offered to the studio);
* public  `/api/favlist/{token}`: the e-mailed page. The link is the secret; it shows the picks (same
  watermark and visibility as the gallery, no download), lets the address owner say yes or no to a share
  with the studio, and delete the list and address;
* studio  `/api/events/{id}/favourite-lists`: the confirmed shares, a file, delete. `leads.manage`.

A list holds photo ids only: no guest, link or lead (see `app/favourites.py`)."""

from __future__ import annotations

import csv
import io
import re
import uuid
from datetime import UTC, datetime
from typing import Literal

from fastapi import APIRouter, HTTPException, Request, Response, status
from pydantic import BaseModel, ConfigDict, EmailStr
from sqlalchemy import delete, func, select

from app import (
    alerts,
    favourites,
    gallery_access,
    mailer,
    mailtext,
    mailtokens,
    outbox,
    overlay,
    watermark,
)
from app.api.assets import bytes_response, file_response
from app.api.guest import Storage
from app.audit import audit
from app.billing import keepsake
from app.closed import workspace_closed
from app.deps import CurrentUser, DbSession, load_event
from app.guest_deps import Guest, visible_asset_filter, visible_filter
from app.models import Event, Favorite, FavouriteList, MediaAsset, StorageObject
from app.proofing_export import neutralise
from app.ratelimit import client_ip, enforce
from app.storage.registry import resolve_obj

guest_router = APIRouter(prefix="/api/guest", tags=["guest"])
public_router = APIRouter(prefix="/api/favlist", tags=["favlist-public"])
staff_router = APIRouter(prefix="/api/events/{event_id}", tags=["favourite-lists"])

NOT_AVAILABLE = "This list is not available."


# ---- the guest asks for the mail ---------------------------------------------------------------
class EmailIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    email: EmailStr
    share_with_studio: bool = False


class EmailOut(BaseModel):
    """Always the same answer, whatever the address was."""

    status: str = "check_your_inbox"


@guest_router.post("/favorites/email", response_model=EmailOut, status_code=status.HTTP_202_ACCEPTED)
def email_me(body: EmailIn, ctx: Guest, request: Request, db: DbSession) -> EmailOut:
    if ctx.grant.preview:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "This is a preview: it cannot send requests or sign up.")
    if not mailer.configured():
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            {"code": "email_not_configured", "message": "E-mailing your favourites is not available here."},
        )
    if gallery_access.get_pin(ctx.event, "view") is not None:  # a mailed link would bypass the PIN
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            {"code": "email_not_available", "message": "This gallery is PIN-protected, so a list cannot be e-mailed."},
        )
    address = mailer.valid_address(str(body.email))
    if address is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "That e-mail address is not valid")
    enforce(db, "guest.favmail", f"session:{ctx.session.id}")
    enforce(db, "guest.favmail_ip", f"ip:{client_ip(request)}")
    enforce(db, "guest.favmail_address", f"addr:{address}")
    ids = list(
        db.scalars(
            select(MediaAsset.id)
            .join(Favorite, (Favorite.asset_id == MediaAsset.id) & (Favorite.guest_session_id == ctx.session.id))
            .where(*visible_asset_filter(ctx))
            .order_by(Favorite.created_at, MediaAsset.id)
            .limit(favourites.MAX_PHOTOS)
        )
    )
    if not ids:
        raise HTTPException(status.HTTP_409_CONFLICT, {"code": "no_favourites", "message": "Tap the heart on some photos first."})
    now = datetime.now(UTC)
    studio = alerts._studio_name(db, ctx.event.org_id)
    share = body.share_with_studio
    row = FavouriteList(
        org_id=ctx.event.org_id,
        event_id=ctx.event.id,
        asset_ids=[str(i) for i in ids],
        share_requested=share,
        email=address if share else None,
        notice_text=favourites.share_notice(studio) if share else None,
        created_at=now,
        expires_at=favourites.new_expiry(now),
    )
    db.add(row)
    db.flush()
    link = mailer.absolute_url(f"/f/{mailtokens.sign('favlist', row.id)}")
    subject, text = mailtext.favourites_list(ctx.event.name, studio, len(ids), link, share)
    result = outbox.enqueue(
        db, kind="guest.favourites", to_email=address, subject=subject, body=text,
        org_id=ctx.event.org_id, event_id=ctx.event.id, now=now,
    )
    if result != "queued":  # nothing was sent, so nothing is kept (the answer to the guest stays the same)
        db.delete(row)
    else:
        audit(db, "guest.favourites_email", org_id=ctx.event.org_id, event_id=ctx.event.id,
              photos=len(ids), share=share)
    db.commit()
    return EmailOut()


# ---- the e-mailed page --------------------------------------------------------------------------
def _row(db, token: str) -> FavouriteList:
    """The list for this link, or the one uniform 404 (forged, expired, deleted, anything)."""
    lid = mailtokens.verify("favlist", token)
    row = db.get(FavouriteList, lid) if lid else None
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, NOT_AVAILABLE)
    return row


def _open(db, token: str) -> tuple[FavouriteList, Event]:
    row = _row(db, token)
    event = db.get(Event, row.event_id)
    ok = (
        event is not None
        and event.state == "active"
        and event.guest_paused_at is None
        and row.expires_at > datetime.now(UTC)
        and not workspace_closed(db, event.org_id)
        and gallery_access.get_pin(event, "view") is None
    )
    if ok:
        try:
            keepsake.ensure_open(db, event)
            gallery_access.ensure_not_expired(event)
        except HTTPException:
            ok = False
    if not ok:
        raise HTTPException(status.HTTP_404_NOT_FOUND, NOT_AVAILABLE)
    return row, event


class ListPhoto(BaseModel):
    id: uuid.UUID
    thumb_url: str
    preview_url: str
    width: int | None
    height: int | None


class ListOut(BaseModel):
    event_name: str
    studio_name: str
    expires_at: datetime
    items: list[ListPhoto]
    # none: not shared; asked: the studio would get it once the address owner says yes; confirmed
    share: Literal["none", "asked", "confirmed"]
    notice: str | None


def _share_state(row: FavouriteList) -> str:
    if not row.share_requested:
        return "none"
    return "confirmed" if row.share_confirmed_at else "asked"


@public_router.get("/{token}", response_model=ListOut)
def view_list(token: str, request: Request, response: Response, db: DbSession) -> ListOut:
    enforce(db, "favlist.view", f"ip:{client_ip(request)}")
    row, event = _open(db, token)
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Robots-Tag"] = "noindex, nofollow"
    wanted = favourites.photo_ids(row)
    found = {
        a.id: a
        for a in db.scalars(
            select(MediaAsset).where(MediaAsset.id.in_(wanted), *visible_filter(event.id, None, None, None))
        )
    }
    base = f"/api/favlist/{token}/photos"
    return ListOut(
        event_name=event.name,
        studio_name=alerts._studio_name(db, event.org_id),
        expires_at=row.expires_at,
        items=[
            ListPhoto(id=i, thumb_url=f"{base}/{i}/thumb", preview_url=f"{base}/{i}/preview",
                      width=found[i].width, height=found[i].height)
            for i in wanted if i in found
        ],
        share=_share_state(row),  # type: ignore[arg-type]
        notice=row.notice_text if row.share_requested else None,
    )


@public_router.get("/{token}/photos/{asset_id}/{kind}")
def list_photo(
    token: str, asset_id: uuid.UUID, kind: Literal["thumb", "preview"], request: Request, db: DbSession, storage: Storage
) -> Response:
    enforce(db, "favlist.view", f"ip:{client_ip(request)}")
    row, event = _open(db, token)
    if asset_id not in set(favourites.photo_ids(row)):
        raise HTTPException(status.HTTP_404_NOT_FOUND, NOT_AVAILABLE)
    asset = db.scalar(select(MediaAsset).where(MediaAsset.id == asset_id, *visible_filter(event.id, None, None, None)))
    obj = (
        db.scalar(select(StorageObject).where(StorageObject.asset_id == asset.id, StorageObject.kind == kind))
        if asset is not None else None
    )
    store = resolve_obj(storage, obj) if obj is not None else None
    if obj is None or not store.exists(obj.key):
        raise HTTPException(status.HTTP_404_NOT_FOUND, NOT_AVAILABLE)
    stamp = overlay.resolve(db, event)  # the same watermark the gallery shows
    if stamp is not None:
        data = watermark.watermarked(obj.sha256, lambda: store.read_bytes(obj.key), stamp)
        return bytes_response(data, "image/jpeg")
    return file_response(storage, obj)


@public_router.post("/{token}/share", status_code=status.HTTP_204_NO_CONTENT)
def confirm_share(token: str, request: Request, db: DbSession) -> None:
    """The address owner says yes: from now the studio sees this list and address."""
    enforce(db, "favlist.act", f"ip:{client_ip(request)}")
    row, event = _open(db, token)
    if not row.share_requested:
        raise HTTPException(status.HTTP_404_NOT_FOUND, NOT_AVAILABLE)
    if row.share_confirmed_at is None:
        row.share_confirmed_at = datetime.now(UTC)
        audit(db, "favlist.share_confirmed", org_id=event.org_id, event_id=event.id)
    db.commit()


@public_router.post("/{token}/withdraw", status_code=status.HTTP_204_NO_CONTENT)
def withdraw(token: str, request: Request, db: DbSession) -> None:
    """Delete the list and any address kept with it, at any time."""
    enforce(db, "favlist.act", f"ip:{client_ip(request)}")
    row = _row(db, token)
    audit(db, "favlist.withdrawn", org_id=row.org_id, event_id=row.event_id)
    db.delete(row)
    db.commit()


# ---- the studio's side --------------------------------------------------------------------------
class SharedList(BaseModel):
    id: uuid.UUID
    email: str
    photos: int
    thumb_urls: list[str]
    notice: str | None
    shared_at: datetime


class SharedPage(BaseModel):
    total: int
    waiting_for_guest: int
    items: list[SharedList]


def _shared(db, event: Event) -> list[FavouriteList]:
    return list(
        db.scalars(
            select(FavouriteList)
            .where(FavouriteList.event_id == event.id, FavouriteList.share_confirmed_at.is_not(None))
            .order_by(FavouriteList.share_confirmed_at.desc(), FavouriteList.id)
        )
    )


def _alive(db, event_id: uuid.UUID, ids: list[uuid.UUID]) -> dict[uuid.UUID, MediaAsset]:
    if not ids:
        return {}
    return {
        a.id: a
        for a in db.scalars(select(MediaAsset).where(MediaAsset.event_id == event_id, MediaAsset.id.in_(ids), MediaAsset.deleted_at.is_(None)))
    }


@staff_router.get("/favourite-lists", response_model=SharedPage)
def shared_lists(event_id: uuid.UUID, user: CurrentUser, db: DbSession) -> SharedPage:
    event = load_event(db, user, event_id, need="leads.manage")
    rows = _shared(db, event)
    waiting = db.scalar(
        select(func.count()).select_from(FavouriteList).where(
            FavouriteList.event_id == event.id,
            FavouriteList.share_requested.is_(True),
            FavouriteList.share_confirmed_at.is_(None),
        )
    ) or 0
    items = []
    for r in rows[:200]:
        alive = _alive(db, event.id, favourites.photo_ids(r))
        ids = [i for i in favourites.photo_ids(r) if i in alive]
        items.append(
            SharedList(id=r.id, email=r.email or "", photos=len(ids),
                       thumb_urls=[f"/api/assets/{i}/thumb" for i in ids[:6]],
                       notice=r.notice_text, shared_at=r.share_confirmed_at)
        )
    return SharedPage(total=len(rows), waiting_for_guest=waiting, items=items)


@staff_router.delete("/favourite-lists/{list_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_list(event_id: uuid.UUID, list_id: uuid.UUID, user: CurrentUser, db: DbSession) -> None:
    event = load_event(db, user, event_id, need="leads.manage")
    n = db.execute(delete(FavouriteList).where(FavouriteList.id == list_id, FavouriteList.event_id == event.id)).rowcount
    if not n:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "List not found")
    audit(db, "favlist.deleted_by_studio", org_id=event.org_id, event_id=event.id, actor=user.id)
    db.commit()


@staff_router.get("/favourite-lists.csv")
def export_lists(event_id: uuid.UUID, user: CurrentUser, db: DbSession) -> Response:
    event = load_event(db, user, event_id, need="leads.manage")
    enforce(db, "analytics.read", f"user:{user.id}")
    out = io.StringIO(newline="")
    w = csv.writer(out, lineterminator="\r\n")
    w.writerow(["email", "photos", "file_names", "shared_at", "agreed_to"])
    rows = _shared(db, event)
    for r in rows:
        alive = _alive(db, event.id, favourites.photo_ids(r))
        names = [alive[i].original_filename for i in favourites.photo_ids(r) if i in alive]
        w.writerow([neutralise(r.email), len(names), neutralise("; ".join(names)),
                    r.share_confirmed_at.isoformat(timespec="minutes"), neutralise(r.notice_text)])
    slug = re.sub(r"[^a-z0-9]+", "-", event.name.lower()).strip("-")[:40] or "event"
    audit(db, "favlist.export", org_id=event.org_id, event_id=event.id, actor=user.id, rows=len(rows))
    db.commit()
    return Response(
        content=b"\xef\xbb\xbf" + out.getvalue().encode("utf-8"),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="favourite-lists-{slug}.csv"', "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"},
    )
