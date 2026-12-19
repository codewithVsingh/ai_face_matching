"""The event's photo overlay (Phase 18): which stamp guests see over web-size photos.

`resolve` turns the event's settings into one `watermark.Spec` (or None when nothing is to be drawn).
It is the ONLY place that decides this, and it is used wherever the text watermark was used before:
the guest photo endpoint and the guests' ZIP exports. Originals and the photographer's own views are
never stamped."""

from __future__ import annotations

import uuid

from sqlalchemy.orm import Session

from app import watermark
from app.models import Event, EventOverlay, EventSponsor, Organization


def resolve(db: Session, event: Event) -> watermark.Spec | None:
    text = event.watermark_text or None
    row = db.get(EventOverlay, event.id)
    if row is None:
        return watermark.Spec(text=text) if text else None
    logo = sha = None
    if row.logo_source == "sponsor" and row.sponsor_id is not None:
        sponsor = db.get(EventSponsor, row.sponsor_id)
        if sponsor is not None and sponsor.event_id == event.id and sponsor.logo_data:
            logo, sha = sponsor.logo_data, sponsor.logo_sha256
    elif row.logo_source == "workspace":
        org = db.get(Organization, event.org_id)
        if org is not None and org.logo_data:
            logo, sha = org.logo_data, org.logo_sha256
    spec = watermark.Spec(
        text=text,
        text_position=row.text_position,
        text_opacity=row.text_opacity,
        logo=logo,
        logo_sha256=sha,
        logo_position=row.logo_position,
        logo_opacity=row.logo_opacity,
        logo_scale=row.logo_scale,
        padding=row.padding,
    )
    return spec if spec.active else None


def sponsor_logo_ok(db: Session, event_id: uuid.UUID, sponsor_id: uuid.UUID) -> bool:
    sponsor = db.get(EventSponsor, sponsor_id)
    return sponsor is not None and sponsor.event_id == event_id and bool(sponsor.logo_data)
