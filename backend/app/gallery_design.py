"""Phase 15: the look of an event's guest gallery, with a draft and a published version.

A design is a small, strictly validated record of choices from fixed lists (theme, layouts, fonts,
one accent colour, a few switches and short plain texts). It never carries HTML, CSS or URLs, so a
design cannot inject anything into a guest's browser. Guests read the *published* snapshot (the
built-in default when nothing was ever published, which is exactly how every gallery looked before
this feature); only a photographer's own preview can read the draft.
"""

from __future__ import annotations

import re
import uuid
from datetime import UTC, datetime
from typing import Annotated, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    ValidationError,
    field_validator,
)
from sqlalchemy import select

from app.models import Collection, GalleryDesign, MediaAsset

Theme = Literal[
    "classic",
    "fine_art",
    "cinematic",
    "modern_corporate",
    "wedding_editorial",
    "conference",
    # Phase 26
    "linen",
    "noir",
    "botanical",
    "terracotta",
    "harbour",
    "festival",
]
CoverLayout = Literal["full", "split", "centered", "minimal", "framed", "stacked", "banner"]
PhotoLayout = Literal["grid", "masonry", "editorial", "sessions"]
Mode = Literal["theme", "light", "dark"]
HeadingFont = Literal[
    "theme",
    "playfair",
    "cormorant",
    "oswald",
    "source_serif",
    "inter",
    # Phase 26 (all SIL OFL 1.1)
    "lora",
    "libre_baskerville",
    "montserrat",
    "bodoni_moda",
    "josefin_sans",
]
BodyFont = Literal["theme", "inter", "source_serif", "lora", "work_sans", "manrope"]
PhotoSize = Literal["small", "medium", "large"]
PhotoGap = Literal["tight", "normal", "wide"]

MAX_FEATURED = 6
_HEX = re.compile(r"^#[0-9a-fA-F]{6}$")
Headline = Annotated[str, StringConstraints(strip_whitespace=True, max_length=120)]
Description = Annotated[str, StringConstraints(strip_whitespace=True, max_length=1500)]


class DesignConfig(BaseModel):
    """Everything a photographer can choose. Unknown keys are refused, not ignored."""

    model_config = ConfigDict(extra="forbid")

    v: Literal[1] = 1
    theme: Theme = "classic"
    cover_layout: CoverLayout = "full"
    cover_asset_id: uuid.UUID | None = None  # None = the event's own cover
    cover_x: int = Field(default=50, ge=0, le=100)
    cover_y: int = Field(default=50, ge=0, le=100)
    headline: Headline | None = None
    description: Description | None = None  # None = the event's description
    heading_font: HeadingFont = "theme"
    body_font: BodyFont = "theme"
    accent: str | None = None  # None = the workspace's brand colour, else the theme's own
    mode: Mode = "theme"
    photo_layout: PhotoLayout = "grid"
    photo_size: PhotoSize = "medium"  # Phase 26: how big the thumbnails are
    photo_gap: PhotoGap = "normal"  # Phase 26: the space between them
    allow_layout_switch: bool = True
    show_date: bool = True
    show_location: bool = True
    slideshow: bool = True
    slideshow_seconds: int = Field(default=5, ge=3, le=10)
    allow_sharing: bool = True
    featured_collection_ids: list[uuid.UUID] = Field(default_factory=list, max_length=MAX_FEATURED)

    @field_validator("headline", "description", mode="after")
    @classmethod
    def _blank_is_none(cls, v):
        return v or None

    @field_validator("accent", mode="after")
    @classmethod
    def _accent(cls, v):
        if v in (None, ""):
            return None
        if not _HEX.match(v):
            raise ValueError("Use a colour like #7a4b2a")
        return v.lower()

    @field_validator("featured_collection_ids", mode="after")
    @classmethod
    def _unique(cls, v):
        return list(dict.fromkeys(v))  # keep the order, drop repeats


DEFAULT = DesignConfig()

# Phase 26: what a reusable template may carry. Everything that is about ONE event's own photos or words
# (its cover photo and framing, its headline and description, its featured sets) stays with the event.
EVENT_OWN_FIELDS = frozenset(
    {"cover_asset_id", "cover_x", "cover_y", "headline", "description", "featured_collection_ids"}
)
TEMPLATE_FIELDS = frozenset(DesignConfig.model_fields) - EVENT_OWN_FIELDS - {"v"}


def parse(raw: dict | None) -> DesignConfig:
    """A stored design, or the default if there is none or it no longer validates: a guest page must
    never fail because of a design."""
    if not raw:
        return DEFAULT
    try:
        return DesignConfig.model_validate(raw)
    except ValidationError:
        return DEFAULT


def dump(cfg: DesignConfig) -> dict:
    return cfg.model_dump(mode="json")


def template_of(cfg: DesignConfig) -> dict:
    """The reusable part of a design (what a template stores)."""
    return cfg.model_dump(mode="json", include=set(TEMPLATE_FIELDS))


def parse_template(raw: dict | None) -> dict | None:
    """A stored template as a validated dict of its fields, or None when it no longer validates."""
    if not raw:
        return None
    try:
        merged = DesignConfig.model_validate({**DEFAULT.model_dump(mode="json"), **raw})
    except ValidationError:
        return None
    return template_of(merged)


def apply_template(template: dict, current: DesignConfig) -> DesignConfig:
    """`current` with the template's look; the event's own cover, words and featured sets are kept."""
    return DesignConfig.model_validate({**dump(current), **template})


def row_for(db, event_id: uuid.UUID) -> GalleryDesign | None:
    return db.get(GalleryDesign, event_id)


def effective(db, event_id: uuid.UUID, *, draft: bool = False) -> DesignConfig:
    """What a guest sees: the published design; or, for a preview that asks for it, the draft."""
    row = row_for(db, event_id)
    if row is None:
        return DEFAULT
    if draft and row.draft:
        return parse(row.draft)
    return parse(row.published)


def status_of(row: GalleryDesign | None) -> Literal["never_published", "published", "draft"]:
    if row is None or (row.published is None and not row.draft):
        return "never_published"
    if row.draft and row.draft != row.published:
        return "draft"
    return "published" if row.published is not None else "never_published"


def check_references(db, event_id: uuid.UUID, cfg: DesignConfig) -> str | None:
    """A message if the design points at something that is not part of this event, else None."""
    if cfg.cover_asset_id is not None:
        ok = db.scalar(
            select(MediaAsset.id).where(
                MediaAsset.id == cfg.cover_asset_id,
                MediaAsset.event_id == event_id,
                MediaAsset.status == "ready",
                MediaAsset.deleted_at.is_(None),
            )
        )
        if ok is None:
            return "The cover must be a ready photo of this event"
    if cfg.featured_collection_ids:
        have = set(
            db.scalars(
                select(Collection.id).where(
                    Collection.event_id == event_id,
                    Collection.id.in_(cfg.featured_collection_ids),
                )
            )
        )
        if have != set(cfg.featured_collection_ids):
            return "A featured collection does not belong to this event"
    return None


def now() -> datetime:
    return datetime.now(UTC)
