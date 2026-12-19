"""Phase 27: anonymous per-photo counters (hearts and downloads).

Only a count per photo is kept: never the guest, the session, an address or a time. A staff preview is
not a guest and is never counted. Counters survive the guest sessions that produced them, so "most loved
photos" still answers after the visitors' sessions have been cleaned up."""

from __future__ import annotations

import uuid
from collections.abc import Iterable

from sqlalchemy import func
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.models import AssetTally


def bump(
    db: Session, event_id: uuid.UUID, asset_ids: Iterable[uuid.UUID], *, hearts: int = 0, downloads: int = 0
) -> None:
    """Add to (or take from) the counters of these photos, never below zero. Does not commit."""
    ids = list(dict.fromkeys(asset_ids))
    if not ids or (hearts == 0 and downloads == 0):
        return
    stmt = insert(AssetTally).values(
        [
            {"asset_id": i, "event_id": event_id, "hearts": max(hearts, 0), "downloads": max(downloads, 0)}
            for i in sorted(ids)  # one order everywhere: concurrent bumps cannot deadlock
        ]
    )
    db.execute(
        stmt.on_conflict_do_update(
            index_elements=[AssetTally.asset_id],
            set_={
                "hearts": func.greatest(AssetTally.hearts + hearts, 0),
                "downloads": func.greatest(AssetTally.downloads + downloads, 0),
            },
        )
    )
