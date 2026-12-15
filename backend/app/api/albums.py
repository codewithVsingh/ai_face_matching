from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel, StringConstraints
from sqlalchemy import delete, func, select, text, update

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


class AlbumOut(BaseModel):
    id: uuid.UUID
    event_id: uuid.UUID
    title: str
    position: int
    asset_count: int = 0


class FolderIn(BaseModel):
    name: FolderName
    parent_id: uuid.UUID | None = None


class FolderPatch(BaseModel):
    name: FolderName | None = None
    parent_id: uuid.UUID | None = None  # explicit null moves the folder to the album root


class FolderOut(BaseModel):
    id: uuid.UUID
    album_id: uuid.UUID
    parent_id: uuid.UUID | None
    name: str
    depth: int


def _album_out(db, album: Album) -> AlbumOut:
    n = (
        db.scalar(
            select(func.count()).select_from(MediaAsset).where(MediaAsset.album_id == album.id)
        )
        or 0
    )
    return AlbumOut(
        id=album.id,
        event_id=album.event_id,
        title=album.title,
        position=album.position,
        asset_count=n,
    )


# ---- albums -----------------------------------------------------------------------------------
@router.post(
    "/events/{event_id}/albums", response_model=AlbumOut, status_code=status.HTTP_201_CREATED
)
def create_album(event_id: uuid.UUID, body: AlbumIn, user: CurrentUser, db: DbSession) -> AlbumOut:
    event = load_event(db, user, event_id, need="albums.write")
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
    albums = db.scalars(
        select(Album).where(Album.event_id == event.id).order_by(Album.position, Album.created_at)
    )
    return [_album_out(db, a) for a in albums]


@router.patch("/albums/{album_id}", response_model=AlbumOut)
def rename_album(album_id: uuid.UUID, body: AlbumIn, user: CurrentUser, db: DbSession) -> AlbumOut:
    album = load_album(db, user, album_id, "albums.write")
    album.title = body.title.strip()
    db.commit()
    return _album_out(db, album)


@router.delete("/albums/{album_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_album(album_id: uuid.UUID, user: CurrentUser, db: DbSession) -> None:
    """Deletes the album and its folders. Photos are NOT deleted: they become unfiled."""
    album = load_album(db, user, album_id, "albums.write")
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
    return FolderOut.model_validate(folder, from_attributes=True)


@router.get("/albums/{album_id}/folders", response_model=list[FolderOut])
def list_folders(album_id: uuid.UUID, user: CurrentUser, db: DbSession) -> list[FolderOut]:
    album = load_album(db, user, album_id, "assets.read")
    rows = db.scalars(
        select(Folder).where(Folder.album_id == album.id).order_by(Folder.depth, Folder.name)
    )
    return [FolderOut.model_validate(f, from_attributes=True) for f in rows]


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
    if changes.get("name"):
        folder.name = changes["name"].strip()
    if "parent_id" in changes and changes["parent_id"] != folder.parent_id:
        _move(db, folder, changes["parent_id"])
    db.commit()
    db.refresh(folder)
    return FolderOut.model_validate(folder, from_attributes=True)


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
