"""Membership-scoped storage accounting from recorded blobs, never a host disk scan."""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime, time, timedelta
from typing import Annotated

from fastapi import APIRouter, Query
from pydantic import BaseModel
from sqlalchemy import func, or_, select

from app import permissions
from app.deps import ActiveWorkspace, CurrentUser, DbSession
from app.models import (
    UPLOAD_ACTIVE_STATES,
    Album,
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
def usage(
    user: CurrentUser,
    db: DbSession,
    active: ActiveWorkspace,
    file_type: Annotated[str | None, Query()] = None,
    event_id: Annotated[uuid.UUID | None, Query()] = None,
    album_id: Annotated[uuid.UUID | None, Query()] = None,
    from_date: Annotated[date | None, Query()] = None,
    to_date: Annotated[date | None, Query()] = None,
) -> UsageOut:
    q = (
        select(Organization.id, Organization.name, Membership.role, Membership.permissions)
        .join(Membership, Membership.org_id == Organization.id)
        .where(Membership.user_id == user.id)
        .order_by(Organization.name, Organization.id)
    )
    if active:
        q = q.where(Organization.id == active)
    memberships = [
        (oid, name, role)
        for oid, name, role, perms in db.execute(q).all()
        if permissions.has_perm(role, perms, "storage.view")
    ]
    workspaces = {
        oid: WorkspaceUsage(org_id=oid, org_name=name, role=role) for oid, name, role in memberships
    }
    if not workspaces:
        return UsageOut(total_bytes=0, organizations=[])
    ids = list(workspaces)

    kind_filter = file_type if file_type in {"original", "preview", "thumb"} else None
    format_filter = file_type if file_type in {"jpeg", "png", "webp"} else None
    zip_only = file_type == "zip"
    start_dt = datetime.combine(from_date, time.min, tzinfo=UTC) if from_date else None
    end_dt = (
        datetime.combine(to_date + timedelta(days=1), time.min, tzinfo=UTC)
        if to_date
        else None
    )

    asset_conds = [MediaAsset.org_id.in_(ids)]
    if event_id:
        asset_conds.append(MediaAsset.event_id == event_id)
    if album_id:
        asset_conds.append(MediaAsset.album_id == album_id)
    if start_dt:
        asset_conds.append(MediaAsset.created_at >= start_dt)
    if end_dt:
        asset_conds.append(MediaAsset.created_at < end_dt)
    if format_filter:
        asset_conds.append(
            or_(
                func.lower(MediaAsset.image_format) == format_filter,
                func.lower(MediaAsset.content_type) == f"image/{format_filter}",
            )
        )
    needs_asset_join = bool(event_id or album_id or start_dt or end_dt or format_filter)

    kinds = {"original": "original_bytes", "preview": "preview_bytes", "thumb": "thumbnail_bytes"}
    if not zip_only:
        so_q = select(StorageObject.org_id, StorageObject.kind, func.sum(StorageObject.byte_size))
        if needs_asset_join:
            so_q = so_q.join(MediaAsset, MediaAsset.id == StorageObject.asset_id).where(*asset_conds)
        else:
            so_q = so_q.where(StorageObject.org_id.in_(ids))
        if kind_filter:
            so_q = so_q.where(StorageObject.kind == kind_filter)
        for oid, kind, size in db.execute(so_q.group_by(StorageObject.org_id, StorageObject.kind)):
            if kind in kinds:
                setattr(workspaces[oid], kinds[kind], int(size or 0))

    if not zip_only:
        for oid, count in db.execute(
            select(MediaAsset.org_id, func.count()).where(*asset_conds).group_by(MediaAsset.org_id)
        ):
            workspaces[oid].photo_count = int(count)

    ev_q = select(Event.org_id, func.count()).where(Event.org_id.in_(ids))
    if event_id:
        ev_q = ev_q.where(Event.id == event_id)
    if album_id:
        ev_q = ev_q.where(Event.id.in_(select(Album.event_id).where(Album.id == album_id)))
    for oid, count in db.execute(ev_q.group_by(Event.org_id)):
        workspaces[oid].event_count = int(count)

    if not kind_filter and not format_filter and not album_id:
        exp_conds = [ExportJob.org_id.in_(ids), ExportJob.storage_key.is_not(None)]
        if event_id:
            exp_conds.append(ExportJob.event_id == event_id)
        if start_dt:
            exp_conds.append(ExportJob.created_at >= start_dt)
        if end_dt:
            exp_conds.append(ExportJob.created_at < end_dt)
        for oid, size in db.execute(
            select(ExportJob.org_id, func.sum(ExportJob.byte_size))
            .where(*exp_conds)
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
        .where(*asset_conds, MediaAsset.deleted_at.is_not(None))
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
