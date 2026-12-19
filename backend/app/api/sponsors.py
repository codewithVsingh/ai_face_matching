"""Phase 18: sponsors and the photo overlay (studio side).

`sponsors.manage` (owner, admin, photographer). A sponsor is a name, an optional https link and a small
logo; the host decides whether it appears on the guest gallery and/or in the overlay stamped over
guests' web-size photos. Originals are never stamped."""

from __future__ import annotations

import hashlib
import io
import re
import uuid
from datetime import UTC, datetime
from typing import Annotated, Literal
from urllib.parse import urlsplit

from fastapi import APIRouter, File, HTTPException, Response, UploadFile, status
from PIL import Image
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import func, select

from app import logo_fetch, logos, watermark
from app.audit import audit
from app.billing import entitlements, keepsake
from app.config import get_settings
from app.deps import CurrentUser, DbSession, load_event
from app.models import (
    MAX_SPONSOR_NAME,
    MAX_SPONSORS_PER_EVENT,
    Event,
    EventOverlay,
    EventSponsor,
    Organization,
)
from app.ratelimit import enforce

router = APIRouter(prefix="/api", tags=["sponsors"])

TextPosition = Literal[
    "tiled",
    "center",
    "top_left",
    "top_center",
    "top_right",
    "middle_left",
    "middle_right",
    "bottom_left",
    "bottom_center",
    "bottom_right",
    "band",
]
LogoPosition = Literal[
    "top_left",
    "top_center",
    "top_right",
    "middle_left",
    "center",
    "middle_right",
    "bottom_left",
    "bottom_center",
    "bottom_right",
]
LogoSource = Literal["none", "workspace", "sponsor"]


def _manage(db, user, event_id: uuid.UUID) -> Event:
    return load_event(db, user, event_id, need="sponsors.manage")


def _audit(db, event: Event, user, action: str, **meta) -> None:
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


def clean_url(value: str | None) -> str | None:
    """An https address or nothing. No credentials, no script or data URLs, no whitespace."""
    value = (value or "").strip()
    if not value:
        return None
    if len(value) > 300 or re.search(r"\s", value):
        raise ValueError("That web address is not valid")
    parts = urlsplit(value)
    if parts.scheme != "https" or not parts.hostname or "." not in parts.hostname:
        raise ValueError("Use a full https:// address")
    if parts.username or parts.password:
        raise ValueError("The address must not contain a user name or password")
    return value


# ---- sponsors ------------------------------------------------------------------------------------------
def clean_name(v: str) -> str:
    v = " ".join(v.split())
    if not v or len(v) > MAX_SPONSOR_NAME:
        raise ValueError(f"The name must be 1 to {MAX_SPONSOR_NAME} characters")
    return v


class SponsorIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=200)
    url: str | None = Field(default=None, max_length=400)
    show_in_gallery: bool = True
    use_in_overlay: bool = False

    @field_validator("name")
    @classmethod
    def _name(cls, v: str) -> str:
        return clean_name(v)

    @field_validator("url")
    @classmethod
    def _url(cls, v: str | None) -> str | None:
        return clean_url(v)


class SponsorPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str | None = Field(default=None, min_length=1, max_length=200)
    url: str | None = Field(default=None, max_length=400)
    show_in_gallery: bool | None = None
    use_in_overlay: bool | None = None
    sort_order: int | None = Field(default=None, ge=0, le=100)

    @field_validator("name")
    @classmethod
    def _name(cls, v: str | None) -> str | None:
        return clean_name(v) if v is not None else None

    @field_validator("url")
    @classmethod
    def _url(cls, v: str | None) -> str | None:
        return clean_url(v)


class SponsorOut(BaseModel):
    id: uuid.UUID
    name: str
    url: str | None
    has_logo: bool
    logo_url: str | None
    show_in_gallery: bool
    use_in_overlay: bool
    sort_order: int


def sponsor_out(s: EventSponsor) -> SponsorOut:
    return SponsorOut(
        id=s.id,
        name=s.name,
        url=s.url,
        has_logo=bool(s.logo_data),
        logo_url=(
            f"/api/events/{s.event_id}/sponsors/{s.id}/logo?v={(s.logo_sha256 or '')[:12]}"
            if s.logo_data
            else None
        ),
        show_in_gallery=s.show_in_gallery,
        use_in_overlay=s.use_in_overlay,
        sort_order=s.sort_order,
    )


def _sponsor(db, event: Event, sponsor_id: uuid.UUID) -> EventSponsor:
    s = db.get(EventSponsor, sponsor_id)
    if s is None or s.event_id != event.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Sponsor not found")
    return s


@router.get("/events/{event_id}/sponsors", response_model=list[SponsorOut])
def list_sponsors(event_id: uuid.UUID, user: CurrentUser, db: DbSession) -> list[SponsorOut]:
    event = _manage(db, user, event_id)
    rows = db.scalars(
        select(EventSponsor)
        .where(EventSponsor.event_id == event.id)
        .order_by(EventSponsor.sort_order, EventSponsor.created_at)
    )
    return [sponsor_out(s) for s in rows]


@router.post(
    "/events/{event_id}/sponsors", response_model=SponsorOut, status_code=status.HTTP_201_CREATED
)
def add_sponsor(
    event_id: uuid.UUID, body: SponsorIn, user: CurrentUser, db: DbSession
) -> SponsorOut:
    event = _manage(db, user, event_id)
    if not keepsake.sponsors_allowed(db, event):
        raise entitlements.PlanLimit(
            "plan_feature",
            "Sponsors on an event need the Sponsor Strip add-on for that event. Buy it under Subscription.",
            what="sponsor_strip", event_id=str(event.id),
        )
    db.execute(select(Event.id).where(Event.id == event.id).with_for_update())  # serialise the cap
    n = db.scalar(select(func.count()).select_from(EventSponsor).where(EventSponsor.event_id == event.id))
    if (n or 0) >= MAX_SPONSORS_PER_EVENT:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            f"An event can show at most {MAX_SPONSORS_PER_EVENT} sponsors.",
        )
    s = EventSponsor(
        org_id=event.org_id,
        event_id=event.id,
        name=body.name,
        url=body.url,
        show_in_gallery=body.show_in_gallery,
        use_in_overlay=body.use_in_overlay,
        sort_order=int(n or 0),
    )
    db.add(s)
    db.flush()
    _audit(db, event, user, "sponsor.add", sponsor=str(s.id))
    db.commit()
    return sponsor_out(s)


@router.patch("/events/{event_id}/sponsors/{sponsor_id}", response_model=SponsorOut)
def edit_sponsor(
    event_id: uuid.UUID, sponsor_id: uuid.UUID, body: SponsorPatch, user: CurrentUser, db: DbSession
) -> SponsorOut:
    event = _manage(db, user, event_id)
    s = _sponsor(db, event, sponsor_id)
    changes = body.model_dump(exclude_unset=True)
    for key, value in changes.items():
        setattr(s, key, value)
    _audit(db, event, user, "sponsor.edit", sponsor=str(s.id), fields=sorted(changes))
    db.commit()
    return sponsor_out(s)


@router.delete("/events/{event_id}/sponsors/{sponsor_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_sponsor(
    event_id: uuid.UUID, sponsor_id: uuid.UUID, user: CurrentUser, db: DbSession
) -> None:
    event = _manage(db, user, event_id)
    s = _sponsor(db, event, sponsor_id)
    db.delete(s)  # the overlay and the lead card forget it (foreign keys set the reference to null)
    _audit(db, event, user, "sponsor.delete", sponsor=str(sponsor_id))
    db.commit()


@router.put("/events/{event_id}/sponsors/{sponsor_id}/logo", response_model=SponsorOut)
async def put_sponsor_logo(
    event_id: uuid.UUID,
    sponsor_id: uuid.UUID,
    user: CurrentUser,
    db: DbSession,
    file: Annotated[UploadFile, File()],
) -> SponsorOut:
    event = _manage(db, user, event_id)
    s = _sponsor(db, event, sponsor_id)
    enforce(db, "sponsor.logo", f"user:{user.id}")
    limit = get_settings().logo_max_bytes
    raw = await file.read(limit + 1)
    if len(raw) > limit:
        raise HTTPException(
            status.HTTP_413_CONTENT_TOO_LARGE, f"The logo must be under {limit // 1024 // 1024} MB."
        )
    try:
        data = logos.process_logo(raw)
    except logos.BadLogo:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, "Upload a PNG, JPEG or WebP image for the logo."
        ) from None
    s.logo_data, s.logo_content_type = data, "image/png"
    s.logo_sha256 = hashlib.sha256(data).hexdigest()
    _audit(db, event, user, "sponsor.logo_set", sponsor=str(s.id))
    db.commit()
    return sponsor_out(s)


class FetchLogoIn(BaseModel):
    url: str | None = Field(default=None, max_length=400)

    @field_validator("url")
    @classmethod
    def _url(cls, v: str | None) -> str | None:
        return clean_url(v)


@router.post("/events/{event_id}/sponsors/{sponsor_id}/logo/fetch", response_model=SponsorOut)
def fetch_sponsor_logo(
    event_id: uuid.UUID,
    sponsor_id: uuid.UUID,
    user: CurrentUser,
    db: DbSession,
    body: FetchLogoIn | None = None,
) -> SponsorOut:
    event = _manage(db, user, event_id)
    s = _sponsor(db, event, sponsor_id)
    target = (body.url if body else None) or s.url
    if not target:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "Add a https:// website address for this sponsor first.",
        )
    enforce(db, "sponsor.logo", f"user:{user.id}")
    try:
        data, _source = logo_fetch.fetch_logo_from_url(target)
    except logo_fetch.LogoFetchError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from None
    s.logo_data, s.logo_content_type = data, "image/png"
    s.logo_sha256 = hashlib.sha256(data).hexdigest()
    _audit(db, event, user, "sponsor.logo_fetched", sponsor=str(s.id))
    db.commit()
    return sponsor_out(s)


@router.delete("/events/{event_id}/sponsors/{sponsor_id}/logo", response_model=SponsorOut)
def delete_sponsor_logo(
    event_id: uuid.UUID, sponsor_id: uuid.UUID, user: CurrentUser, db: DbSession
) -> SponsorOut:
    event = _manage(db, user, event_id)
    s = _sponsor(db, event, sponsor_id)
    s.logo_data = s.logo_content_type = s.logo_sha256 = None
    _audit(db, event, user, "sponsor.logo_removed", sponsor=str(s.id))
    db.commit()
    return sponsor_out(s)


@router.get("/events/{event_id}/sponsors/{sponsor_id}/logo")
def get_sponsor_logo(
    event_id: uuid.UUID, sponsor_id: uuid.UUID, user: CurrentUser, db: DbSession
) -> Response:
    event = _manage(db, user, event_id)
    s = _sponsor(db, event, sponsor_id)
    if not s.logo_data:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No logo")
    return Response(
        s.logo_data,
        media_type="image/png",
        headers={"Cache-Control": "private, max-age=300", "X-Content-Type-Options": "nosniff"},
    )


# ---- the overlay -------------------------------------------------------------------------------------------
class OverlayBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text_position: TextPosition = "tiled"
    text_opacity: int = Field(default=watermark.DEFAULT_TEXT_OPACITY, ge=10, le=100)
    logo_source: LogoSource = "none"
    sponsor_id: uuid.UUID | None = None
    logo_position: LogoPosition = "bottom_right"
    logo_opacity: int = Field(default=85, ge=10, le=100)
    logo_scale: int = Field(default=18, ge=8, le=40)
    padding: int | None = Field(default=None, ge=0, le=15)  # Phase 26; None = the automatic margin


class OverlayOut(OverlayBody):
    watermark_text: str | None
    workspace_logo: bool
    sponsors_with_logo: list[SponsorOut]
    is_default: bool


def _overlay_out(db, event: Event, row: EventOverlay | None) -> OverlayOut:
    org = db.get(Organization, event.org_id)
    sponsors = db.scalars(
        select(EventSponsor)
        .where(EventSponsor.event_id == event.id, EventSponsor.logo_data.is_not(None))
        .order_by(EventSponsor.sort_order, EventSponsor.created_at)
    )
    body = OverlayBody(
        text_position=row.text_position,
        text_opacity=row.text_opacity,
        logo_source=row.logo_source,
        sponsor_id=row.sponsor_id,
        logo_position=row.logo_position,
        logo_opacity=row.logo_opacity,
        logo_scale=row.logo_scale,
        padding=row.padding,
    ) if row is not None else OverlayBody()
    return OverlayOut(
        **body.model_dump(),
        watermark_text=event.watermark_text,
        workspace_logo=bool(org and org.logo_data),
        sponsors_with_logo=[sponsor_out(s) for s in sponsors],
        is_default=body == OverlayBody(),
    )


def _check_overlay(db, event: Event, body: OverlayBody) -> None:
    if body.logo_source == "sponsor":
        s = db.get(EventSponsor, body.sponsor_id) if body.sponsor_id else None
        if s is None or s.event_id != event.id or not s.logo_data:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT, "Choose a sponsor of this event that has a logo."
            )
    elif body.logo_source == "workspace":
        org = db.get(Organization, event.org_id)
        if org is None or not org.logo_data:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT, "The workspace has no logo yet."
            )


@router.get("/events/{event_id}/overlay", response_model=OverlayOut)
def get_overlay(event_id: uuid.UUID, user: CurrentUser, db: DbSession) -> OverlayOut:
    event = _manage(db, user, event_id)
    return _overlay_out(db, event, db.get(EventOverlay, event.id))


@router.put("/events/{event_id}/overlay", response_model=OverlayOut)
def put_overlay(
    event_id: uuid.UUID, body: OverlayBody, user: CurrentUser, db: DbSession
) -> OverlayOut:
    event = _manage(db, user, event_id)
    _check_overlay(db, event, body)
    row = db.get(EventOverlay, event.id)
    if row is None:
        row = EventOverlay(event_id=event.id, org_id=event.org_id)
        db.add(row)
    for key, value in body.model_dump().items():
        setattr(row, key, value)
    if body.logo_source != "sponsor":
        row.sponsor_id = None
    row.updated_at = datetime.now(UTC)
    _audit(db, event, user, "overlay.save", logo=body.logo_source, position=body.text_position)
    db.commit()
    return _overlay_out(db, event, row)


def _sample(width: int = 1200, height: int = 800) -> bytes:
    """A made-up picture (a soft gradient, no people) to show what the stamp looks like."""
    im = Image.new("RGB", (width, height))
    px = im.load()
    for y in range(height):
        for x in range(width):
            px[x, y] = (60 + x * 90 // width, 90 + y * 80 // height, 140 - x * 40 // width)
    out = io.BytesIO()
    im.save(out, "JPEG", quality=85)
    return out.getvalue()


@router.post("/events/{event_id}/overlay/preview")
def preview_overlay(
    event_id: uuid.UUID, body: OverlayBody, user: CurrentUser, db: DbSession
) -> Response:
    """What the settings in the form would look like - on a sample picture, nothing is saved."""
    event = _manage(db, user, event_id)
    enforce(db, "overlay.preview", f"user:{user.id}")
    _check_overlay(db, event, body)
    logo = sha = None
    if body.logo_source == "sponsor" and body.sponsor_id:
        s = db.get(EventSponsor, body.sponsor_id)
        logo, sha = (s.logo_data, s.logo_sha256) if s else (None, None)
    elif body.logo_source == "workspace":
        org = db.get(Organization, event.org_id)
        logo, sha = (org.logo_data, org.logo_sha256) if org else (None, None)
    spec = watermark.Spec(
        text=event.watermark_text or "Sample watermark",
        text_position=body.text_position,
        text_opacity=body.text_opacity,
        logo=logo,
        logo_sha256=sha,
        logo_position=body.logo_position,
        logo_opacity=body.logo_opacity,
        logo_scale=body.logo_scale,
        padding=body.padding,
    )
    data = watermark.apply_overlay(_sample(), spec)
    return Response(data, media_type="image/jpeg", headers={"Cache-Control": "no-store"})
