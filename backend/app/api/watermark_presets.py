"""Watermark presets (Phase 26): list, save, rename, set as the workspace default, delete, and apply to
an event. See `app/watermark_presets.py` for what a preset holds. Needs `sponsors.manage` (the same
permission as the event's overlay editor)."""

from __future__ import annotations

import uuid
from datetime import datetime

from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel, ConfigDict, field_validator
from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError

from app import watermark_presets as wp
from app.api.design_templates import clean_name
from app.api.sponsors import OverlayOut, _overlay_out
from app.audit import audit
from app.deps import CurrentUser, DbSession, load_event, load_membership
from app.gallery_design import now
from app.models import MAX_WATERMARK_PRESETS, EventOverlay, WatermarkPreset

router = APIRouter(tags=["watermark-presets"])


class PresetIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str
    config: wp.PresetConfig

    @field_validator("name")
    @classmethod
    def _name(cls, v: str) -> str:
        return clean_name(v)


class PresetPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str | None = None
    is_default: bool | None = None

    @field_validator("name")
    @classmethod
    def _name(cls, v: str | None) -> str | None:
        return None if v is None else clean_name(v)


class PresetOut(BaseModel):
    id: uuid.UUID
    name: str
    config: wp.PresetConfig
    is_default: bool
    created_at: datetime
    updated_at: datetime


def _out(p: WatermarkPreset) -> PresetOut:
    return PresetOut(
        id=p.id,
        name=p.name,
        config=wp.parse(p.config) or wp.PresetConfig(),
        is_default=p.is_default,
        created_at=p.created_at,
        updated_at=p.updated_at,
    )


def _audit(db, org_id, user, action: str, preset_id: uuid.UUID, **meta) -> None:
    # that something happened, never the text or the settings
    audit(
        db,
        action,
        org_id=org_id,
        actor=user.id,
        object_type="watermark_preset",
        object_id=preset_id,
        **meta,
    )


def _get(db, org_id: uuid.UUID, preset_id: uuid.UUID) -> WatermarkPreset:
    p = db.get(WatermarkPreset, preset_id)
    if p is None or p.org_id != org_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Preset not found")
    return p


@router.get("/api/workspaces/{org_id}/watermark-presets", response_model=list[PresetOut])
def list_presets(org_id: uuid.UUID, user: CurrentUser, db: DbSession) -> list[PresetOut]:
    load_membership(db, user, org_id, perm="sponsors.manage")
    rows = db.scalars(
        select(WatermarkPreset)
        .where(WatermarkPreset.org_id == org_id)
        .order_by(func.lower(WatermarkPreset.name))
    )
    return [_out(p) for p in rows]


@router.post(
    "/api/workspaces/{org_id}/watermark-presets",
    response_model=PresetOut,
    status_code=status.HTTP_201_CREATED,
)
def create_preset(org_id: uuid.UUID, body: PresetIn, user: CurrentUser, db: DbSession) -> PresetOut:
    load_membership(db, user, org_id, perm="sponsors.manage")
    have = db.scalar(
        select(func.count()).select_from(WatermarkPreset).where(WatermarkPreset.org_id == org_id)
    )
    if (have or 0) >= MAX_WATERMARK_PRESETS:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            f"A workspace can keep at most {MAX_WATERMARK_PRESETS} watermark presets. Delete one first.",
        )
    p = WatermarkPreset(
        org_id=org_id, name=body.name, config=body.config.model_dump(), created_by=user.id
    )
    db.add(p)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status.HTTP_409_CONFLICT, "A preset with this name already exists."
        ) from None
    _audit(db, org_id, user, "overlay.preset_saved", p.id)
    db.commit()
    return _out(p)


@router.patch("/api/workspaces/{org_id}/watermark-presets/{preset_id}", response_model=PresetOut)
def update_preset(
    org_id: uuid.UUID, preset_id: uuid.UUID, body: PresetPatch, user: CurrentUser, db: DbSession
) -> PresetOut:
    load_membership(db, user, org_id, perm="sponsors.manage")
    p = _get(db, org_id, preset_id)
    changes = body.model_dump(exclude_unset=True)
    if changes.get("name"):
        p.name = changes["name"]
    if "is_default" in changes and changes["is_default"] is not None:
        if changes["is_default"]:  # only one default per workspace
            db.execute(
                update(WatermarkPreset)
                .where(WatermarkPreset.org_id == org_id, WatermarkPreset.id != p.id)
                .values(is_default=False)
            )
        p.is_default = changes["is_default"]
    p.updated_at = now()
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status.HTTP_409_CONFLICT, "A preset with this name already exists."
        ) from None
    _audit(db, org_id, user, "overlay.preset_updated", p.id, default=p.is_default)
    db.commit()
    return _out(p)


@router.delete(
    "/api/workspaces/{org_id}/watermark-presets/{preset_id}", status_code=status.HTTP_204_NO_CONTENT
)
def delete_preset(
    org_id: uuid.UUID, preset_id: uuid.UUID, user: CurrentUser, db: DbSession
) -> None:
    load_membership(db, user, org_id, perm="sponsors.manage")
    p = _get(db, org_id, preset_id)
    db.delete(p)
    _audit(db, org_id, user, "overlay.preset_deleted", preset_id)
    db.commit()


class ApplyPreset(BaseModel):
    model_config = ConfigDict(extra="forbid")
    preset_id: uuid.UUID


@router.post("/api/events/{event_id}/overlay/apply-preset", response_model=OverlayOut)
def apply_preset(
    event_id: uuid.UUID, body: ApplyPreset, user: CurrentUser, db: DbSession
) -> OverlayOut:
    """Copy a preset's settings into this event's overlay. Guests see the new stamp on their next photo."""
    event = load_event(db, user, event_id, need="sponsors.manage")
    preset = db.get(WatermarkPreset, body.preset_id)
    if preset is None or preset.org_id != event.org_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Preset not found")
    cfg = wp.parse(preset.config)
    if cfg is None:
        raise HTTPException(status.HTTP_409_CONFLICT, "This preset can no longer be used.")
    wp.apply_to_event(db, event, cfg, user.id, strict=True)
    audit(
        db,
        "overlay.preset_applied",
        org_id=event.org_id,
        event_id=event.id,
        actor=user.id,
        object_type="event",
        object_id=event.id,
    )
    db.commit()
    return _overlay_out(db, event, db.get(EventOverlay, event.id))
