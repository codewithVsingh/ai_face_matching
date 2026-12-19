"""Guest downloads as a ZIP: ask for it, wait while the worker builds it, fetch it, or throw it away.

A guest can only ever get photos they could already see in the gallery (the list is taken with
`visible_asset_filter` when asked AND again when built), only through a link that allows
downloads, and only their OWN ZIPs: another guest's id answers 404, like an id that never existed.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Response, status
from pydantic import BaseModel
from sqlalchemy import func, select

from app import collections as collection_sets
from app import exports, gallery_access, tally, tombstones
from app.api.export_common import ExportOut, export_out, zip_response
from app.audit import audit
from app.config import get_settings
from app.deps import DbSession
from app.guest_deps import Guest, GuestContext, visible_asset_filter
from app.models import ExportJob, Favorite, GuestMatch, MediaAsset, StorageObject
from app.ratelimit import enforce
from app.storage import get_storage
from app.storage.base import StorageAdapter

router = APIRouter(prefix="/api/guest/exports", tags=["guest-exports"])
Storage = Annotated[StorageAdapter, Depends(get_storage)]
BASE = "/api/guest/exports"

_ORDER = (MediaAsset.captured_at.asc().nulls_last(), MediaAsset.created_at, MediaAsset.id)


class ExportRequest(BaseModel):
    scope: Literal["all", "matches", "favorites", "selected"]
    album_id: uuid.UUID | None = None  # only with scope "all": just that album
    collection_id: uuid.UUID | None = None  # only with scope "all": just that collection (22.7)
    asset_ids: list[uuid.UUID] | None = None  # only with scope "selected": the photos ticked


def _bad(code: str, message: str, http: int = status.HTTP_422_UNPROCESSABLE_CONTENT):
    return HTTPException(http, {"code": code, "message": message})


def _own(db, ctx: GuestContext, export_id: uuid.UUID) -> ExportJob:
    e = db.scalar(
        select(ExportJob).where(
            ExportJob.id == export_id, ExportJob.guest_session_id == ctx.session.id
        )
    )
    if e is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Download not found")
    return e


@router.post("", response_model=ExportOut, status_code=status.HTTP_202_ACCEPTED)
def request_export(body: ExportRequest, ctx: Guest, db: DbSession) -> ExportOut:
    settings = get_settings()
    gallery_access.require_download(ctx)
    enforce(db, "export.create", f"guest:{ctx.session.id}")
    if (body.album_id is not None or body.collection_id is not None) and body.scope != "all":
        raise _bad("bad_request", "album_id and collection_id can only be used with scope 'all'.")
    if body.album_id is not None and body.collection_id is not None:
        raise _bad("bad_request", "Choose an album or a collection, not both.")
    active = (
        db.scalar(
            select(func.count())
            .select_from(ExportJob)
            .where(
                ExportJob.guest_session_id == ctx.session.id,
                ExportJob.state.in_(("queued", "running", "ready")),
            )
        )
        or 0
    )
    if active >= settings.export_max_active_per_session:
        raise _bad(
            "too_many_downloads",
            "You already have several downloads. Download or remove one first.",
            status.HTTP_429_TOO_MANY_REQUESTS,
        )

    if body.scope == "selected":
        if not body.asset_ids:
            raise _bad("no_photos", "Choose at least one photo to download.")
    elif body.asset_ids is not None:
        raise _bad("bad_request", "asset_ids can only be used with scope 'selected'.")
    q = select(MediaAsset.id).where(*visible_asset_filter(ctx))
    if body.scope == "selected":
        # anything the guest cannot see (hidden, trashed, other event/album) simply drops out
        q = q.where(MediaAsset.id.in_(set(body.asset_ids or [])))
    elif body.scope == "matches":
        q = q.join(
            GuestMatch,
            (GuestMatch.asset_id == MediaAsset.id)
            & (GuestMatch.guest_session_id == ctx.session.id),
        )
    elif body.scope == "favorites":
        q = q.join(
            Favorite,
            (Favorite.asset_id == MediaAsset.id) & (Favorite.guest_session_id == ctx.session.id),
        )
    elif body.album_id is not None:
        q = q.where(MediaAsset.album_id == body.album_id)
    elif body.collection_id is not None:
        # only the photos this link may already see (a private collection never opens through an event-wide link)
        q = q.where(collection_sets.member_of(body.collection_id))
    ids = list(db.scalars(q.order_by(*_ORDER).limit(settings.export_max_files + 1)))
    if not ids:
        raise _bad("no_photos", "There are no photos to download for that choice.")
    if len(ids) > settings.export_max_files:
        raise _bad(
            "too_many_photos",
            f"That is more than {settings.export_max_files} photos. Pick an album or your "
            "favourites instead.",
        )
    quality = ctx.grant.download_quality
    size = (
        db.scalar(
            select(func.coalesce(func.sum(StorageObject.byte_size), 0)).where(
                StorageObject.asset_id.in_(ids),
                StorageObject.kind == ("original" if quality == "original" else "preview"),
            )
        )
        or 0
    )
    if size > settings.export_max_bytes:
        raise _bad("too_large", exports.MSG_TOO_BIG)

    now = datetime.now(UTC)
    e = ExportJob(
        org_id=ctx.event.org_id,
        event_id=ctx.event.id,
        guest_session_id=ctx.session.id,
        scope=body.scope,
        quality=quality,
        asset_ids=[str(i) for i in ids],
        expires_at=now + timedelta(hours=settings.export_ttl_hours),
    )
    db.add(e)
    db.flush()
    audit(
        db,
        "guest.export.request",
        org_id=ctx.event.org_id,
        event_id=ctx.event.id,
        object_type="export",
        object_id=e.id,
        scope=body.scope,
        quality=quality,
        photos=len(ids),
        session=str(ctx.session.id),  # Phase 18: lets the host's funnel count "downloaded" per visit
        grant=str(ctx.grant.id),
        **({"preview": True} if ctx.grant.preview else {}),
    )
    db.commit()
    db.refresh(e)
    return export_out(e, BASE)


@router.get("", response_model=list[ExportOut])
def list_exports(ctx: Guest, db: DbSession) -> list[ExportOut]:
    rows = db.scalars(
        select(ExportJob)
        .where(ExportJob.guest_session_id == ctx.session.id, ExportJob.state != "expired")
        .order_by(ExportJob.created_at.desc())
    )
    return [export_out(e, BASE) for e in rows]


@router.get("/{export_id}", response_model=ExportOut)
def get_export(export_id: uuid.UUID, ctx: Guest, db: DbSession) -> ExportOut:
    return export_out(_own(db, ctx, export_id), BASE)


@router.get("/{export_id}/download")
def download_export(export_id: uuid.UUID, ctx: Guest, db: DbSession, storage: Storage):
    e = _own(db, ctx, export_id)
    enforce(db, "guest.download", str(ctx.session.id))
    response = zip_response(storage, e, "photos.zip")
    audit(
        db,
        "guest.export.download",
        org_id=ctx.event.org_id,
        event_id=ctx.event.id,
        object_type="export",
        object_id=e.id,
        photos=e.file_count,
    )
    if not ctx.grant.preview:  # Phase 27: every photo in the ZIP counts as downloaded once
        tally.bump(db, ctx.event.id, [uuid.UUID(str(i)) for i in e.asset_ids], downloads=1)
    db.commit()
    return response


@router.delete("/{export_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_export(export_id: uuid.UUID, ctx: Guest, db: DbSession, storage: Storage) -> Response:
    e = _own(db, ctx, export_id)
    leftovers = exports.expire(db, [e])
    db.commit()
    tombstones.run_and_commit(db, storage, leftovers)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
