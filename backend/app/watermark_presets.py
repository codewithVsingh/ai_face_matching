"""Watermark presets (Phase 26): a workspace's named watermark setups.

A preset stores the overlay settings only (text position, strength, padding, the workspace logo or no
logo, and optionally the watermark text). A sponsor's logo belongs to one event, so it can never be
part of a preset. Applying a preset COPIES its values into the event's overlay; later changes to or
deletion of the preset never touch galleries that already used it."""

from __future__ import annotations

import uuid
from typing import Literal

from fastapi import HTTPException, status
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator
from sqlalchemy import select

from app import watermark
from app.api.sponsors import LogoPosition, TextPosition
from app.audit import audit
from app.gallery_design import now
from app.models import Event, EventOverlay, Organization, WatermarkPreset


class PresetConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    text: str | None = None  # None = keep the event's own watermark text
    text_position: TextPosition = "tiled"
    text_opacity: int = Field(default=watermark.DEFAULT_TEXT_OPACITY, ge=10, le=100)
    logo_source: Literal["none", "workspace"] = "none"
    logo_position: LogoPosition = "bottom_right"
    logo_opacity: int = Field(default=85, ge=10, le=100)
    logo_scale: int = Field(default=18, ge=8, le=40)
    padding: int | None = Field(default=None, ge=0, le=15)

    @field_validator("text")
    @classmethod
    def _text(cls, v: str | None) -> str | None:
        if v is None or not v.strip():
            return None
        return watermark.validate_text(v)  # ValueError becomes a 422 with a readable message


def parse(raw: dict | None) -> PresetConfig | None:
    """A stored preset's settings, or None when they no longer validate."""
    try:
        return PresetConfig.model_validate(raw or {})
    except ValidationError:
        return None


def apply_to_event(
    db, event: Event, cfg: PresetConfig, actor: uuid.UUID, *, strict: bool = True
) -> None:
    """Copy `cfg` into the event's overlay (and its watermark text when the preset has one).

    `strict=False` is for the workspace default applied to a brand-new event: whatever cannot be applied
    (no logo uploaded yet, a plan without watermarks) is skipped instead of refusing the event."""
    from app.api.events import _set_watermark  # late: events.py imports this module

    logo_source = cfg.logo_source
    if logo_source == "workspace":
        org = db.get(Organization, event.org_id)
        if org is None or not org.logo_data:
            if strict:
                raise HTTPException(
                    status.HTTP_422_UNPROCESSABLE_CONTENT, "The workspace has no logo yet."
                )
            logo_source = "none"
    if cfg.text is not None:
        try:
            _set_watermark(db, event, cfg.text, actor)
        except HTTPException:
            if strict:
                raise
    row = db.get(EventOverlay, event.id)
    if row is None:
        row = EventOverlay(event_id=event.id, org_id=event.org_id)
        db.add(row)
    row.text_position = cfg.text_position
    row.text_opacity = cfg.text_opacity
    row.logo_source = logo_source
    row.sponsor_id = None
    row.logo_position = cfg.logo_position
    row.logo_opacity = cfg.logo_opacity
    row.logo_scale = cfg.logo_scale
    row.padding = cfg.padding
    row.updated_at = now()


def apply_default(db, event: Event, actor: uuid.UUID) -> None:
    """A new event starts with the workspace's default preset, if it has one."""
    preset = db.scalar(
        select(WatermarkPreset).where(
            WatermarkPreset.org_id == event.org_id, WatermarkPreset.is_default.is_(True)
        )
    )
    cfg = parse(preset.config) if preset is not None else None
    if cfg is None:
        return
    apply_to_event(db, event, cfg, actor, strict=False)
    audit(
        db,
        "overlay.preset_default_applied",
        org_id=event.org_id,
        event_id=event.id,
        actor=actor,
        object_type="event",
        object_id=event.id,
    )
