"""Phase 27.2: a guest's favourites, e-mailed to them, and (only if they also ask) shared with the studio.

Privacy rules kept here in one place:
* a list is a snapshot of photo ids with no link to a guest session, an access link or a lead;
* the address is stored ONLY when the guest asks to share the picks with the studio, and the studio
  sees it only after the address owner has pressed "yes" on the list page (so typing somebody else's
  address cannot put it on the studio's list);
* a list that was never shared is deleted when its link expires; a shared list is deleted 90 days after
  the event (like leads), with the event, when the event is archived, and on withdrawal."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, time, timedelta

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.models import Event, FavouriteList

LINK_DAYS = 30
PENDING_TTL = timedelta(hours=48)  # a share nobody confirmed
KEEP_AFTER_EVENT = timedelta(days=90)
MAX_PHOTOS = 500


def share_notice(studio: str) -> str:
    return (
        f"I would like {studio} to see which photos I picked and to contact me at this address about "
        "prints or albums. It is kept for at most 90 days after the event and I can withdraw at any time."
    )


def new_expiry(now: datetime) -> datetime:
    return now + timedelta(days=LINK_DAYS)


def sweep(db: Session, *, now: datetime | None = None) -> dict[str, int]:
    """Delete what must not be kept. Never needs a mail server."""
    now = now or datetime.now(UTC)
    # links that ran out, unless a confirmed share is still wanted by the studio
    ended = db.execute(
        delete(FavouriteList).where(
            FavouriteList.expires_at < now,
            FavouriteList.share_confirmed_at.is_(None),
        )
    ).rowcount
    # shares nobody confirmed within two days lose their address (and the list)
    stale = db.execute(
        delete(FavouriteList).where(
            FavouriteList.share_requested.is_(True),
            FavouriteList.share_confirmed_at.is_(None),
            FavouriteList.created_at < now - PENDING_TTL,
        )
    ).rowcount
    gone = 0
    rows = db.execute(
        select(FavouriteList.event_id, Event.state, Event.end_date, Event.event_date, func.min(FavouriteList.created_at))
        .join(Event, Event.id == FavouriteList.event_id)
        .group_by(FavouriteList.event_id, Event.state, Event.end_date, Event.event_date)
    ).all()
    for event_id, state, end_date, event_date, first_seen in rows:
        day = end_date or event_date
        reference = datetime.combine(day, time.max, tzinfo=UTC) if day else first_seen
        if state != "active" or day is not None and now > reference + KEEP_AFTER_EVENT:
            gone += db.execute(delete(FavouriteList).where(FavouriteList.event_id == event_id)).rowcount
        elif day is None:
            gone += db.execute(
                delete(FavouriteList).where(
                    FavouriteList.event_id == event_id, FavouriteList.created_at < now - KEEP_AFTER_EVENT
                )
            ).rowcount
    db.commit()
    return {"ended": ended, "stale": stale, "deleted": gone}


def photo_ids(row: FavouriteList) -> list[uuid.UUID]:
    out = []
    for x in row.asset_ids or []:
        try:
            out.append(uuid.UUID(str(x)))
        except ValueError:
            continue
    return out
