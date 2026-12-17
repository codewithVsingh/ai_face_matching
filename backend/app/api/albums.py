from __future__ import annotations

import uuid
from collections import defaultdict
from typing import Annotated

from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel, Field, StringConstraints
from sqlalchemy import delete, func, select, text, update
from sqlalchemy.orm import Session

from app import proofing
from app.audit import audit
from app.deps import CurrentUser, DbSession, load_album, load_event, load_folder
from app.models import MAX_FOLDER_DEPTH, Album, Folder, MediaAsset

router = APIRouter(prefix="/api", tags=["albums"])

Title = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
FolderName = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=200, pattern=r"^[^/\\]+$"),
]


class AlbumIn(BaseModel):
    title: Title


class AlbumPatch(BaseModel):
    title: Title | None = None
    cover_asset_id: uuid.UUID | None = None  # explicit null goes back to the automatic cover
    cover_x: int | None = Field(default=None, ge=0, le=100)
    cover_y: int | None = Field(default=None, ge=0, le=100)


class AlbumOrder(BaseModel):
    ids: list[uuid.UUID]


class AlbumOut(BaseModel):
    id: uuid.UUID
    event_id: uuid.UUID
    title: str
    position: int
    asset_count: int = 0  # photos in the album, trash not counted
    cover_asset_id: uuid.UUID | None = None
    cover_url: str | None = None
    cover_is_custom: bool = False
    cover_x: int = 50
    cover_y: int = 50


class FolderIn(BaseModel):
    name: FolderName
    parent_id: uuid.UUID | None = None


class FolderPatch(BaseModel):
    name: FolderName | None = None
    parent_id: uuid.UUID | None = None  # explicit null moves the folder to the album root
    cover_asset_id: uuid.UUID | None = None  # explicit null goes back to the automatic cover


class FolderOut(BaseModel):
    id: uuid.UUID
    album_id: uuid.UUID
    parent_id: uuid.UUID | None
    name: str
    depth: int
    asset_count: int = 0  # photos in this folder and the folders inside it, trash not counted
    cover_asset_id: uuid.UUID | None = None
    cover_url: str | None = None
    cover_is_custom: bool = False


def _thumb(asset_id: uuid.UUID | None) -> str | None:
    return f"/api/assets/{asset_id}/thumb" if asset_id else None


def _custom_covers(db, event_id: uuid.UUID) -> dict[uuid.UUID, uuid.UUID]:
    """Chosen covers that still point at a usable photo (not in the trash, not failed)."""
    ok = {
        r.id
        for r in db.execute(
            select(MediaAsset.id).where(
                MediaAsset.event_id == event_id,
                MediaAsset.deleted_at.is_(None),
                MediaAsset.status == "ready",
            )
        )
    }
    out: dict[uuid.UUID, uuid.UUID] = {}
    for model in (Album, Folder):
        for r in db.execute(
            select(model.id, model.cover_asset_id).where(
                model.event_id == event_id, model.cover_asset_id.is_not(None)
            )
        ):
            if r.cover_asset_id in ok:
                out[r.id] = r.cover_asset_id
    return out


def tree(db: Session, event_id: uuid.UUID) -> tuple[list[AlbumOut], list[FolderOut]]:
    """Every album and folder of an event with accurate counts and covers, in three queries."""
    albums = list(
        db.scalars(
            select(Album)
            .where(Album.event_id == event_id)
            .order_by(Album.position, Album.created_at)
        )
    )
    folders = list(
        db.scalars(
            select(Folder).where(Folder.event_id == event_id).order_by(Folder.depth, Folder.name)
        )
    )
    direct: dict[tuple, int] = defaultdict(int)  # (album_id, folder_id) -> photos
    for r in db.execute(
        select(MediaAsset.album_id, MediaAsset.folder_id, func.count().label("n"))
        .where(
            MediaAsset.event_id == event_id,
            MediaAsset.deleted_at.is_(None),
            MediaAsset.album_id.is_not(None),
        )
        .group_by(MediaAsset.album_id, MediaAsset.folder_id)
    ):
        direct[(r.album_id, r.folder_id)] = r.n
    by_id = {f.id: f for f in folders}
    sub_count: dict[uuid.UUID, int] = defaultdict(int)
    for f in folders:  # fold every folder's own photos into itself and all its ancestors
        n = direct.get((f.album_id, f.id), 0)
        cur: Folder | None = f
        while cur is not None and n:
            sub_count[cur.id] += n
            cur = by_id.get(cur.parent_id) if cur.parent_id else None
    album_count: dict[uuid.UUID, int] = defaultdict(int)
    for (album_id, _folder_id), n in direct.items():
        album_count[album_id] += n

    custom = _custom_covers(db, event_id)
    auto_album: dict[uuid.UUID, uuid.UUID] = {}
    auto_folder: dict[uuid.UUID, uuid.UUID] = {}
    for r in db.execute(
        text(
            "SELECT DISTINCT ON (album_id, folder_id) id, album_id, folder_id FROM media_asset "
            "WHERE event_id = :e AND deleted_at IS NULL AND status = 'ready' "
            "AND album_id IS NOT NULL "
            "ORDER BY album_id, folder_id NULLS FIRST, captured_at NULLS LAST, created_at, id"
        ),
        {"e": event_id},
    ):
        auto_album.setdefault(r.album_id, r.id)
        if r.folder_id:
            cur = by_id.get(r.folder_id)
            while cur is not None:  # a folder with no photo of its own borrows one from inside
                auto_folder.setdefault(cur.id, r.id)
                cur = by_id.get(cur.parent_id) if cur.parent_id else None
    album_out = []
    for a in albums:
        is_custom = a.id in custom
        cid = custom.get(a.id) or auto_album.get(a.id)
        album_out.append(
            AlbumOut(
                id=a.id,
                event_id=a.event_id,
                title=a.title,
                position=a.position,
                asset_count=album_count.get(a.id, 0),
                cover_asset_id=cid,
                cover_url=_thumb(cid),
                cover_is_custom=is_custom,
                cover_x=a.cover_x if is_custom else 50,
                cover_y=a.cover_y if is_custom else 50,
            )
        )
    folder_out = []
    for f in folders:
        cid = custom.get(f.id) or auto_folder.get(f.id)
        folder_out.append(
            FolderOut(
                id=f.id,
                album_id=f.album_id,
                parent_id=f.parent_id,
                name=f.name,
                depth=f.depth,
                asset_count=sub_count.get(f.id, 0),
                cover_asset_id=cid,
                cover_url=_thumb(cid),
                cover_is_custom=f.id in custom,
            )
        )
    return album_out, folder_out


def _album_out(db, album: Album) -> AlbumOut:
    albums, _ = tree(db, album.event_id)
    return next(a for a in albums if a.id == album.id)


def _folder_out(db, folder: Folder) -> FolderOut:
    _, folders = tree(db, folder.event_id)
    return next(f for f in folders if f.id == folder.id)


def _lock_names(db, scope: uuid.UUID) -> None:
    """Serialise name checks within one event/album so two requests cannot both claim a name."""
    db.execute(text("SELECT pg_advisory_xact_lock(hashtext(:k))"), {"k": f"names:{scope}"})


def _album_name_taken(db, event_id: uuid.UUID, title: str, except_id=None) -> bool:
    q = select(Album.id).where(
        Album.event_id == event_id, func.lower(Album.title) == title.strip().lower()
    )
    if except_id:
        q = q.where(Album.id != except_id)
    return db.scalar(q) is not None


def _folder_name_taken(db, album_id, parent_id, name: str, except_id=None) -> bool:
    q = select(Folder.id).where(
        Folder.album_id == album_id, func.lower(Folder.name) == name.strip().lower()
    )
    q = q.where(Folder.parent_id.is_(None) if parent_id is None else Folder.parent_id == parent_id)
    if except_id:
        q = q.where(Folder.id != except_id)
    return db.scalar(q) is not None


def _check_cover(db, asset_id: uuid.UUID, album_id: uuid.UUID, folder_ids: list[uuid.UUID] | None):
    """A cover must be a usable photo that really is in that album (or folder and its subfolders)."""
    q = select(MediaAsset.id).where(
        MediaAsset.id == asset_id,
        MediaAsset.album_id == album_id,
        MediaAsset.deleted_at.is_(None),
        MediaAsset.status == "ready",
    )
    if folder_ids is not None:
        q = q.where(MediaAsset.folder_id.in_(folder_ids))
    if db.scalar(q) is None:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "The cover must be a ready photo that is in this collection",
        )


# ---- albums -----------------------------------------------------------------------------------
@router.post(
    "/events/{event_id}/albums", response_model=AlbumOut, status_code=status.HTTP_201_CREATED
)
def create_album(event_id: uuid.UUID, body: AlbumIn, user: CurrentUser, db: DbSession) -> AlbumOut:
    event = load_event(db, user, event_id, need="albums.write")
    _lock_names(db, event.id)
    if _album_name_taken(db, event.id, body.title):
        raise HTTPException(
            status.HTTP_409_CONFLICT, f"An album called “{body.title}” already exists"
        )
    position = (
        db.scalar(select(func.max(Album.position)).where(Album.event_id == event.id)) or 0
    ) + 1
    album = Album(
        org_id=event.org_id, event_id=event.id, title=body.title.strip(), position=position
    )
    db.add(album)
    db.flush()
    audit(
        db,
        "album.create",
        org_id=event.org_id,
        event_id=event.id,
        actor=user.id,
        object_type="album",
        object_id=album.id,
    )
    db.commit()
    return _album_out(db, album)


@router.get("/events/{event_id}/albums", response_model=list[AlbumOut])
def list_albums(event_id: uuid.UUID, user: CurrentUser, db: DbSession) -> list[AlbumOut]:
    event = load_event(db, user, event_id, need="assets.read")
    return tree(db, event.id)[0]


@router.post("/events/{event_id}/albums/order", response_model=list[AlbumOut])
def order_albums(
    event_id: uuid.UUID, body: AlbumOrder, user: CurrentUser, db: DbSession
) -> list[AlbumOut]:
    """Put the albums in the given order. The list must name every album of the event once."""
    event = load_event(db, user, event_id, need="albums.write")
    _lock_names(db, event.id)
    have = set(db.scalars(select(Album.id).where(Album.event_id == event.id)))
    if len(body.ids) != len(set(body.ids)) or set(body.ids) != have:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, "The order must list every album exactly once"
        )
    for pos, album_id in enumerate(body.ids, start=1):
        db.execute(update(Album).where(Album.id == album_id).values(position=pos))
    audit(
        db,
        "album.order",
        org_id=event.org_id,
        event_id=event.id,
        actor=user.id,
        object_type="event",
        object_id=event.id,
    )
    db.commit()
    return tree(db, event.id)[0]


@router.patch("/albums/{album_id}", response_model=AlbumOut)
def rename_album(
    album_id: uuid.UUID, body: AlbumPatch, user: CurrentUser, db: DbSession
) -> AlbumOut:
    album = load_album(db, user, album_id, "albums.write")
    sent = body.model_fields_set & {"title", "cover_asset_id", "cover_x", "cover_y"}
    if not sent:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Nothing to change")
    if "title" in sent and body.title is not None:
        _lock_names(db, album.event_id)
        if _album_name_taken(db, album.event_id, body.title, album.id):
            raise HTTPException(
                status.HTTP_409_CONFLICT, f"An album called “{body.title}” already exists"
            )
        album.title = body.title.strip()
    cover_changed = False
    if "cover_asset_id" in sent:
        if body.cover_asset_id is not None:
            _check_cover(db, body.cover_asset_id, album.id, None)
            if album.cover_asset_id != body.cover_asset_id:
                if "cover_x" not in sent:
                    album.cover_x = 50
                if "cover_y" not in sent:
                    album.cover_y = 50
            album.cover_asset_id = body.cover_asset_id
        else:
            album.cover_asset_id = None
            album.cover_x = 50
            album.cover_y = 50
        cover_changed = True
    if "cover_x" in sent:
        if body.cover_x is None:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT, "Cover position must be between 0 and 100"
            )
        if album.cover_asset_id is not None:
            album.cover_x = body.cover_x
            cover_changed = True
    if "cover_y" in sent:
        if body.cover_y is None:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT, "Cover position must be between 0 and 100"
            )
        if album.cover_asset_id is not None:
            album.cover_y = body.cover_y
            cover_changed = True
    if cover_changed:
        audit(
            db,
            "album.cover",
            org_id=album.org_id,
            event_id=album.event_id,
            actor=user.id,
            object_type="album",
            object_id=album.id,
        )
    db.commit()
    return _album_out(db, album)


@router.delete("/albums/{album_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_album(album_id: uuid.UUID, user: CurrentUser, db: DbSession) -> None:
    """Deletes the album and its folders. Photos are NOT deleted: they become unfiled."""
    album = load_album(db, user, album_id, "albums.write")
    in_use = proofing.title_using(db, album_id=album.id)
    if in_use:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            f"The proofing \u201c{in_use}\u201d uses this album. Delete that proofing first.",
        )
    db.execute(
        update(MediaAsset)
        .where(MediaAsset.album_id == album.id)
        .values(folder_id=None, album_id=None)
    )
    audit(
        db,
        "album.delete",
        org_id=album.org_id,
        event_id=album.event_id,
        actor=user.id,
        object_type="album",
        object_id=album.id,
    )
    db.execute(delete(Album).where(Album.id == album.id))
    db.commit()


# ---- folders ----------------------------------------------------------------------------------
@router.post(
    "/albums/{album_id}/folders", response_model=FolderOut, status_code=status.HTTP_201_CREATED
)
def create_folder(
    album_id: uuid.UUID, body: FolderIn, user: CurrentUser, db: DbSession
) -> FolderOut:
    album = load_album(db, user, album_id, "albums.write")
    _lock_names(db, album.id)
    if _folder_name_taken(db, album.id, body.parent_id, body.name):
        raise HTTPException(
            status.HTTP_409_CONFLICT, f"A folder called “{body.name}” already exists here"
        )
    depth = 1
    if body.parent_id:
        parent = db.scalar(
            select(Folder).where(Folder.id == body.parent_id, Folder.album_id == album.id)
        )
        if parent is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Parent folder not found")
        depth = parent.depth + 1
    if depth > MAX_FOLDER_DEPTH:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            f"Folders can be nested at most {MAX_FOLDER_DEPTH} levels deep",
        )
    folder = Folder(
        event_id=album.event_id,
        album_id=album.id,
        parent_id=body.parent_id,
        name=body.name.strip(),
        depth=depth,
    )
    db.add(folder)
    db.flush()
    audit(
        db,
        "folder.create",
        org_id=album.org_id,
        event_id=album.event_id,
        actor=user.id,
        object_type="folder",
        object_id=folder.id,
    )
    db.commit()
    return _folder_out(db, folder)


@router.get("/albums/{album_id}/folders", response_model=list[FolderOut])
def list_folders(album_id: uuid.UUID, user: CurrentUser, db: DbSession) -> list[FolderOut]:
    album = load_album(db, user, album_id, "assets.read")
    return [f for f in tree(db, album.event_id)[1] if f.album_id == album.id]


_SUBTREE_SQL = text(
    """
    WITH RECURSIVE sub AS (
        SELECT id, depth FROM folder WHERE id = :root
        UNION ALL
        SELECT f.id, f.depth FROM folder f JOIN sub s ON f.parent_id = s.id
    ) SELECT id, depth FROM sub
    """
)


@router.patch("/folders/{folder_id}", response_model=FolderOut)
def update_folder(
    folder_id: uuid.UUID, body: FolderPatch, user: CurrentUser, db: DbSession
) -> FolderOut:
    folder = load_folder(db, user, folder_id, "albums.write")
    changes = body.model_dump(exclude_unset=True)
    new_parent = changes.get("parent_id", folder.parent_id)
    new_name = (changes.get("name") or folder.name).strip()
    if "name" in changes or "parent_id" in changes:
        _lock_names(db, folder.album_id)
    if ("name" in changes or "parent_id" in changes) and _folder_name_taken(
        db, folder.album_id, new_parent, new_name, folder.id
    ):
        raise HTTPException(
            status.HTTP_409_CONFLICT, f"A folder called “{new_name}” already exists there"
        )
    if changes.get("name"):
        folder.name = new_name
    if "parent_id" in changes and changes["parent_id"] != folder.parent_id:
        _move(db, folder, changes["parent_id"])
    if "cover_asset_id" in changes:
        if changes["cover_asset_id"] is not None:
            ids = [r.id for r in db.execute(_SUBTREE_SQL, {"root": folder.id})]
            _check_cover(db, changes["cover_asset_id"], folder.album_id, ids)
        folder.cover_asset_id = changes["cover_asset_id"]
    db.commit()
    db.refresh(folder)
    return _folder_out(db, folder)


def _move(db, folder: Folder, new_parent_id: uuid.UUID | None) -> None:
    subtree = {row.id: row.depth for row in db.execute(_SUBTREE_SQL, {"root": folder.id})}
    new_depth = 1
    if new_parent_id is not None:
        if new_parent_id in subtree:  # into itself or one of its own descendants => cycle
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT,
                "A folder cannot be moved into itself or its own subfolder",
            )
        parent = db.scalar(
            select(Folder).where(Folder.id == new_parent_id, Folder.album_id == folder.album_id)
        )
        if parent is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Parent folder not found")
        new_depth = parent.depth + 1
    delta = new_depth - folder.depth
    if max(subtree.values()) + delta > MAX_FOLDER_DEPTH:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            f"Folders can be nested at most {MAX_FOLDER_DEPTH} levels deep",
        )
    folder.parent_id = new_parent_id
    db.flush()
    db.execute(
        update(Folder).where(Folder.id.in_(list(subtree))).values(depth=Folder.depth + delta)
    )


@router.delete("/folders/{folder_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_folder(folder_id: uuid.UUID, user: CurrentUser, db: DbSession) -> None:
    """Deletes the folder and its subfolders. Photos are kept in the album (unfiled)."""
    folder = load_folder(db, user, folder_id, "albums.write")
    album = db.get(Album, folder.album_id)
    subtree = [row.id for row in db.execute(_SUBTREE_SQL, {"root": folder.id})]
    db.execute(update(MediaAsset).where(MediaAsset.folder_id.in_(subtree)).values(folder_id=None))
    audit(
        db,
        "folder.delete",
        org_id=album.org_id,
        event_id=folder.event_id,
        actor=user.id,
        object_type="folder",
        object_id=folder.id,
    )
    db.execute(delete(Folder).where(Folder.id == folder.id))
    db.commit()
