"""Membership-scoped storage accounting from recorded blobs, never a host disk scan."""

from __future__ import annotations

import uuid

from fastapi import APIRouter
from pydantic import BaseModel
from sqlalchemy import func, select

from app.deps import WRITE_ROLES, ActiveWorkspace, CurrentUser, DbSession
from app.models import (
    UPLOAD_ACTIVE_STATES,
    DeletionTombstone,
    Event,
    ExportJob,
    MediaAsset,
    Membership,
    Organization,
    StorageObject,
    UploadSession,
)

router = APIRouter(prefix="/api/account", tags=["account"])


class WorkspaceUsage(BaseModel):
    org_id: uuid.UUID
    org_name: str
    role: str
    original_bytes: int = 0
    preview_bytes: int = 0
    thumbnail_bytes: int = 0
    export_bytes: int = 0
    total_bytes: int = 0
    photo_count: int = 0
    event_count: int = 0
    pending_deletions: int = 0
    # Phase 6: what a quota would count, and what is in the trash / still being uploaded
    quota_bytes: int | None = None
    available_bytes: int | None = None
    reserved_bytes: int = 0
    pending_uploads: int = 0
    trashed_photo_count: int = 0


class UsageOut(BaseModel):
    total_bytes: int
    organizations: list[WorkspaceUsage]


@router.get("/usage", response_model=UsageOut)
def usage(user: CurrentUser, db: DbSession, active: ActiveWorkspace) -> UsageOut:
    q = (
        select(Organization.id, Organization.name, Membership.role)
        .join(Membership, Membership.org_id == Organization.id)
        .where(Membership.user_id == user.id, Membership.role.in_(WRITE_ROLES))
        .order_by(Organization.name, Organization.id)
    )
    if active:
        q = q.where(Organization.id == active)
    memberships = db.execute(q).all()
    workspaces = {
        oid: WorkspaceUsage(org_id=oid, org_name=name, role=role) for oid, name, role in memberships
    }
    if not workspaces:
        return UsageOut(total_bytes=0, organizations=[])
    ids = list(workspaces)
    kinds = {"original": "original_bytes", "preview": "preview_bytes", "thumb": "thumbnail_bytes"}
    for oid, kind, size in db.execute(
        select(StorageObject.org_id, StorageObject.kind, func.sum(StorageObject.byte_size))
        .where(StorageObject.org_id.in_(ids))
        .group_by(StorageObject.org_id, StorageObject.kind)
    ):
        if kind in kinds:
            setattr(workspaces[oid], kinds[kind], int(size or 0))
    for model, field in [(MediaAsset, "photo_count"), (Event, "event_count")]:
        for oid, count in db.execute(
            select(model.org_id, func.count()).where(model.org_id.in_(ids)).group_by(model.org_id)
        ):
            setattr(workspaces[oid], field, int(count))
    for oid, size in db.execute(
        select(ExportJob.org_id, func.sum(ExportJob.byte_size))
        .where(ExportJob.org_id.in_(ids), ExportJob.storage_key.is_not(None))
        .group_by(ExportJob.org_id)
    ):
        workspaces[oid].export_bytes = int(size or 0)
    for oid, count in db.execute(
        select(DeletionTombstone.org_id, func.count())
        .where(DeletionTombstone.org_id.in_(ids), DeletionTombstone.completed_at.is_(None))
        .group_by(DeletionTombstone.org_id)
    ):
        workspaces[oid].pending_deletions = int(count)
    from app import usage as usage_accounting

    for org in db.scalars(select(Organization).where(Organization.id.in_(ids))):
        row = workspaces[org.id]
        row.reserved_bytes = usage_accounting.reserved_bytes(db, org.id)
        row.quota_bytes = usage_accounting.quota_for(org)
        if row.quota_bytes is not None:
            charged = row.original_bytes + row.reserved_bytes
            row.available_bytes = max(row.quota_bytes - charged, 0)
    for oid, count in db.execute(
        select(UploadSession.org_id, func.count())
        .where(UploadSession.org_id.in_(ids), UploadSession.state.in_(UPLOAD_ACTIVE_STATES))
        .group_by(UploadSession.org_id)
    ):
        workspaces[oid].pending_uploads = int(count)
    for oid, count in db.execute(
        select(MediaAsset.org_id, func.count())
        .where(MediaAsset.org_id.in_(ids), MediaAsset.deleted_at.is_not(None))
        .group_by(MediaAsset.org_id)
    ):
        workspaces[oid].trashed_photo_count = int(count)
    for row in workspaces.values():
        row.total_bytes = (
            row.original_bytes + row.preview_bytes + row.thumbnail_bytes + row.export_bytes
        )
    return UsageOut(
        total_bytes=sum(w.total_bytes for w in workspaces.values()),
        organizations=list(workspaces.values()),
    )
