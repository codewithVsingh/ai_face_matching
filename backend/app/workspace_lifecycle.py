"""Deleting an event or a whole workspace, and handing a workspace to someone else (22.2).

A workspace is scheduled for deletion 14 days ahead; meanwhile its guest links and public pages are
closed and any owner can call it off. Then every event goes the same way a single deleted event does
(tombstone, files removed with retries) and every other workspace record is removed. The workspace row
stays as an empty shell, because the platform's invoices to it have to be kept."""

from __future__ import annotations

import logging
import uuid
from datetime import UTC, datetime, timedelta

from fastapi import HTTPException, status
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app import mailer, mailtext, notifications, outbox, tombstones
from app import register as deletion_register
from app.audit import audit
from app.billing import autopay
from app.db import Base
from app.models import (
    UPLOAD_ACTIVE_STATES,
    Event,
    ExportJob,
    MediaAsset,
    Membership,
    Organization,
    StorageObject,
    UploadSession,
    User,
)
from app.storage.base import StorageAdapter, StorageError, export_key
from app.storage.registry import resolve

log = logging.getLogger("afm.workspace")

GRACE_DAYS = 14
# Kept when a workspace is deleted: the platform's own accounting, the proof of what was deleted and
# the activity log (ids only).
KEPT_TABLES = frozenset(
    {"audit_event", "billing_invoice", "billing_profile", "deletion_tombstone", "payment_event",
     "gateway_refund", "gateway_subscription"}
)


def purge_event(db: Session, storage: StorageAdapter, event: Event, actor: uuid.UUID | None):
    """Delete one event's rows (the caller commits, then calls `finish_purge` with the result)."""
    keys = [
        tombstones.entry(b, k)
        for b, k in db.execute(
            select(StorageObject.backend, StorageObject.key)
            .join(MediaAsset, MediaAsset.id == StorageObject.asset_id)
            .where(MediaAsset.event_id == event.id)
        )
    ]
    # download ZIPs: the key follows from the export id, so even one still being built is covered
    # (one being built has no recorded provider yet: cover the provider new files go to as well)
    for e in db.scalars(
        select(ExportJob).where(ExportJob.event_id == event.id, ExportJob.state != "expired")
    ):
        zip_key = export_key(e.org_id, e.event_id, e.id)
        keys.append(tombstones.entry(e.storage_backend, zip_key))
        if e.storage_backend is None:
            keys.append(tombstones.entry(storage.name, zip_key))
    # uploads still in flight: their staging objects (and any half-sent multipart upload) go too
    in_flight = db.execute(
        select(
            UploadSession.provider,
            UploadSession.bucket,
            UploadSession.staging_key,
            UploadSession.upload_id,
        ).where(UploadSession.event_id == event.id, UploadSession.state.in_(UPLOAD_ACTIVE_STATES))
    ).all()
    keys += [tombstones.entry(provider, key) for provider, _bucket, key, _uid in in_flight]
    asset_count = db.query(MediaAsset).filter(MediaAsset.event_id == event.id).count()
    tombstone = tombstones.record(
        db,
        org_id=event.org_id,
        event_id=event.id,
        kind="event",
        subject_id=event.id,
        keys=keys,
        asset_count=asset_count,
        actor=actor,
    )
    audit(
        db,
        "event.delete",
        org_id=event.org_id,
        event_id=event.id,
        actor=actor,
        object_type="event",
        object_id=event.id,
        assets=asset_count,
    )
    tombstone_id = tombstone.id
    db.delete(event)  # cascades to albums, assets, links, guest sessions, matches, exports, jobs
    db.flush()
    return tombstone_id, in_flight


def finish_purge(db: Session, storage: StorageAdapter, purged: list) -> None:
    """After the commit: stop half-sent uploads and remove the files."""
    for _tombstone, in_flight in purged:
        for provider, bucket, key, upload_id in in_flight:
            if upload_id:  # a half-sent multipart upload is invisible to delete(): abort it
                try:
                    resolve(storage, provider, bucket).abort_multipart(key, upload_id)
                except StorageError:
                    log.warning("could not abort an upload of a deleted event; the sweep will")
    tombstones.run_and_commit(db, storage, [t for t, _ in purged])


# ---- the whole workspace --------------------------------------------------------------------------
def owners(db: Session, org_id: uuid.UUID) -> list[User]:
    return list(
        db.scalars(
            select(User)
            .join(Membership, Membership.user_id == User.id)
            .where(Membership.org_id == org_id, Membership.role == "owner", User.is_active.is_(True))
        )
    )


def _tell_owners(db: Session, org: Organization, kind: str, message: tuple[str, str]) -> None:
    subject, body = message
    for person in owners(db, org.id):
        outbox.enqueue(db, kind=kind, to_email=person.email, subject=subject, body=body, org_id=org.id)


def request_deletion(db: Session, org: Organization, actor: User) -> datetime:
    if org.deletion_due_at is None:
        now = datetime.now(UTC)
        org.deletion_requested_at, org.deletion_due_at = now, now + timedelta(days=GRACE_DAYS)
        org.deletion_requested_by = actor.id
        # no further automatic charges, at once (keeping the workspace means setting it up again)
        autopay.stop(db, org.id)
        autopay.flush_cancels(db, org.id)
        day = f"{org.deletion_due_at:%d %B %Y}"
        _tell_owners(
            db, org, "workspace.deletion_scheduled",
            mailtext.workspace_deletion(org.name, actor.display_name, day, mailer.absolute_url("/app/settings/workspaces")),
        )
        notifications.notify(
            db, org.id, notifications.admins_of(db, org.id), "workspace.deletion_scheduled",
            f"This workspace will be deleted on {day}", link="/app/settings/workspaces", skip=actor.id,
        )
        audit(db, "workspace.deletion_requested", org_id=org.id, actor=actor.id,
              object_type="organization", object_id=org.id)
    return org.deletion_due_at


def cancel_deletion(db: Session, org: Organization, actor: User) -> None:
    if org.deletion_due_at is None:
        return
    org.deletion_requested_at = org.deletion_due_at = org.deletion_requested_by = None
    audit(db, "workspace.deletion_cancelled", org_id=org.id, actor=actor.id,
          object_type="organization", object_id=org.id)


def strip(db: Session, org: Organization) -> None:
    """Remove every record of the workspace except what must be kept, and blank the row itself.
    Idempotent (also used when a restored backup is reconciled)."""
    for table in reversed(Base.metadata.sorted_tables):  # children before parents
        if "org_id" in table.c and table.name not in KEPT_TABLES:
            db.execute(delete(table).where(table.c.org_id == org.id))
    org.name = "Deleted workspace"
    org.business_type = org.description = org.contact_email = org.contact_phone = None
    org.website = org.location = org.brand_color = None
    org.social_links, org.settings = {}, {}
    org.interests, org.preferred_modules = [], []
    org.logo_data = org.logo_content_type = org.logo_sha256 = org.logo_updated_at = None
    org.storage_quota_bytes = None
    org.deletion_requested_at = org.deletion_due_at = org.deletion_requested_by = None
    org.suspended_at = org.suspended_reason = None
    org.deleted_at = datetime.now(UTC)


def delete_now(db: Session, storage: StorageAdapter, org: Organization, actor: uuid.UUID | None) -> None:
    """Carry out a workspace deletion. Commits."""
    purged = [
        purge_event(db, storage, event, actor)
        for event in db.scalars(select(Event).where(Event.org_id == org.id)).all()
    ]
    deletion_register.note(db, "workspace_deleted", str(org.id), org_id=org.id, best_effort=False)
    audit(db, "workspace.deleted", org_id=org.id, actor=actor,
          object_type="organization", object_id=org.id, events=len(purged))
    strip(db, org)
    db.commit()
    finish_purge(db, storage, purged)


def sweep(db: Session, storage: StorageAdapter, *, now: datetime | None = None) -> dict[str, int]:
    """Worker step: carry out workspace deletions that are due."""
    now = now or datetime.now(UTC)
    done = 0
    for org_id in db.scalars(select(Organization.id).where(Organization.deletion_due_at <= now)).all():
        org = db.get(Organization, org_id, with_for_update=True)
        if org is None or org.deletion_due_at is None or org.deletion_due_at > now:
            continue
        message = mailtext.workspace_deleted(org.name)
        people = [u.email for u in owners(db, org.id)]
        delete_now(db, storage, org, org.deletion_requested_by)
        for address in people:
            outbox.enqueue(db, kind="workspace.deleted", to_email=address, subject=message[0], body=message[1])
        db.commit()
        done += 1
    return {"deleted": done}


# ---- ownership ------------------------------------------------------------------------------------
def transfer_ownership(db: Session, org_id: uuid.UUID, actor: User, target_id: uuid.UUID) -> None:
    """The acting owner hands the workspace over: the other person becomes owner, the actor admin."""
    members = list(
        db.scalars(select(Membership).where(Membership.org_id == org_id).with_for_update())
    )
    mine = next((m for m in members if m.user_id == actor.id), None)
    target = next((m for m in members if m.user_id == target_id), None)
    if mine is None or mine.role != "owner":
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only an owner can hand over the workspace.")
    if target is None or target_id == actor.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Member not found")
    person = db.get(User, target_id)
    if person is None or not person.is_active or person.deletion_due_at is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, "That account cannot own a workspace.")
    target.role, target.permissions = "owner", []
    mine.role, mine.permissions = "admin", []
    audit(db, "workspace.ownership_transferred", org_id=org_id, actor=actor.id,
          object_type="user", object_id=target_id)
    notifications.notify(
        db, org_id, [target_id], "team.role_changed", "You are now the owner of this workspace",
        body=f"{actor.display_name} handed it over to you.", link="/app/team", skip=actor.id,
    )
