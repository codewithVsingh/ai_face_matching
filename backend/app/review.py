"""Phase 22 (P11-8): the approval queue for new uploads.

When an event has `review_new_uploads` on, a photo uploaded by a collaborator or organiser is created
`pending` AND hidden, so every guest, portfolio and export view that already skips hidden photos skips
it too. A member who may approve (`uploads.review`) approves it (it is shown as normal) or rejects it
(it goes to the trash, where it can be restored). Writers' own uploads are never held."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Event, MediaAsset, Membership
from app.permissions import EVENT_SCOPED_ROLES


def hold_if_needed(db: Session, event: Event, asset: MediaAsset, uploader: uuid.UUID | None) -> bool:
    """Mark a new asset pending (and hidden) when this event asks for review and the uploader is an
    event-scoped member. Returns whether it was held. Call before the asset is flushed."""
    if not event.review_new_uploads or uploader is None:
        return False
    role = db.scalar(
        select(Membership.role).where(
            Membership.org_id == event.org_id, Membership.user_id == uploader
        )
    )
    if role not in EVENT_SCOPED_ROLES:
        return False
    asset.review_state = "pending"
    asset.hidden_at = datetime.now(UTC)
    return True


def hold_guest_upload(asset: MediaAsset) -> None:
    """Phase 27.1: a photo a guest added is ALWAYS held (pending and hidden) until a team member
    approves it, whatever the event's own review setting says."""
    asset.review_state = "pending"
    asset.hidden_at = datetime.now(UTC)


def needs_face_scan_after_approval(asset: MediaAsset) -> bool:
    """A guest's photo is not face-scanned while it waits (strangers' faces enter face search only
    once the studio accepts the photo). Staff photos held for review are scanned as before."""
    return asset.uploaded_by is None and asset.source_grant_id is not None


def pending_count(db: Session, event_id: uuid.UUID) -> int:
    from sqlalchemy import func

    return (
        db.scalar(
            select(func.count()).where(
                MediaAsset.event_id == event_id,
                MediaAsset.review_state == "pending",
                MediaAsset.deleted_at.is_(None),
            )
        )
        or 0
    )
