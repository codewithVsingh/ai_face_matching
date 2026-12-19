"""Phase 15 collections: who is in a collection, and the privacy rule that follows from it.

Everything here is a SQL clause over `media_asset`, so the ONE definition of "which photos may this
guest see" (`app.guest_deps.visible_filter`) stays a single query with no Python-side state:

* a collection holds photos by hand (`collection_item` rows) or by tag (every photo carrying the tag);
* a photo that is in ANY private collection of its event is visible only through a link made for a
  private collection that holds it. Event-wide links and album links never show it, and a link made
  for a public collection never shows a photo that is also in a private one.
"""

from __future__ import annotations

import uuid

from sqlalchemy import ColumnElement, any_, exists, or_, select
from sqlalchemy.orm import Session

from app.models import Collection, CollectionItem, MediaAsset


def member_of(collection_id: uuid.UUID) -> ColumnElement[bool]:
    """The photo is in this collection (a hand-picked row, or it carries the collection's tag)."""
    manual = exists(
        select(CollectionItem.asset_id).where(
            CollectionItem.collection_id == collection_id,
            CollectionItem.asset_id == MediaAsset.id,
        )
    ).correlate(MediaAsset)
    tagged = exists(
        select(Collection.id).where(
            Collection.id == collection_id,
            Collection.kind == "tag",
            Collection.tag == any_(MediaAsset.tags),
        )
    ).correlate(MediaAsset)
    return or_(manual, tagged)


def in_private(event_id: uuid.UUID) -> ColumnElement[bool]:
    """The photo is in at least one private collection of this event."""
    manual = exists(
        select(CollectionItem.asset_id)
        .join(Collection, Collection.id == CollectionItem.collection_id)
        .where(
            CollectionItem.asset_id == MediaAsset.id,
            Collection.event_id == event_id,
            Collection.private.is_(True),
        )
    ).correlate(MediaAsset)
    tagged = exists(
        select(Collection.id).where(
            Collection.event_id == event_id,
            Collection.private.is_(True),
            Collection.kind == "tag",
            Collection.tag == any_(MediaAsset.tags),
        )
    ).correlate(MediaAsset)
    return or_(manual, tagged)


def private_tags(db: Session, event_id: uuid.UUID) -> set[str]:
    """Tags that put a photo into a private collection. Taking such a tag off a photo makes the
    photo visible to more guests, so that is for workspace writers (like publishing a hidden photo)."""
    return set(
        db.scalars(
            select(Collection.tag).where(
                Collection.event_id == event_id,
                Collection.private.is_(True),
                Collection.kind == "tag",
            )
        )
    )


def is_private(collection_id: uuid.UUID) -> ColumnElement[bool]:
    return exists(
        select(Collection.id).where(Collection.id == collection_id, Collection.private.is_(True))
    )


def scope_clauses(
    event_id: uuid.UUID,
    album_id: uuid.UUID | None,
    collection_id: uuid.UUID | None,
    asset_id: uuid.UUID | None = None,
) -> list[ColumnElement[bool]]:
    """WHERE clauses for the photos a link (event, optional album or collection) may ever show,
    whatever their processing state: not hidden, not trashed, inside the scope and the privacy rule."""
    clauses: list[ColumnElement[bool]] = [
        MediaAsset.event_id == event_id,
        MediaAsset.hidden_at.is_(None),
        MediaAsset.deleted_at.is_(None),  # trashed photos are withdrawn from every guest view
    ]
    if album_id is not None:  # album-scoped link
        clauses.append(MediaAsset.album_id == album_id)
    if asset_id is not None:  # a quick-share link: that one photo, and still never a private one
        clauses.append(MediaAsset.id == asset_id)
    if collection_id is None:
        clauses.append(~in_private(event_id))
    else:  # collection-scoped link: its members, and never a private photo through a public link
        clauses.append(member_of(collection_id))
        clauses.append(or_(is_private(collection_id), ~in_private(event_id)))
    return clauses
