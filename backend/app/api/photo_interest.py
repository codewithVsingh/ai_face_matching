"""Phase 27: which photos guests loved and downloaded (the studio's side).

Counts only. A guest, a session, an address or a time never appears: the numbers come from
`asset_tally`, which keeps one pair of counters per photo. Needs `analytics.view`; the file export needs
the plan's full analytics (as the other analytics export does)."""

from __future__ import annotations

import csv
import io
import re
import uuid
from typing import Annotated, Literal

from fastapi import APIRouter, Query, Response
from pydantic import BaseModel
from sqlalchemy import func, select

from app.billing import entitlements
from app.deps import CurrentUser, DbSession, load_event
from app.models import AssetTally, MediaAsset, Organization
from app.proofing_export import neutralise
from app.ratelimit import enforce

router = APIRouter(prefix="/api", tags=["photo-interest"])

Sort = Literal["hearts", "downloads"]


class InterestRow(BaseModel):
    asset_id: uuid.UUID
    original_filename: str
    thumb_url: str
    hearts: int
    downloads: int
    hidden: bool


class InterestPage(BaseModel):
    total_photos: int  # photos with at least one heart or download
    total_hearts: int
    total_downloads: int
    items: list[InterestRow]


def _rows(db, event_id: uuid.UUID, sort: Sort, limit: int, offset: int = 0):
    order = AssetTally.hearts if sort == "hearts" else AssetTally.downloads
    other = AssetTally.downloads if sort == "hearts" else AssetTally.hearts
    return db.execute(
        select(MediaAsset, AssetTally)
        .join(AssetTally, AssetTally.asset_id == MediaAsset.id)
        .where(
            AssetTally.event_id == event_id,
            MediaAsset.deleted_at.is_(None),
            (AssetTally.hearts > 0) | (AssetTally.downloads > 0),
        )
        .order_by(order.desc(), other.desc(), MediaAsset.original_filename, MediaAsset.id)
        .limit(limit)
        .offset(offset)
    ).all()


@router.get("/events/{event_id}/photo-interest", response_model=InterestPage)
def photo_interest(
    event_id: uuid.UUID,
    user: CurrentUser,
    db: DbSession,
    sort: Sort = "hearts",
    limit: Annotated[int, Query(ge=1, le=200)] = 60,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> InterestPage:
    event = load_event(db, user, event_id, need="analytics.view")
    entitlements.require_feature(db, db.get(Organization, event.org_id), "analytics_basic")
    enforce(db, "analytics.read", f"user:{user.id}")
    live = (
        AssetTally.event_id == event.id,
        MediaAsset.deleted_at.is_(None),
        (AssetTally.hearts > 0) | (AssetTally.downloads > 0),
    )
    total, hearts, downloads = db.execute(
        select(func.count(), func.coalesce(func.sum(AssetTally.hearts), 0), func.coalesce(func.sum(AssetTally.downloads), 0))
        .select_from(AssetTally)
        .join(MediaAsset, MediaAsset.id == AssetTally.asset_id)
        .where(*live)
    ).one()
    return InterestPage(
        total_photos=int(total),
        total_hearts=int(hearts),
        total_downloads=int(downloads),
        items=[
            InterestRow(
                asset_id=a.id,
                original_filename=a.original_filename,
                thumb_url=f"/api/assets/{a.id}/thumb",
                hearts=t.hearts,
                downloads=t.downloads,
                hidden=a.hidden_at is not None,
            )
            for a, t in _rows(db, event.id, sort, limit, offset)
        ],
    )


@router.get("/events/{event_id}/photo-interest.csv")
def photo_interest_csv(
    event_id: uuid.UUID, user: CurrentUser, db: DbSession, sort: Sort = "hearts"
) -> Response:
    """Every counted photo as a file (built now, never stored): file name, hearts, downloads. The file
    names are the photographer's own, so the list can be pasted into a catalogue search."""
    event = load_event(db, user, event_id, need="analytics.view")
    entitlements.require_feature(db, db.get(Organization, event.org_id), "analytics_full")
    enforce(db, "analytics.read", f"user:{user.id}")
    out = io.StringIO(newline="")
    w = csv.writer(out, lineterminator="\r\n")
    w.writerow(["file_name", "hearts", "downloads"])
    for a, t in _rows(db, event.id, sort, 100000):
        w.writerow([neutralise(a.original_filename), t.hearts, t.downloads])
    slug = re.sub(r"[^a-z0-9]+", "-", event.name.lower()).strip("-")[:40] or "event"
    return Response(
        content=b"\xef\xbb\xbf" + out.getvalue().encode("utf-8"),
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="{slug}-photo-interest.csv"',
            "Cache-Control": "no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )
