"""Phase 18, guest side: the sponsor band, the optional "stay in touch" card, the share note.

Everything needs a valid guest session (the same one as the photos). Nothing here can be joined to
what a guest looked at or searched for: a lead carries no session id, and the share note is only a
count. A staff preview shows the card but cannot submit it."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Literal

from fastapi import APIRouter, HTTPException, Request, Response, status
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from app import leads, mailer
from app.audit import audit
from app.deps import DbSession
from app.guest_deps import Guest
from app.models import Event, EventSponsor, Lead, LeadCapture
from app.ratelimit import client_ip, enforce

router = APIRouter(prefix="/api/guest", tags=["guest-corporate"])


class SponsorPublic(BaseModel):
    id: uuid.UUID
    name: str
    url: str | None
    logo_url: str | None


class LeadCard(BaseModel):
    headline: str
    notice: str
    notice_version: int
    ask_name: bool
    ask_company: bool
    recipient: str
    shared_with: str | None
    gate: bool = False  # Phase 27: the details are asked for before the gallery opens
    gate_notice: str | None = None  # what the guest agrees to in order to open it (not a marketing consent)
    verification: Literal["email", "none"]  # "email" = the address is confirmed by a mail we send
    preview: bool  # a staff preview shows the card but cannot submit it


class Corporate(BaseModel):
    sponsors: list[SponsorPublic]
    lead: LeadCard | None


@router.get("/corporate", response_model=Corporate)
def get_corporate(ctx: Guest, db: DbSession) -> Corporate:
    sponsors = db.scalars(
        select(EventSponsor)
        .where(EventSponsor.event_id == ctx.event.id, EventSponsor.show_in_gallery.is_(True))
        .order_by(EventSponsor.sort_order, EventSponsor.created_at)
    )
    out = [
        SponsorPublic(
            id=s.id,
            name=s.name,
            url=s.url,
            logo_url=(
                f"/api/guest/sponsors/{s.id}/logo?v={(s.logo_sha256 or '')[:12]}" if s.logo_data else None
            ),
        )
        for s in sponsors
    ]
    cfg = db.get(LeadCapture, ctx.event.id)
    card = None
    if cfg is not None and cfg.enabled:
        card = LeadCard(
            headline=cfg.headline,
            notice=leads.notice_text(db, ctx.event, cfg),
            notice_version=cfg.notice_version,
            ask_name=cfg.ask_name,
            ask_company=cfg.ask_company,
            recipient=leads.recipient_name(db, ctx.event, cfg),
            shared_with=leads.sponsor_name(db, ctx.event, cfg),
            gate=bool(cfg.gate),
            gate_notice=leads.gate_notice_text(db, ctx.event, cfg) if cfg.gate else None,
            verification="email" if mailer.configured() else "none",
            preview=bool(ctx.grant.preview),
        )
    return Corporate(sponsors=out, lead=card)


@router.get("/sponsors/{sponsor_id}/logo")
def get_sponsor_logo(sponsor_id: uuid.UUID, ctx: Guest, db: DbSession) -> Response:
    s = db.get(EventSponsor, sponsor_id)
    if s is None or s.event_id != ctx.event.id or not s.show_in_gallery or not s.logo_data:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No logo")
    return Response(
        s.logo_data,
        media_type="image/png",
        headers={"Cache-Control": "private, max-age=300", "X-Content-Type-Options": "nosniff"},
    )


# ---- shares ---------------------------------------------------------------------------------------------
@router.post("/share", status_code=status.HTTP_204_NO_CONTENT)
def note_share(ctx: Guest, db: DbSession) -> None:
    """The portal calls this after the phone's share sheet reported success. It is only a count: which
    photo, and to whom, is neither known nor stored."""
    enforce(db, "guest.share", str(ctx.session.id))
    audit(
        db,
        "guest.share",
        org_id=ctx.event.org_id,
        event_id=ctx.event.id,
        object_type="guest_session",
        object_id=ctx.session.id,
        grant=str(ctx.grant.id),
        **({"preview": True} if ctx.grant.preview else {}),
    )
    db.commit()


# ---- the "stay in touch" card -----------------------------------------------------------------------------
class LeadIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    email: str = Field(min_length=3, max_length=254)
    name: str | None = Field(default=None, max_length=300)
    company: str | None = Field(default=None, max_length=300)
    consent: bool
    marketing: bool = False  # gate on: the separate, unticked "you may also contact me" box
    notice_version: int = Field(ge=1)

    @field_validator("name", "company")
    @classmethod
    def _line(cls, v: str | None) -> str | None:
        return leads.clean_line(v) or None

    @model_validator(mode="after")
    def _ticked(self):
        if not self.consent:
            raise ValueError("Tick the box to agree, or leave the card empty")
        return self


class LeadOut(BaseModel):
    received: bool = True
    # the same whatever the address is: "email" = a confirmation mail is on its way (if the address
    # works), "none" = this server cannot send mail so the details are kept unverified
    verification: Literal["email", "none"]


@router.post("/lead", response_model=LeadOut, status_code=status.HTTP_201_CREATED)
def send_lead(body: LeadIn, request: Request, ctx: Guest, db: DbSession) -> LeadOut:
    cfg = db.get(LeadCapture, ctx.event.id)
    if cfg is None or not cfg.enabled:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not available")
    if ctx.grant.preview:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            {"code": "preview", "message": "This is a preview: nothing is sent."},
        )
    if body.notice_version != cfg.notice_version:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            {"code": "notice_changed", "message": "The wording changed. Please read it again."},
        )
    address = mailer.valid_address(body.email)
    if address is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "That e-mail address is not valid")
    enforce(db, "guest.lead", f"session:{ctx.session.id}")
    enforce(db, "guest.lead_ip", f"ip:{client_ip(request)}")
    enforce(db, "guest.lead_address", f"addr:{address}")
    now = datetime.now(UTC)
    verification = "email" if mailer.configured() else "none"
    db.execute(select(Event.id).where(Event.id == ctx.event.id).with_for_update())  # serialise the cap
    marketing_notice = leads.notice_text(db, ctx.event, cfg)
    gate_on = bool(cfg.gate)
    # gate on: registering opens the gallery and being contacted is a separate choice; gate off: the
    # box IS the consent to be contacted (as in Phase 18)
    marketing_ok = bool(body.marketing) if gate_on else True
    notice = (
        leads.gate_notice_text(db, ctx.event, cfg) + (f" {marketing_notice}" if marketing_ok else "")
        if gate_on
        else marketing_notice
    )
    existing = db.scalar(
        select(Lead).where(Lead.event_id == ctx.event.id, func.lower(Lead.email) == address)
    )
    name = body.name if cfg.ask_name else None
    company = body.company if cfg.ask_company else None
    if existing is not None:
        lead = existing
        lead.name, lead.company = name or lead.name, company or lead.company
        lead.notice_version, lead.notice_text = cfg.notice_version, notice
        lead.marketing_ok = marketing_ok
        created = False
        if marketing_ok and lead.state != "confirmed" and mailer.configured():
            lead.state, lead.created_at = "pending", now  # a fresh 48 hours to confirm
    else:
        if not leads.has_room(db, ctx.event.id):
            if gate_on:  # a full list must never lock a guest out: the gallery opens, nothing more is kept
                ctx.session.lead_gate_passed_at = ctx.session.lead_gate_passed_at or now
                db.commit()
                return LeadOut(verification="none")
            raise HTTPException(
                status.HTTP_409_CONFLICT,
                {"code": "closed", "message": "This card is not taking more details."},
            )
        lead = Lead(
            org_id=ctx.event.org_id,
            event_id=ctx.event.id,
            name=name,
            company=company,
            email=address,
            state="pending" if (mailer.configured() and marketing_ok) else "unverified",
            notice_version=cfg.notice_version,
            notice_text=notice,
            source="gate" if gate_on else "card",
            marketing_ok=marketing_ok,
            created_at=now,
        )
        db.add(lead)
        created = True
    if gate_on and ctx.session.lead_gate_passed_at is None:
        ctx.session.lead_gate_passed_at = now  # this visit gave its details: the gallery opens
    try:
        db.flush()
    except IntegrityError:  # the same address arrived twice at once: the first one wins
        db.rollback()
        if gate_on:  # the same address got in first: this visit may still open the gallery
            ctx.session.lead_gate_passed_at = ctx.session.lead_gate_passed_at or now
            db.commit()
        return LeadOut(verification=verification)
    if created:
        # counts only: no address, no name, and no session id - a lead cannot be traced to a visit
        audit(
            db,
            "guest.lead",
            org_id=ctx.event.org_id,
            event_id=ctx.event.id,
            object_type="event",
            object_id=ctx.event.id,
        )
    if lead.state == "pending" and marketing_ok:
        leads.ask_to_confirm(db, ctx.event, cfg, lead, now=now)
    db.commit()
    return LeadOut(verification=verification)
