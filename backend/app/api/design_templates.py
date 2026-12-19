"""Design templates (Phase 26): a workspace's named gallery looks, reusable across its events.

A template carries the LOOK only (theme, fonts, colour, layouts, thumbnail size and gap, switches). The
cover photo, its framing, the headline, the description and the featured sets belong to one event and are
never part of a template. Applying one COPIES it into an event's draft (see `api/design.py`), so editing
or deleting a template never changes a gallery that already used it, and guests see nothing new until the
photographer publishes."""

from __future__ import annotations

import uuid
from datetime import datetime

from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel, ConfigDict, field_validator
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from app import gallery_design as gd
from app.audit import audit
from app.deps import CurrentUser, DbSession, load_membership
from app.models import MAX_DESIGN_TEMPLATES, MAX_TEMPLATE_NAME, DesignTemplate

router = APIRouter(prefix="/api/workspaces/{org_id}/design-templates", tags=["design"])


def clean_name(raw: str) -> str:
    """One line of plain text, 1 to 60 characters."""
    name = " ".join(raw.split())
    if not name:
        raise ValueError("Give the template a name.")
    if len(name) > MAX_TEMPLATE_NAME:
        raise ValueError(f"The name can be at most {MAX_TEMPLATE_NAME} characters.")
    if any(ord(ch) < 0x20 for ch in name):
        raise ValueError("Use plain text for the name.")
    return name


class TemplateIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str
    config: gd.DesignConfig  # the editor's current choices; the event's own parts are dropped

    @field_validator("name")
    @classmethod
    def _name(cls, v: str) -> str:
        return clean_name(v)


class TemplateRename(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str

    @field_validator("name")
    @classmethod
    def _name(cls, v: str) -> str:
        return clean_name(v)


class TemplateOut(BaseModel):
    id: uuid.UUID
    name: str
    config: dict
    created_at: datetime
    updated_at: datetime


def _out(t: DesignTemplate) -> TemplateOut:
    cfg = gd.parse_template(t.config) or gd.template_of(gd.DEFAULT)
    return TemplateOut(
        id=t.id, name=t.name, config=cfg, created_at=t.created_at, updated_at=t.updated_at
    )


def _audit(db, org_id, user, action: str, template_id: uuid.UUID) -> None:
    # only that something happened to a template: never its name or contents
    audit(
        db,
        action,
        org_id=org_id,
        actor=user.id,
        object_type="design_template",
        object_id=template_id,
    )


def _get(db, org_id: uuid.UUID, template_id: uuid.UUID) -> DesignTemplate:
    t = db.get(DesignTemplate, template_id)
    if t is None or t.org_id != org_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Template not found")
    return t


@router.get("", response_model=list[TemplateOut])
def list_templates(org_id: uuid.UUID, user: CurrentUser, db: DbSession) -> list[TemplateOut]:
    load_membership(db, user, org_id, perm="design.manage")
    rows = db.scalars(
        select(DesignTemplate)
        .where(DesignTemplate.org_id == org_id)
        .order_by(func.lower(DesignTemplate.name))
    )
    return [_out(t) for t in rows]


@router.post("", response_model=TemplateOut, status_code=status.HTTP_201_CREATED)
def create_template(
    org_id: uuid.UUID, body: TemplateIn, user: CurrentUser, db: DbSession
) -> TemplateOut:
    load_membership(db, user, org_id, perm="design.manage")
    have = db.scalar(
        select(func.count()).select_from(DesignTemplate).where(DesignTemplate.org_id == org_id)
    )
    if (have or 0) >= MAX_DESIGN_TEMPLATES:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            f"A workspace can keep at most {MAX_DESIGN_TEMPLATES} design templates. Delete one first.",
        )
    t = DesignTemplate(
        org_id=org_id, name=body.name, config=gd.template_of(body.config), created_by=user.id
    )
    db.add(t)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status.HTTP_409_CONFLICT, "A template with this name already exists."
        ) from None
    _audit(db, org_id, user, "design.template_saved", t.id)
    db.commit()
    return _out(t)


@router.patch("/{template_id}", response_model=TemplateOut)
def rename_template(
    org_id: uuid.UUID, template_id: uuid.UUID, body: TemplateRename, user: CurrentUser, db: DbSession
) -> TemplateOut:
    load_membership(db, user, org_id, perm="design.manage")
    t = _get(db, org_id, template_id)
    t.name = body.name
    t.updated_at = gd.now()
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status.HTTP_409_CONFLICT, "A template with this name already exists."
        ) from None
    _audit(db, org_id, user, "design.template_renamed", t.id)
    db.commit()
    return _out(t)


@router.delete("/{template_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_template(
    org_id: uuid.UUID, template_id: uuid.UUID, user: CurrentUser, db: DbSession
) -> None:
    load_membership(db, user, org_id, perm="design.manage")
    t = _get(db, org_id, template_id)
    db.delete(t)
    _audit(db, org_id, user, "design.template_deleted", template_id)
    db.commit()
