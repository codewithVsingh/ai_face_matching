"""Photo Drive queries (Phase 10): one definition of "which photos" shared by the list, the summary
and the bulk actions, so "the selection", "this page" and "everything matching the filters" can never
disagree. Filtering, sorting and paging all happen in PostgreSQL."""

from __future__ import annotations

import re
import uuid
from datetime import UTC, date, datetime, time, timedelta
from typing import Annotated, Literal

from pydantic import BaseModel, Field, StringConstraints
from sqlalchemy import exists, func, select, text

from app import collections
from app.models import Collection, EventHighlight, MediaAsset

MAX_BULK = 2000  # photos one bulk action may touch
MAX_TAGS = 20  # per photo
_TAG = re.compile(r"^[\w][\w &'.\-]{0,29}$", re.UNICODE)

# "processing" in the UI means waiting or being prepared
STATUS_GROUPS = {"processing": ("uploaded", "processing")}
SORTS = ("default", "name", "captured", "size", "uploaded")

Short = Annotated[str, StringConstraints(strip_whitespace=True, max_length=100)]


class AssetScope(BaseModel):
    """Which photos of one event. Every field is optional; all given fields must match."""

    album_id: uuid.UUID | None = None
    collection_id: uuid.UUID | None = None  # photos in this collection (hand-picked or by its tag)
    folder_id: uuid.UUID | None = None
    include_subfolders: bool = False  # with folder_id: also the folders inside it
    unfiled: bool = False  # photos that are in no album
    status: Short | None = None  # comma separated; "processing" = uploaded + processing
    q: Short | None = None  # part of the file name
    favorite: bool | None = None
    highlight: bool | None = None  # in (or not in) the guest Highlights
    hidden: bool | None = None
    tag: Short | None = None
    uploaded_from: date | None = None
    uploaded_to: date | None = None
    captured_from: date | None = None
    captured_to: date | None = None
    camera_make: Short | None = None
    camera_model: Short | None = None
    image_format: Short | None = None
    recent_days: int | None = Field(default=None, ge=1, le=365)
    trash: bool = False


def clean_tag(raw: str) -> str | None:
    t = " ".join(raw.strip().lower().split())
    return t if _TAG.match(t) else None


def clean_tags(raw: list[str]) -> list[str]:
    out: list[str] = []
    for r in raw:
        t = clean_tag(r)
        if t is None:
            raise ValueError(
                f"“{r.strip()[:30]}” is not a valid tag (letters, digits, spaces, - & ' .)"
            )
        if t not in out:
            out.append(t)
    return out


def _like(value: str) -> str:
    return "%" + value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"


def folder_subtree_ids(db, folder_id: uuid.UUID) -> list[uuid.UUID]:
    rows = db.execute(
        text(
            "WITH RECURSIVE sub AS (SELECT id FROM folder WHERE id = :r "
            "UNION ALL SELECT f.id FROM folder f JOIN sub s ON f.parent_id = s.id) SELECT id FROM sub"
        ),
        {"r": folder_id},
    )
    return [r.id for r in rows]


def where_for(db, event_id: uuid.UUID, s: AssetScope) -> list:
    w = [MediaAsset.event_id == event_id]
    w.append(MediaAsset.deleted_at.is_not(None) if s.trash else MediaAsset.deleted_at.is_(None))
    if s.unfiled:
        w.append(MediaAsset.album_id.is_(None))
    if s.album_id:
        w.append(MediaAsset.album_id == s.album_id)
    if s.collection_id:
        # a collection of another event matches nothing
        w.append(
            exists(
                select(Collection.id).where(
                    Collection.id == s.collection_id, Collection.event_id == event_id
                )
            )
        )
        w.append(collections.member_of(s.collection_id))
    if s.folder_id:
        if s.include_subfolders:
            w.append(MediaAsset.folder_id.in_(folder_subtree_ids(db, s.folder_id)))
        else:
            w.append(MediaAsset.folder_id == s.folder_id)
    if s.status:
        names: list[str] = []
        for part in s.status.split(","):
            names += STATUS_GROUPS.get(part.strip(), (part.strip(),))
        w.append(MediaAsset.status.in_(names))
    if s.q:
        w.append(MediaAsset.original_filename.ilike(_like(s.q), escape="\\"))
    if s.favorite is not None:
        w.append(MediaAsset.favorite.is_(s.favorite))
    if s.highlight is not None:
        sub = select(EventHighlight.asset_id).where(EventHighlight.event_id == event_id)
        w.append(MediaAsset.id.in_(sub) if s.highlight else MediaAsset.id.not_in(sub))
    if s.hidden is not None:
        w.append(MediaAsset.hidden_at.is_not(None) if s.hidden else MediaAsset.hidden_at.is_(None))
    if s.tag:
        t = clean_tag(s.tag)
        w.append(MediaAsset.tags.contains([t]) if t else text("false"))
    day = timedelta(days=1)
    if s.uploaded_from:
        w.append(MediaAsset.created_at >= datetime.combine(s.uploaded_from, time.min, UTC))
    if s.uploaded_to:
        w.append(MediaAsset.created_at < datetime.combine(s.uploaded_to, time.min, UTC) + day)
    if s.captured_from:
        w.append(MediaAsset.captured_at >= datetime.combine(s.captured_from, time.min))
    if s.captured_to:
        w.append(MediaAsset.captured_at < datetime.combine(s.captured_to, time.min) + day)
    if s.camera_make:
        w.append(func.lower(MediaAsset.camera_make) == s.camera_make.lower())
    if s.camera_model:
        w.append(func.lower(MediaAsset.camera_model) == s.camera_model.lower())
    if s.image_format:
        w.append(func.lower(MediaAsset.image_format) == s.image_format.lower())
    if s.recent_days:
        w.append(MediaAsset.created_at >= datetime.now(UTC) - timedelta(days=s.recent_days))
    return w


def order_for(sort: str, direction: str) -> list:
    desc = direction == "desc"
    if sort == "name":
        key = func.lower(MediaAsset.original_filename)
    elif sort == "size":
        key = MediaAsset.byte_size
    elif sort == "uploaded":
        key = MediaAsset.created_at
    elif sort == "captured":
        key = MediaAsset.captured_at
    else:  # the established order: shooting time, then upload time
        return [
            MediaAsset.captured_at.asc().nulls_last(),
            MediaAsset.created_at,
            MediaAsset.id,
        ]
    ordered = key.desc().nulls_last() if desc else key.asc().nulls_last()
    return [ordered, MediaAsset.id]


Sort = Literal["default", "name", "captured", "size", "uploaded"]
Direction = Literal["asc", "desc"]
