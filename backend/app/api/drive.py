"""Photo Drive API (Phase 10): library counts, bulk actions with per-photo outcomes, tag ideas.

Everything is scoped to ONE event and goes through the same loaders and capability checks as the
single-photo routes, so a bulk action can never do what the same user could not do photo by photo."""

from __future__ import annotations

import uuid
from typing import Literal

from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import delete, func, select, text
from sqlalchemy.dialects.postgresql import insert as pg_insert

from app import collections, drive, storageops, tombstones
from app.api import assets as asset_api
from app.api.albums import AlbumOut, FolderOut, tree
from app.api.assets import Storage
from app.audit import audit
from app.deps import (
    OWNER_ONLY,
    WRITE_ROLES,
    CurrentUser,
    DbSession,
    event_role,
    load_event,
)
from app.models import Album, Collection, CollectionItem, EventHighlight, Folder, MediaAsset

router = APIRouter(prefix="/api/events/{event_id}", tags=["drive"])

Action = Literal[
    "move",
    "hide",
    "unhide",
    "favorite",
    "unfavorite",
    "tag_add",
    "tag_remove",
    "collection_add",
    "collection_remove",
    "trash",
    "restore",
    "purge",
]
# who may run which action: the same rules as the single-photo routes
_ORGANISE = {"move", "hide", "unhide", "favorite", "unfavorite", "tag_add", "tag_remove"}
_COLLECT = {"collection_add", "collection_remove"}
MAX_REPORTED_FAILURES = 100


class Destination(BaseModel):
    album_id: uuid.UUID | None = None  # both empty = take the photos out of every album
    folder_id: uuid.UUID | None = None


class BulkIn(BaseModel):
    action: Action
    ids: list[uuid.UUID] | None = Field(default=None, max_length=drive.MAX_BULK)
    scope: drive.AssetScope | None = None  # "everything matching these filters"
    destination: Destination | None = None
    collection_id: uuid.UUID | None = None  # for collection_add / collection_remove
    tags: list[str] | None = None
    # permanent deletion only: must equal the number of photos about to be destroyed
    confirm_count: int | None = None


class Failure(BaseModel):
    id: uuid.UUID
    reason: str


class BulkOut(BaseModel):
    action: str
    matched: int  # photos the request pointed at
    succeeded: int  # changed (or already as asked)
    failed: list[Failure]
    failed_total: int


class Summary(BaseModel):
    all: int
    ready: int
    processing: int
    failed: int
    quarantined: int
    hidden: int
    favorites: int
    highlights: int = 0
    recent: int
    unfiled: int
    trash: int | None  # only for roles that may see the trash
    formats: list[dict]
    cameras: list[dict]
    tags: list[dict]


@router.get("/drive/summary", response_model=Summary)
def drive_summary(event_id: uuid.UUID, user: CurrentUser, db: DbSession) -> Summary:
    event = load_event(db, user, event_id, need="assets.read")
    live = MediaAsset.deleted_at.is_(None)

    def n(*cond):
        return func.count().filter(live, *cond)

    row = db.execute(
        select(
            n().label("all"),
            n(MediaAsset.status == "ready").label("ready"),
            n(MediaAsset.status.in_(("uploaded", "processing"))).label("processing"),
            n(MediaAsset.status == "failed").label("failed"),
            n(MediaAsset.status == "quarantined").label("quarantined"),
            n(MediaAsset.hidden_at.is_not(None)).label("hidden"),
            n(MediaAsset.favorite.is_(True)).label("favorites"),
            n(MediaAsset.created_at >= func.now() - text("interval '7 days'")).label("recent"),
            n(MediaAsset.album_id.is_(None)).label("unfiled"),
            func.count().filter(MediaAsset.deleted_at.is_not(None)).label("trash"),
        ).where(MediaAsset.event_id == event.id)
    ).one()
    writer = event_role(db, user, event) in WRITE_ROLES
    highlights = (
        db.scalar(select(func.count()).select_from(EventHighlight).where(EventHighlight.event_id == event.id))
        or 0
    )
    formats = [
        {"name": r.image_format, "count": r.n}
        for r in db.execute(
            select(MediaAsset.image_format, func.count().label("n"))
            .where(MediaAsset.event_id == event.id, live, MediaAsset.image_format.is_not(None))
            .group_by(MediaAsset.image_format)
            .order_by(func.count().desc())
            .limit(20)
        )
    ]
    cameras = [
        {"make": r.camera_make, "model": r.camera_model, "count": r.n}
        for r in db.execute(
            select(MediaAsset.camera_make, MediaAsset.camera_model, func.count().label("n"))
            .where(MediaAsset.event_id == event.id, live, MediaAsset.camera_make.is_not(None))
            .group_by(MediaAsset.camera_make, MediaAsset.camera_model)
            .order_by(func.count().desc())
            .limit(30)
        )
    ]
    tag_rows = db.execute(
        text(
            "SELECT t AS name, count(*) AS n FROM media_asset, unnest(tags) AS t "
            "WHERE event_id = :e AND deleted_at IS NULL GROUP BY t ORDER BY n DESC, t LIMIT 50"
        ),
        {"e": event.id},
    )
    return Summary(
        all=row.all,
        ready=row.ready,
        processing=row.processing,
        failed=row.failed,
        quarantined=row.quarantined,
        hidden=row.hidden,
        favorites=row.favorites,
        highlights=highlights,
        recent=row.recent,
        unfiled=row.unfiled,
        trash=row.trash if writer else None,
        formats=formats,
        cameras=cameras,
        tags=[{"name": r.name, "count": r.n} for r in tag_rows],
    )


class Tree(BaseModel):
    albums: list[AlbumOut]
    folders: list[FolderOut]


@router.get("/drive/tree", response_model=Tree)
def drive_tree(event_id: uuid.UUID, user: CurrentUser, db: DbSession) -> Tree:
    """Every album and folder of the event with counts and covers: the Photo Drive's left column."""
    event = load_event(db, user, event_id, need="assets.read")
    albums, folders = tree(db, event.id)
    return Tree(albums=albums, folders=folders)


# Local, deterministic ideas (no AI, nothing leaves the server): common shot types by event type
_TEMPLATES: dict[str, list[str]] = {
    "wedding": ["ceremony", "rings", "first dance", "family", "bride", "groom", "decor", "candid"],
    "birthday": ["cake", "candles", "family", "friends", "decor", "gifts", "candid"],
    "corporate": ["keynote", "networking", "panel", "booth", "team", "awards", "candid"],
    "conference": ["keynote", "networking", "panel", "booth", "speakers", "candid"],
    "party": ["dance floor", "friends", "decor", "toast", "candid"],
    "graduation": ["stage", "family", "friends", "diploma", "candid"],
}
_GENERIC = ["portrait", "group", "candid", "details", "venue", "highlights"]


@router.get("/drive/tag-suggestions")
def tag_suggestions(event_id: uuid.UUID, user: CurrentUser, db: DbSession) -> dict:
    event = load_event(db, user, event_id, need="assets.read")
    kind = (event.event_type or "").strip().lower()
    base = next((v for k, v in _TEMPLATES.items() if k in kind), _GENERIC)
    used = {
        r.name
        for r in db.execute(
            text(
                "SELECT DISTINCT t AS name FROM media_asset, unnest(tags) AS t "
                "WHERE event_id = :e AND deleted_at IS NULL LIMIT 200"
            ),
            {"e": event.id},
        )
    }
    return {"suggestions": [t for t in base if t not in used], "source": "template"}


def _targets(db, event, body: BulkIn) -> list[uuid.UUID]:
    if (body.ids is None) == (body.scope is None):
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, "Send either ids or scope, not both"
        )
    if body.ids is not None:
        return list(dict.fromkeys(body.ids))
    scope = body.scope
    in_trash_actions = body.action in ("restore", "purge")
    if scope.trash != in_trash_actions:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "This action works on the trash only"
            if in_trash_actions
            else "Photos in the trash cannot be changed",
        )
    ids = list(
        db.scalars(
            select(MediaAsset.id)
            .where(*drive.where_for(db, event.id, scope))
            .order_by(MediaAsset.id)
            .limit(drive.MAX_BULK + 1)
        )
    )
    if len(ids) > drive.MAX_BULK:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            f"That is more than {drive.MAX_BULK} photos. Narrow the filters and try again.",
        )
    return ids


@router.post("/assets/bulk", response_model=BulkOut)
def bulk_assets(
    event_id: uuid.UUID, body: BulkIn, user: CurrentUser, db: DbSession, storage: Storage
) -> BulkOut:
    """Run one action over many photos of one event; report what happened to each one."""
    coll: Collection | None = None
    if body.action in _COLLECT:
        coll = db.get(Collection, body.collection_id) if body.collection_id else None
        if coll is None or coll.event_id != event_id:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Collection not found")
        if coll.kind != "manual":
            raise HTTPException(
                status.HTTP_409_CONFLICT, "A tag collection fills itself: tag the photos instead"
            )
        # a private collection decides who sees its photos: workspace writers only
        event = load_event(db, user, event_id, need=None if coll.private else "albums.write")
    elif body.action == "unhide":
        # Showing a hidden photo to guests is a publication decision: workspace writers only. A
        # scoped collaborator may still hide a photo (the safe direction) but cannot publish one.
        event = load_event(db, user, event_id)  # no `need`: closed to scoped roles
    elif body.action in _ORGANISE:
        event = load_event(db, user, event_id, need="assets.write")
    elif body.action == "purge":
        event = load_event(db, user, event_id, OWNER_ONLY)  # destroying originals: owners only
    else:
        event = load_event(db, user, event_id)  # trash / restore: workspace writers
    if body.action == "move" and body.destination is None:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, "Choose where to move the photos"
        )
    tags: list[str] = []
    if body.action in ("tag_add", "tag_remove"):
        try:
            tags = drive.clean_tags(body.tags or [])
        except ValueError as e:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(e)) from None
        if not tags:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Give at least one tag")
        if (
            body.action == "tag_remove"
            and set(tags) & collections.private_tags(db, event.id)
            and event_role(db, user, event) not in WRITE_ROLES
        ):
            # that tag keeps photos in a private collection: removing it would publish them
            raise HTTPException(
                status.HTTP_403_FORBIDDEN,
                "Your role does not allow taking photos out of a private collection.",
            )
    ids = _targets(db, event, body)
    if body.action == "purge" and body.confirm_count != len(ids):
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            f"Confirm by sending confirm_count={len(ids)}: this deletes {len(ids)} photos for good.",
        )
    dest = body.destination
    if body.action == "move":
        # one check for the destination instead of one per photo
        if dest.folder_id and not dest.album_id:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT, "folder_id requires album_id"
            )
        if dest.album_id and not db.scalar(
            select(Album.id).where(Album.id == dest.album_id, Album.event_id == event.id)
        ):
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Album not found")
        if dest.folder_id and not db.scalar(
            select(Folder.id).where(Folder.id == dest.folder_id, Folder.album_id == dest.album_id)
        ):
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Folder not found")

    # lock in id order (two bulk requests cannot deadlock); a photo of another event is "not found"
    rows = {
        a.id: a
        for a in db.scalars(
            select(MediaAsset)
            .where(MediaAsset.id.in_(ids), MediaAsset.event_id == event.id)
            .order_by(MediaAsset.id)
            .with_for_update()
        )
    }
    failed: list[Failure] = []
    ok = 0
    tombstone_ids: list[uuid.UUID] = []
    for aid in ids:
        a = rows.get(aid)
        if a is None:
            failed.append(Failure(id=aid, reason="Photo not found"))
            continue
        in_trash = a.deleted_at is not None
        act = body.action
        if act in ("restore", "purge") and not in_trash:
            failed.append(Failure(id=aid, reason="This photo is not in the trash"))
            continue
        if act not in ("restore", "purge") and act != "trash" and in_trash:
            failed.append(Failure(id=aid, reason="This photo is in the trash. Restore it first."))
            continue
        if act == "move":
            asset_api.place_asset(db, a, dest.album_id, dest.folder_id, user.id)
        elif act == "hide":
            if a.hidden_at is None:
                asset_api.set_hidden(db, a, True, user.id)
        elif act == "unhide":
            if a.hidden_at is not None:
                asset_api.set_hidden(db, a, False, user.id)
        elif act == "favorite":
            a.favorite = True
        elif act == "unfavorite":
            a.favorite = False
        elif act == "tag_add":
            merged = list(dict.fromkeys([*(a.tags or []), *tags]))
            if len(merged) > drive.MAX_TAGS:
                failed.append(Failure(id=aid, reason=f"At most {drive.MAX_TAGS} tags per photo"))
                continue
            a.tags = merged
        elif act == "tag_remove":
            a.tags = [t for t in (a.tags or []) if t not in tags]
        elif act == "collection_add":
            db.execute(
                pg_insert(CollectionItem)
                .values(collection_id=coll.id, asset_id=a.id, event_id=event.id)
                .on_conflict_do_nothing()
            )
        elif act == "collection_remove":
            db.execute(
                delete(CollectionItem).where(
                    CollectionItem.collection_id == coll.id, CollectionItem.asset_id == a.id
                )
            )
        elif act == "trash":
            asset_api.trash_one(db, a, user.id)
        elif act == "restore":
            asset_api.restore_one(db, a, user.id)
        elif act == "purge":
            tombstone_ids.append(storageops.purge_asset(db, a, actor=user.id))
        ok += 1
    if coll is not None and ok:
        audit(
            db,
            "collection.items_add" if body.action == "collection_add" else "collection.items_remove",
            org_id=event.org_id,
            event_id=event.id,
            actor=user.id,
            object_type="collection",
            object_id=coll.id,
            count=ok,
            via="bulk",
        )
    db.commit()
    if tombstone_ids:  # the files are removed after the manifest is safely committed
        tombstones.run_and_commit(db, storage, tombstone_ids)
    return BulkOut(
        action=body.action,
        matched=len(ids),
        succeeded=ok,
        failed=failed[:MAX_REPORTED_FAILURES],
        failed_total=len(failed),
    )
