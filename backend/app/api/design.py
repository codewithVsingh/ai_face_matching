"""Gallery design (Phase 15): the photographer's draft and published look of the guest gallery.

Everything here is a publication decision, so it is for workspace writers (owner, admin,
photographer) like highlights. Editing changes the DRAFT only; guests keep seeing the published
version until the photographer publishes. Access rules (links, private collections, hide/trash) are
deliberately not versioned: they take effect immediately.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel, ConfigDict

from app import gallery_design as gd
from app.audit import audit
from app.deps import CurrentUser, DbSession, load_event
from app.models import DesignTemplate, GalleryDesign

router = APIRouter(prefix="/api/events/{event_id}/design", tags=["design"])


class DesignState(BaseModel):
    status: Literal["never_published", "published", "draft"]
    working: (
        gd.DesignConfig
    )  # what the editor should load: the draft, else the published, else the default
    published: gd.DesignConfig | None
    has_draft: bool
    has_previous: bool
    version: int
    published_at: datetime | None
    draft_updated_at: datetime | None


def _state(row: GalleryDesign | None) -> DesignState:
    published = gd.parse(row.published) if row is not None and row.published else None
    draft = gd.parse(row.draft) if row is not None and row.draft else None
    return DesignState(
        status=gd.status_of(row),
        working=draft or published or gd.DEFAULT,
        published=published,
        has_draft=draft is not None,
        has_previous=bool(row is not None and row.previous),
        version=row.version if row is not None else 0,
        published_at=row.published_at if row is not None else None,
        draft_updated_at=row.draft_updated_at if row is not None else None,
    )


def _row(db, event) -> GalleryDesign:
    row = gd.row_for(db, event.id)
    if row is None:
        row = GalleryDesign(event_id=event.id, org_id=event.org_id, version=0)
        db.add(row)
        db.flush()
    return row


def _audit(db, event, user, action: str, **meta) -> None:
    # only that something happened: never the design text, colours or photo ids
    audit(
        db,
        action,
        org_id=event.org_id,
        event_id=event.id,
        actor=user.id,
        object_type="event",
        object_id=event.id,
        **meta,
    )


@router.get("", response_model=DesignState)
def get_design(event_id: uuid.UUID, user: CurrentUser, db: DbSession) -> DesignState:
    event = load_event(db, user, event_id, need="design.manage")
    return _state(gd.row_for(db, event.id))


@router.put("", response_model=DesignState)
def save_draft(
    event_id: uuid.UUID, body: gd.DesignConfig, user: CurrentUser, db: DbSession
) -> DesignState:
    """Save the editor's choices as the draft. Nothing a guest sees changes."""
    event = load_event(db, user, event_id, need="design.manage")
    problem = gd.check_references(db, event.id, body)
    if problem:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, problem)
    row = _row(db, event)
    row.draft = gd.dump(body)
    row.draft_updated_at = gd.now()
    row.draft_updated_by = user.id
    _audit(db, event, user, "design.draft_saved")
    db.commit()
    return _state(row)


@router.post("/publish", response_model=DesignState)
def publish(event_id: uuid.UUID, user: CurrentUser, db: DbSession) -> DesignState:
    """Make the draft what guests see. The version it replaces is kept so one step can be undone."""
    event = load_event(db, user, event_id, need="design.manage")
    row = gd.row_for(db, event.id)
    if row is None or not row.draft:
        raise HTTPException(status.HTTP_409_CONFLICT, "There are no unpublished changes")
    cfg = gd.parse(row.draft)
    problem = gd.check_references(db, event.id, cfg)
    if problem:  # e.g. the cover photo was trashed after the draft was saved
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, problem)
    # the very first publish keeps the built-in look as "previous", so it can be undone too
    row.previous = row.published if row.published is not None else gd.dump(gd.DEFAULT)
    row.published = gd.dump(cfg)
    row.draft = None
    row.version += 1
    row.published_at = gd.now()
    row.published_by = user.id
    _audit(db, event, user, "design.publish", version=row.version)
    db.commit()
    return _state(row)


@router.post("/discard", response_model=DesignState)
def discard(event_id: uuid.UUID, user: CurrentUser, db: DbSession) -> DesignState:
    """Throw the draft away: the editor goes back to what is published."""
    event = load_event(db, user, event_id, need="design.manage")
    row = gd.row_for(db, event.id)
    if row is not None and row.draft:
        row.draft = None
        row.draft_updated_at = None
        _audit(db, event, user, "design.discard")
        db.commit()
    return _state(row)


@router.post("/restore-previous", response_model=DesignState)
def restore_previous(event_id: uuid.UUID, user: CurrentUser, db: DbSession) -> DesignState:
    """Publish the version that was live before the last publish (and keep the current one as the
    new 'previous', so this can be undone too). A draft in progress is left alone."""
    event = load_event(db, user, event_id, need="design.manage")
    row = gd.row_for(db, event.id)
    if row is None or not row.previous:
        raise HTTPException(status.HTTP_409_CONFLICT, "There is no earlier version to restore")
    row.published, row.previous = row.previous, row.published
    row.version += 1
    row.published_at = gd.now()
    row.published_by = user.id
    _audit(db, event, user, "design.restore", version=row.version)
    db.commit()
    return _state(row)


class ApplyTemplate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    template_id: uuid.UUID


@router.post("/apply-template", response_model=DesignState)
def apply_template(
    event_id: uuid.UUID, body: ApplyTemplate, user: CurrentUser, db: DbSession
) -> DesignState:
    """Copy a workspace template's look into this event's DRAFT. The event keeps its own cover photo,
    framing, headline, description and featured sets; guests see nothing new until the photographer
    publishes."""
    event = load_event(db, user, event_id, need="design.manage")
    template = db.get(DesignTemplate, body.template_id)
    if template is None or template.org_id != event.org_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Template not found")
    look = gd.parse_template(template.config)
    if look is None:
        raise HTTPException(status.HTTP_409_CONFLICT, "This template can no longer be used.")
    row = _row(db, event)
    base = gd.parse(row.draft) if row.draft else gd.parse(row.published)
    row.draft = gd.dump(gd.apply_template(look, base))
    row.draft_updated_at = gd.now()
    row.draft_updated_by = user.id
    _audit(db, event, user, "design.template_applied")
    db.commit()
    return _state(row)
