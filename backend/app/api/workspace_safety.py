"""Workspace-level actions that are hard to take back (22.2): delete the workspace (with 14 days to
undo), hand it to someone else, and choose how long old records are kept."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel, ConfigDict, Field

from app import permissions, retention, workspace_lifecycle
from app.api.account_security import require_password
from app.audit import audit
from app.deps import CurrentUser, DbSession, load_membership
from app.models import Organization
from app.ratelimit import enforce

router = APIRouter(prefix="/api/workspaces", tags=["workspaces"])


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class DeleteIn(Strict):
    current_password: str = Field(max_length=128)
    confirm_name: str = Field(max_length=100)


def _owner(db, user, org_id: uuid.UUID) -> Organization:
    m = load_membership(db, user, org_id)
    if m.role != "owner":
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only an owner can do this.")
    return db.get(Organization, org_id, with_for_update=True)


@router.post("/{org_id}/delete")
def delete_workspace(org_id: uuid.UUID, body: DeleteIn, user: CurrentUser, db: DbSession) -> dict:
    org = _owner(db, user, org_id)
    enforce(db, "account.security", f"user:{user.id}")
    require_password(db, user, body.current_password)
    if body.confirm_name.strip() != org.name:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, "The name you typed does not match this workspace."
        )
    due = workspace_lifecycle.request_deletion(db, org, user)
    db.commit()
    return {"deletion_due_at": due}


@router.post("/{org_id}/delete/cancel", status_code=status.HTTP_204_NO_CONTENT)
def keep_workspace(org_id: uuid.UUID, user: CurrentUser, db: DbSession) -> None:
    org = _owner(db, user, org_id)
    workspace_lifecycle.cancel_deletion(db, org, user)
    db.commit()


class TransferIn(Strict):
    current_password: str = Field(max_length=128)
    user_id: uuid.UUID


@router.post("/{org_id}/transfer-ownership", status_code=status.HTTP_204_NO_CONTENT)
def transfer_ownership(org_id: uuid.UUID, body: TransferIn, user: CurrentUser, db: DbSession) -> None:
    _owner(db, user, org_id)
    enforce(db, "account.security", f"user:{user.id}")
    require_password(db, user, body.current_password)
    workspace_lifecycle.transfer_ownership(db, org_id, user, body.user_id)
    db.commit()


# ---- how long old records are kept ----------------------------------------------------------------
class RetentionIn(Strict):
    """Each is a number of days, or null to keep everything (the default)."""

    archive_events_days: int | None = Field(default=None, ge=30, le=3650)
    delete_rsvp_days: int | None = Field(default=None, ge=30, le=3650)
    delete_enquiry_days: int | None = Field(default=None, ge=90, le=3650)
    erase_contact_days: int | None = Field(default=None, ge=90, le=3650)


@router.get("/{org_id}/retention", response_model=RetentionIn)
def get_retention(org_id: uuid.UUID, user: CurrentUser, db: DbSession) -> RetentionIn:
    m = load_membership(db, user, org_id)
    if not permissions.has_perm(m.role, m.permissions, "workspace.edit"):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Your role does not allow this.")
    return RetentionIn(**retention.settings_of(db.get(Organization, org_id)))


@router.put("/{org_id}/retention", response_model=RetentionIn)
def set_retention(org_id: uuid.UUID, body: RetentionIn, user: CurrentUser, db: DbSession) -> RetentionIn:
    org = _owner(db, user, org_id)  # deleting records on a timer is an owner's decision
    org.settings = {**(org.settings or {}), "retention": body.model_dump()}
    audit(db, "workspace.retention_changed", org_id=org_id, actor=user.id,
          object_type="organization", object_id=org_id, **body.model_dump())
    db.commit()
    return body
