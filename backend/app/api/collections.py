"""Collections (Phase 15): named sets of photos that can span albums.

A collection is filled by hand (`manual`) or by a tag (`tag`: every photo carrying it). It can be
featured on the gallery home (that choice lives in the gallery design) and it can be *private*: its
photos are then visible only through a link made for that collection (see `app.collections`).

Who may do what: anyone who may organise albums may build collections, EXCEPT that anything that
could make a photo visible to more guests - making a collection public, taking a photo out of a
private collection, deleting one - is for workspace writers, like publishing a hidden photo."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel, Field, StringConstraints
from sqlalchemy import delete, func, select, text, update
from sqlalchemy.dialects.postgresql import insert as pg_insert

from app import collections, drive, proofing, tombstones
from app.api.assets import Storage
from app.api.grants import _revoke
from app.audit import audit
from app.deps import CurrentUser, DbSession, load_event
from app.models import MAX_TAG_CHARS, AccessGrant, Collection, CollectionItem, MediaAsset

router = APIRouter(prefix="/api", tags=["collections"])

MAX_COLLECTIONS = 50
MAX_ITEMS_PER_CALL = drive.MAX_BULK
Title = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
Blurb = Annotated[str, StringConstraints(strip_whitespace=True, max_length=300)]
TagIn = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=60)]


class CollectionIn(BaseModel):
    title: Title
    description: Blurb | None = None
    kind: Literal["manual", "tag"] = "manual"
    tag: TagIn | None = None  # required for kind=tag
    private: bool = False


class CollectionPatch(BaseModel):
    title: Title | None = None
    description: Blurb | None = None
    private: bool | None = None
    tag: TagIn | None = None  # only for tag collections
    cover_asset_id: uuid.UUID | None = None  # explicit null = automatic cover


class CollectionOut(BaseModel):
    id: uuid.UUID
    event_id: uuid.UUID
    title: str
    description: str | None
    kind: str
    tag: str | None
    private: bool
    position: int
    asset_count: int  # photos in it, trash not counted
    visible_count: int  # photos a link made for it would show today
    cover_asset_id: uuid.UUID | None
    cover_url: str | None
    link_count: int  # live links made for this collection


class OrderIn(BaseModel):
    ids: list[uuid.UUID]


class AssetIdsIn(BaseModel):
    asset_ids: list[uuid.UUID] = Field(min_length=1, max_length=MAX_ITEMS_PER_CALL)


class ItemsOut(BaseModel):
    changed: int
    skipped: list[dict]
    total: int  # photos in the collection now


def _thumb(asset_id: uuid.UUID | None) -> str | None:
    return f"/api/assets/{asset_id}/thumb" if asset_id else None


def _lock_names(db, event_id: uuid.UUID) -> None:
    db.execute(text("SELECT pg_advisory_xact_lock(hashtext(:k))"), {"k": f"collections:{event_id}"})


def _title_taken(db, event_id: uuid.UUID, title: str, except_id=None) -> bool:
    q = select(Collection.id).where(
        Collection.event_id == event_id, func.lower(Collection.title) == title.strip().lower()
    )
    if except_id:
        q = q.where(Collection.id != except_id)
    return db.scalar(q) is not None


def _clean_tag(raw: str) -> str:
    t = drive.clean_tag(raw)
    if t is None or len(t) > MAX_TAG_CHARS:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "That is not a valid tag (letters, digits, spaces, - & ' .)",
        )
    return t


def _out(db, c: Collection) -> CollectionOut:
    member = collections.member_of(c.id)
    live = [MediaAsset.event_id == c.event_id, MediaAsset.deleted_at.is_(None), member]
    asset_count = db.scalar(select(func.count()).select_from(MediaAsset).where(*live)) or 0
    visible = (
        db.scalar(
            select(func.count())
            .select_from(MediaAsset)
            .where(*live, MediaAsset.status == "ready", MediaAsset.hidden_at.is_(None))
        )
        or 0
    )
    cover = None
    if c.cover_asset_id is not None:
        cover = db.scalar(
            select(MediaAsset.id).where(
                MediaAsset.id == c.cover_asset_id, *live, MediaAsset.status == "ready"
            )
        )
    if cover is None:
        cover = db.scalar(
            select(MediaAsset.id)
            .where(*live, MediaAsset.status == "ready")
            .order_by(
                MediaAsset.captured_at.asc().nulls_last(), MediaAsset.created_at, MediaAsset.id
            )
            .limit(1)
        )
    now = datetime.now(UTC)
    links = (
        db.scalar(
            select(func.count())
            .select_from(AccessGrant)
            .where(
                AccessGrant.collection_id == c.id,
                AccessGrant.preview.is_(False),
                AccessGrant.revoked_at.is_(None),
                (AccessGrant.expires_at.is_(None)) | (AccessGrant.expires_at > now),
            )
        )
        or 0
    )
    return CollectionOut(
        id=c.id,
        event_id=c.event_id,
        title=c.title,
        description=c.description,
        kind=c.kind,
        tag=c.tag,
        private=c.private,
        position=c.position,
        asset_count=asset_count,
        visible_count=visible,
        cover_asset_id=c.cover_asset_id,
        cover_url=_thumb(cover),
        link_count=links,
    )


def _load(db, user, collection_id: uuid.UUID, *, writer: bool = False):
    """The collection and its event, authorised like albums - or, for private collections and for
    anything that widens visibility, for workspace writers only."""
    c = db.get(Collection, collection_id)
    if c is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Collection not found")
    need = "assets.visibility" if (writer or c.private) else "albums.write"
    event = load_event(db, user, c.event_id, need=need)
    return c, event


def _audit(db, c: Collection, user, action: str, **meta) -> None:
    audit(
        db,
        action,
        org_id=c.org_id,
        event_id=c.event_id,
        actor=user.id,
        object_type="collection",
        object_id=c.id,
        **meta,
    )


@router.get("/events/{event_id}/collections", response_model=list[CollectionOut])
def list_collections(event_id: uuid.UUID, user: CurrentUser, db: DbSession) -> list[CollectionOut]:
    event = load_event(db, user, event_id, need="assets.read")
    rows = db.scalars(
        select(Collection)
        .where(Collection.event_id == event.id)
        .order_by(Collection.position, Collection.created_at)
    )
    return [_out(db, c) for c in rows]


@router.post(
    "/events/{event_id}/collections",
    response_model=CollectionOut,
    status_code=status.HTTP_201_CREATED,
)
def create_collection(
    event_id: uuid.UUID, body: CollectionIn, user: CurrentUser, db: DbSession
) -> CollectionOut:
    event = load_event(
        db, user, event_id, need="assets.visibility" if body.private else "albums.write"
    )
    if body.kind == "tag" and not body.tag:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "A tag collection needs a tag")
    if body.kind == "manual" and body.tag:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, "A tag is only for tag collections"
        )
    tag = _clean_tag(body.tag) if body.kind == "tag" and body.tag else None
    _lock_names(db, event.id)
    if (
        db.scalar(
            select(func.count()).select_from(Collection).where(Collection.event_id == event.id)
        )
        >= MAX_COLLECTIONS
    ):
        raise HTTPException(
            status.HTTP_409_CONFLICT, f"At most {MAX_COLLECTIONS} collections per gallery"
        )
    if _title_taken(db, event.id, body.title):
        raise HTTPException(
            status.HTTP_409_CONFLICT, f"A collection called “{body.title}” already exists"
        )
    position = (
        db.scalar(select(func.max(Collection.position)).where(Collection.event_id == event.id)) or 0
    ) + 1
    c = Collection(
        org_id=event.org_id,
        event_id=event.id,
        title=body.title,
        description=body.description or None,
        kind=body.kind,
        tag=tag,
        private=body.private,
        position=position,
        created_by=user.id,
    )
    db.add(c)
    db.flush()
    _audit(db, c, user, "collection.create", kind=c.kind, private=c.private)
    db.commit()
    return _out(db, c)


@router.patch("/collections/{collection_id}", response_model=CollectionOut)
def update_collection(
    collection_id: uuid.UUID, body: CollectionPatch, user: CurrentUser, db: DbSession
) -> CollectionOut:
    c, _event = _load(db, user, collection_id)
    sent = body.model_fields_set & {"title", "description", "private", "tag", "cover_asset_id"}
    if not sent:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Nothing to change")
    if "private" in sent and body.private is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "private must be true or false")
    if "private" in sent and body.private != c.private:
        # making a collection public (or private) decides who sees its photos: writers only
        c, _event = _load(db, user, collection_id, writer=True)
    if "tag" in sent:
        if c.kind != "tag" or not body.tag:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT, "Only a tag collection has a tag"
            )
        if _clean_tag(body.tag) != c.tag:
            # re-pointing a tag changes which photos are in it (and, if private, who sees them)
            c, _event = _load(db, user, collection_id, writer=True)
    if "title" in sent and body.title is not None:
        _lock_names(db, c.event_id)
        if _title_taken(db, c.event_id, body.title, c.id):
            raise HTTPException(
                status.HTTP_409_CONFLICT, f"A collection called “{body.title}” already exists"
            )
        c.title = body.title
    if "description" in sent:
        c.description = body.description or None
    if "tag" in sent and body.tag:
        c.tag = _clean_tag(body.tag)
    if "cover_asset_id" in sent:
        if body.cover_asset_id is not None:
            ok = db.scalar(
                select(MediaAsset.id).where(
                    MediaAsset.id == body.cover_asset_id,
                    MediaAsset.event_id == c.event_id,
                    MediaAsset.status == "ready",
                    MediaAsset.deleted_at.is_(None),
                    collections.member_of(c.id),
                )
            )
            if ok is None:
                raise HTTPException(
                    status.HTTP_422_UNPROCESSABLE_CONTENT,
                    "The cover must be a ready photo that is in this collection",
                )
        c.cover_asset_id = body.cover_asset_id
    was_private = c.private
    if "private" in sent and body.private is not None:
        c.private = body.private
    _audit(
        db,
        c,
        user,
        "collection.privacy" if c.private != was_private else "collection.update",
        private=c.private,
    )
    db.commit()
    return _out(db, c)


@router.post("/events/{event_id}/collections/order", response_model=list[CollectionOut])
def order_collections(
    event_id: uuid.UUID, body: OrderIn, user: CurrentUser, db: DbSession
) -> list[CollectionOut]:
    event = load_event(db, user, event_id, need="albums.write")
    _lock_names(db, event.id)
    have = set(db.scalars(select(Collection.id).where(Collection.event_id == event.id)))
    if len(body.ids) != len(set(body.ids)) or set(body.ids) != have:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "The order must list every collection exactly once",
        )
    for pos, cid in enumerate(body.ids, start=1):
        db.execute(update(Collection).where(Collection.id == cid).values(position=pos))
    audit(
        db,
        "collection.order",
        org_id=event.org_id,
        event_id=event.id,
        actor=user.id,
        object_type="event",
        object_id=event.id,
    )
    db.commit()
    return list_collections(event.id, user, db)


@router.delete("/collections/{collection_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_collection(
    collection_id: uuid.UUID, user: CurrentUser, db: DbSession, storage: Storage
) -> None:
    """Delete the collection (never its photos). Links made for it end first - recorded like any
    revoked link - and so do the alert sign-ups made through them."""
    c, _event = _load(db, user, collection_id, writer=True)
    in_use = proofing.title_using(db, collection_id=c.id)
    if in_use:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            f"The proofing \u201c{in_use}\u201d uses this collection. Delete that proofing first.",
        )
    leftovers: list = []
    for g in db.scalars(select(AccessGrant).where(AccessGrant.collection_id == c.id)):
        leftovers += _revoke(db, g, user, audit_action="grant.revoke", reason="collection_deleted")
    _audit(db, c, user, "collection.delete")
    db.flush()  # write the revocations now: the delete below removes those link rows by cascade
    db.execute(delete(Collection).where(Collection.id == c.id))
    db.commit()
    tombstones.run_and_commit(db, storage, leftovers)


def _usable_assets(db, event_id: uuid.UUID, ids: list[uuid.UUID]) -> set[uuid.UUID]:
    return set(
        db.scalars(
            select(MediaAsset.id).where(
                MediaAsset.id.in_(ids),
                MediaAsset.event_id == event_id,
                MediaAsset.deleted_at.is_(None),
            )
        )
    )


def _total(db, c: Collection) -> int:
    return (
        db.scalar(
            select(func.count())
            .select_from(MediaAsset)
            .where(
                MediaAsset.event_id == c.event_id,
                MediaAsset.deleted_at.is_(None),
                collections.member_of(c.id),
            )
        )
        or 0
    )


@router.put("/collections/{collection_id}/items", response_model=ItemsOut)
def add_items(
    collection_id: uuid.UUID, body: AssetIdsIn, user: CurrentUser, db: DbSession
) -> ItemsOut:
    """Put photos in a (manual) collection. Photos already in it, or of another event, are skipped."""
    c, _event = _load(db, user, collection_id)
    if c.kind != "manual":
        raise HTTPException(
            status.HTTP_409_CONFLICT, "A tag collection fills itself: tag the photos instead"
        )
    ids = list(dict.fromkeys(body.asset_ids))
    usable = _usable_assets(db, c.event_id, ids)
    skipped = [{"id": str(i), "reason": "Photo not found"} for i in ids if i not in usable]
    changed = 0
    if usable:
        added = db.execute(
            pg_insert(CollectionItem)
            .values(
                [{"collection_id": c.id, "asset_id": i, "event_id": c.event_id} for i in usable]
            )
            .on_conflict_do_nothing()
            .returning(CollectionItem.asset_id)
        ).all()  # only the photos that were not in it yet come back
        changed = len(added)
    if changed:
        _audit(db, c, user, "collection.items_add", count=changed)
    db.commit()
    return ItemsOut(changed=changed, skipped=skipped, total=_total(db, c))


@router.post("/collections/{collection_id}/items/remove", response_model=ItemsOut)
def remove_items(
    collection_id: uuid.UUID, body: AssetIdsIn, user: CurrentUser, db: DbSession
) -> ItemsOut:
    c, _event = _load(db, user, collection_id)
    if c.kind != "manual":
        raise HTTPException(
            status.HTTP_409_CONFLICT, "A tag collection fills itself: change the photos' tags"
        )
    gone = db.execute(
        delete(CollectionItem)
        .where(CollectionItem.collection_id == c.id, CollectionItem.asset_id.in_(body.asset_ids))
        .returning(CollectionItem.asset_id)
    ).all()
    changed = len(gone)
    if changed:
        _audit(db, c, user, "collection.items_remove", count=changed)
    db.commit()
    return ItemsOut(changed=changed, skipped=[], total=_total(db, c))
