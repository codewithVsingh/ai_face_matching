"""What the guest portal shows about an event: studio branding, cover, collections, highlights.

Everything here is derived from `visible_asset_filter` (the one definition of what a guest may see),
so a hidden, trashed, unprocessed, failed, quarantined or out-of-scope photo can never become a
cover, a count, a folder entry or a highlight. Nothing private (client details, internal notes,
contact e-mail/phone, file names, camera data, storage keys) is ever returned from here.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime

from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import distinct_on

from app import collections as collection_sets
from app import gallery_design
from app.guest_deps import GuestContext, visible_asset_filter
from app.models import Album, Collection, EventHighlight, Folder, MediaAsset, Organization

# the same order the guest photo list uses (shot time, then upload time)
ORDER = (MediaAsset.captured_at.asc().nulls_last(), MediaAsset.created_at, MediaAsset.id)
MAX_HIGHLIGHTS = 60


class StudioOut(BaseModel):
    name: str
    logo_url: str | None = None
    website: str | None = None
    social_links: dict[str, str] = {}
    brand_color: str | None = None


class GuestFolderOut(BaseModel):
    id: uuid.UUID
    album_id: uuid.UUID
    parent_id: uuid.UUID | None
    name: str
    depth: int
    photo_count: int  # visible photos in this folder and below
    cover_url: str | None


class GuestCollectionOut(BaseModel):
    id: uuid.UUID
    title: str
    photo_count: int
    cover_url: str | None
    cover_x: int = 50
    cover_y: int = 50


class GuestCollectionItemOut(BaseModel):
    id: uuid.UUID
    title: str
    description: str | None
    photo_count: int
    cover_url: str | None


class GuestDesignOut(BaseModel):
    """The published look of this gallery (or the draft, in a photographer's own preview). Only
    allow-listed choices: the browser applies them through fixed themes, never as free CSS."""

    theme: str
    cover_layout: str
    cover_x: int = 50
    cover_y: int = 50
    headline: str | None
    description: str | None
    heading_font: str
    body_font: str
    accent: str | None
    mode: str
    photo_layout: str
    photo_size: str = "medium"  # Phase 26
    photo_gap: str = "normal"  # Phase 26
    allow_layout_switch: bool
    show_date: bool
    show_location: bool
    slideshow: bool
    slideshow_seconds: int
    allow_sharing: bool
    featured_collection_ids: list[uuid.UUID]


class GuestTreeOut(BaseModel):
    albums: list[GuestCollectionOut]
    folders: list[GuestFolderOut]
    unfiled_count: int  # visible photos that are not in any album (only for whole-event links)


def thumb(asset_id: uuid.UUID | None) -> str | None:
    return f"/api/guest/assets/{asset_id}/thumb" if asset_id else None


def preview(asset_id: uuid.UUID | None) -> str | None:
    return f"/api/guest/assets/{asset_id}/preview" if asset_id else None


def studio(db, org_id: uuid.UUID) -> StudioOut:
    org = db.get(Organization, org_id)
    if org is None:  # cannot happen (FK), but never fail a page over branding
        return StudioOut(name="")
    logo = f"/api/guest/logo?v={org.logo_sha256[:12]}" if org.logo_sha256 else None
    return StudioOut(
        name=org.name,
        logo_url=logo,
        website=None if "website" in (org.guest_hidden or []) else (org.website or None),
        social_links={
            k: v for k, v in (org.social_links or {}).items() if v and f"social:{k}" not in (org.guest_hidden or [])
        },
        brand_color=org.brand_color or None,
    )


def highlight_rows(db, ctx: GuestContext, limit: int | None = None) -> list[MediaAsset]:
    q = (
        select(MediaAsset)
        .join(EventHighlight, EventHighlight.asset_id == MediaAsset.id)
        .where(EventHighlight.event_id == ctx.event.id, *visible_asset_filter(ctx))
        .order_by(EventHighlight.position, EventHighlight.created_at)
    )
    if limit:
        q = q.limit(limit)
    return list(db.scalars(q))


def highlight_count(db, ctx: GuestContext) -> int:
    return (
        db.scalar(
            select(func.count())
            .select_from(MediaAsset)
            .join(EventHighlight, EventHighlight.asset_id == MediaAsset.id)
            .where(EventHighlight.event_id == ctx.event.id, *visible_asset_filter(ctx))
        )
        or 0
    )


def event_cover_id(
    db, ctx: GuestContext, preferred: uuid.UUID | None = None
) -> uuid.UUID | None:
    """The design's cover, else the photographer's cover, if a guest may see it; else the first
    highlight; else the first photo of the gallery; else none (the page then shows a plain,
    photo-less header)."""
    for cover in (preferred, ctx.event.cover_asset_id):
        if cover is None:
            continue
        ok = db.scalar(
            select(MediaAsset.id).where(MediaAsset.id == cover, *visible_asset_filter(ctx))
        )
        if ok is not None:
            return ok
    first = highlight_rows(db, ctx, 1)
    if first:
        return first[0].id
    return db.scalar(
        select(MediaAsset.id).where(*visible_asset_filter(ctx)).order_by(*ORDER).limit(1)
    )


def guest_collections(db, ctx: GuestContext) -> list[GuestCollectionItemOut]:
    """Collections this guest can open: those with at least one photo they may see. A private
    collection therefore never lists for an event-wide link (its photos are not visible there), and a
    link made for one collection lists only that collection."""
    q = select(Collection).where(Collection.event_id == ctx.event.id)
    if ctx.grant.collection_id is not None:
        q = q.where(Collection.id == ctx.grant.collection_id)
    rows = list(db.scalars(q.order_by(Collection.position, Collection.created_at)))
    out: list[GuestCollectionItemOut] = []
    for c in rows:
        where = [*visible_asset_filter(ctx), collection_sets.member_of(c.id)]
        n = db.scalar(select(func.count()).select_from(MediaAsset).where(*where)) or 0
        if n == 0:
            continue
        pick = None
        if c.cover_asset_id is not None:
            pick = db.scalar(select(MediaAsset.id).where(MediaAsset.id == c.cover_asset_id, *where))
        if pick is None:
            pick = db.scalar(select(MediaAsset.id).where(*where).order_by(*ORDER).limit(1))
        out.append(
            GuestCollectionItemOut(
                id=c.id,
                title=c.title,
                description=c.description or None,
                photo_count=n,
                cover_url=thumb(pick),
            )
        )
    return out


def design_for(db, ctx: GuestContext, visible_collection_ids: set[uuid.UUID]):
    """The design this session sees (published, or the draft for a photographer's draft preview), as
    the browser gets it, plus the cover photo the design asks for."""
    cfg = gallery_design.effective(
        db, ctx.event.id, draft=bool(ctx.grant.preview and ctx.grant.preview_draft)
    )
    data = cfg.model_dump(mode="json", exclude={"v", "cover_asset_id"})
    data["featured_collection_ids"] = [
        i for i in cfg.featured_collection_ids if i in visible_collection_ids
    ]
    return GuestDesignOut(**data), cfg.cover_asset_id


def album_count(db, ctx: GuestContext) -> int:
    return (
        db.scalar(
            select(func.count(func.distinct(MediaAsset.album_id))).where(
                *visible_asset_filter(ctx), MediaAsset.album_id.is_not(None)
            )
        )
        or 0
    )


@dataclass
class _Key:
    """Sort key of a candidate cover so subtree roll-ups pick the same photo the list would show first."""

    captured: datetime | None
    created: datetime
    id: uuid.UUID

    def sort(self):
        return (self.captured is None, self.captured or self.created, self.created, self.id)


def tree(db, ctx: GuestContext) -> GuestTreeOut:
    """Albums and nested folders with counts and covers taken only from what this guest may see."""
    where = visible_asset_filter(ctx)
    # one row per (album, folder) with the visible count and the first visible photo
    rows = db.execute(
        select(
            MediaAsset.album_id,
            MediaAsset.folder_id,
            func.count().label("n"),
        )
        .where(*where)
        .group_by(MediaAsset.album_id, MediaAsset.folder_id)
    ).all()
    firsts = db.execute(
        select(
            MediaAsset.album_id,
            MediaAsset.folder_id,
            MediaAsset.id,
            MediaAsset.captured_at,
            MediaAsset.created_at,
        )
        .ext(distinct_on(MediaAsset.album_id, MediaAsset.folder_id))
        .where(*where)
        .order_by(MediaAsset.album_id, MediaAsset.folder_id, *ORDER)
    ).all()
    direct: dict[tuple, int] = {(r.album_id, r.folder_id): r.n for r in rows}
    first: dict[tuple, _Key] = {
        (r.album_id, r.folder_id): _Key(r.captured_at, r.created_at, r.id) for r in firsts
    }

    folders = list(
        db.scalars(
            select(Folder)
            .where(Folder.event_id == ctx.event.id)
            .order_by(Folder.depth, Folder.name)
        )
    )
    by_parent: dict[uuid.UUID | None, list[Folder]] = {}
    for f in folders:
        by_parent.setdefault(f.parent_id, []).append(f)

    def subtree(f: Folder) -> tuple[int, _Key | None]:
        n = direct.get((f.album_id, f.id), 0)
        best = first.get((f.album_id, f.id))
        for c in by_parent.get(f.id, []):
            cn, ck = subtree(c)
            n += cn
            if ck is not None and (best is None or ck.sort() < best.sort()):
                best = ck
        return n, best

    folder_out: list[GuestFolderOut] = []
    rolled: dict[uuid.UUID, tuple[int, _Key | None]] = {}
    for f in folders:
        rolled[f.id] = subtree(f)

    # a custom cover counts only while the guest may still see that photo
    cover_ids = {a for a in (f.cover_asset_id for f in folders) if a}
    albums = list(
        db.scalars(
            select(Album)
            .where(Album.event_id == ctx.event.id)
            .order_by(Album.position, Album.created_at)
        )
    )
    if ctx.grant.album_id is not None:
        albums = [a for a in albums if a.id == ctx.grant.album_id]
    cover_ids |= {a.cover_asset_id for a in albums if a.cover_asset_id}
    ok_covers = (
        set(db.scalars(select(MediaAsset.id).where(MediaAsset.id.in_(cover_ids), *where)))
        if cover_ids
        else set()
    )

    allowed_albums = {a.id for a in albums}
    for f in folders:
        n, best = rolled[f.id]
        if n == 0 or f.album_id not in allowed_albums:
            continue
        pick = f.cover_asset_id if f.cover_asset_id in ok_covers else (best.id if best else None)
        folder_out.append(
            GuestFolderOut(
                id=f.id,
                album_id=f.album_id,
                parent_id=f.parent_id,
                name=f.name,
                depth=f.depth,
                photo_count=n,
                cover_url=thumb(pick),
            )
        )
    shown = {f.id for f in folder_out}
    # a folder whose parent is hidden (no visible photos below it) cannot be reached: drop orphans
    folder_out = [f for f in folder_out if f.parent_id is None or f.parent_id in shown]

    album_totals: dict[uuid.UUID, int] = {}
    album_first: dict[uuid.UUID, _Key] = {}
    for (aid, _fid), n in direct.items():
        if aid is None:
            continue
        album_totals[aid] = album_totals.get(aid, 0) + n
    for (aid, _fid), k in first.items():
        if aid is None:
            continue
        if aid not in album_first or k.sort() < album_first[aid].sort():
            album_first[aid] = k

    album_out: list[GuestCollectionOut] = []
    for a in albums:
        n = album_totals.get(a.id, 0)
        if n == 0:
            continue
        is_custom = a.cover_asset_id in ok_covers
        pick = a.cover_asset_id if is_custom else album_first[a.id].id
        album_out.append(
            GuestCollectionOut(
                id=a.id,
                title=a.title,
                photo_count=n,
                cover_url=thumb(pick),
                cover_x=a.cover_x if is_custom else 50,
                cover_y=a.cover_y if is_custom else 50,
            )
        )
    unfiled = direct.get((None, None), 0) if ctx.grant.album_id is None else 0
    return GuestTreeOut(albums=album_out, folders=folder_out, unfiled_count=unfiled)
