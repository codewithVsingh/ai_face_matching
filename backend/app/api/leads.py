"""Phase 18: the studio's side of lead capture - the card's settings, the leads and their export.

`leads.manage` (owner, admin, photographer and the event's assigned organizer). The leads are the
host's own data: they are listed here, exported on request (built then, never stored) and deleted on
request, 90 days after the event and with the event."""

from __future__ import annotations

import csv
import io
import re
import uuid
from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Query, Response, status
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import func, or_, select

from app import leads, mailer
from app.audit import audit
from app.deps import CurrentUser, DbSession, load_event
from app.models import Event, EventSponsor, Lead, LeadCapture
from app.proofing_export import neutralise
from app.ratelimit import enforce

router = APIRouter(prefix="/api", tags=["leads"])

State = Literal["pending", "confirmed", "unverified"]


def _load(db, user, event_id: uuid.UUID) -> Event:
    return load_event(db, user, event_id, need="leads.manage")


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


class ConfigIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    enabled: bool
    headline: str = Field(min_length=1, max_length=200)
    purpose: str = Field(default="", max_length=400)
    recipient_label: str = Field(default="", max_length=200)
    share_with_sponsor_id: uuid.UUID | None = None
    ask_name: bool = True
    ask_company: bool = False
    gate: bool = False  # Phase 27: ask for name and e-mail before the gallery opens

    @field_validator("headline")
    @classmethod
    def _headline(cls, v: str) -> str:
        v = leads.clean_line(v, 80)
        if not v:
            raise ValueError("Give the card a headline")
        return v

    @field_validator("purpose")
    @classmethod
    def _purpose(cls, v: str) -> str:
        return leads.clean_line(v, 200)

    @field_validator("recipient_label")
    @classmethod
    def _recipient(cls, v: str) -> str:
        return leads.clean_line(v, 80)


class SponsorChoice(BaseModel):
    id: uuid.UUID
    name: str


class ConfigOut(BaseModel):
    enabled: bool
    headline: str
    purpose: str
    recipient_label: str
    share_with_sponsor_id: uuid.UUID | None
    ask_name: bool
    ask_company: bool
    gate: bool
    notice_version: int
    notice: str  # exactly what a guest will tick
    gate_notice: str  # what a guest agrees to in order to open the gallery (gate on)
    recipient: str  # who the notice names
    mail_configured: bool
    sponsors: list[SponsorChoice]
    totals: dict[str, int]
    retention_days: int


def _out(db, event: Event, cfg: LeadCapture) -> ConfigOut:
    sponsors = db.execute(
        select(EventSponsor.id, EventSponsor.name)
        .where(EventSponsor.event_id == event.id)
        .order_by(EventSponsor.sort_order, EventSponsor.created_at)
    ).all()
    return ConfigOut(
        enabled=cfg.enabled,
        headline=cfg.headline,
        purpose=cfg.purpose,
        recipient_label=cfg.recipient_label,
        share_with_sponsor_id=cfg.share_with_sponsor_id,
        ask_name=cfg.ask_name,
        ask_company=cfg.ask_company,
        gate=bool(cfg.gate),
        notice_version=cfg.notice_version,
        notice=leads.notice_text(db, event, cfg),
        gate_notice=leads.gate_notice_text(db, event, cfg),
        recipient=leads.recipient_name(db, event, cfg),
        mail_configured=mailer.configured(),
        sponsors=[SponsorChoice(id=i, name=n) for i, n in sponsors],
        totals=leads.totals(db, event.id),
        retention_days=leads.KEEP_AFTER_EVENT.days,
    )


@router.get("/events/{event_id}/leads/config", response_model=ConfigOut)
def get_config(event_id: uuid.UUID, user: CurrentUser, db: DbSession) -> ConfigOut:
    event = _load(db, user, event_id)
    cfg = db.get(LeadCapture, event.id)
    if cfg is None:
        cfg = LeadCapture(event_id=event.id, org_id=event.org_id)  # not saved until the host saves
        cfg.enabled, cfg.headline, cfg.purpose, cfg.recipient_label = False, "Stay in touch", "", ""
        cfg.ask_name, cfg.ask_company, cfg.notice_version, cfg.share_with_sponsor_id = True, False, 1, None
    return _out(db, event, cfg)


@router.put("/events/{event_id}/leads/config", response_model=ConfigOut)
def put_config(
    event_id: uuid.UUID, body: ConfigIn, user: CurrentUser, db: DbSession
) -> ConfigOut:
    event = _load(db, user, event_id)
    if body.share_with_sponsor_id is not None:
        s = db.get(EventSponsor, body.share_with_sponsor_id)
        if s is None or s.event_id != event.id:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Choose a sponsor of this event.")
    cfg = leads.get_or_create(db, event)
    before = leads.notice_fingerprint(cfg)
    cfg.enabled, cfg.headline = body.enabled, body.headline
    cfg.purpose, cfg.recipient_label = body.purpose, body.recipient_label
    cfg.share_with_sponsor_id = body.share_with_sponsor_id
    cfg.ask_name, cfg.ask_company = body.ask_name, body.ask_company
    cfg.gate = bool(body.gate and body.enabled)  # a switched-off card cannot hold the gallery closed
    cfg.updated_by = user.id
    cfg.updated_at = datetime.now().astimezone()
    if leads.notice_fingerprint(cfg) != before:
        cfg.notice_version += 1  # what guests agree to changed: earlier consents are for the old wording
    _audit(db, event, user, "leads.config", enabled=body.enabled, notice_version=cfg.notice_version)
    db.commit()
    return _out(db, event, cfg)


class LeadRow(BaseModel):
    id: uuid.UUID
    name: str | None
    email: str
    company: str | None
    state: State
    notice_version: int
    source: str = "card"  # "gate" = given to open the gallery, "card" = the optional card
    marketing_ok: bool = True  # the guest also agreed to be contacted
    created_at: datetime
    confirmed_at: datetime | None


class LeadPage(BaseModel):
    total: int
    items: list[LeadRow]
    totals: dict[str, int]


@router.get("/events/{event_id}/leads", response_model=LeadPage)
def list_leads(
    event_id: uuid.UUID,
    user: CurrentUser,
    db: DbSession,
    state: State | None = None,
    q: Annotated[str | None, Query(max_length=100)] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> LeadPage:
    event = _load(db, user, event_id)
    where = [Lead.event_id == event.id]
    if state:
        where.append(Lead.state == state)
    if q:
        like = f"%{q.strip().lower()}%"
        where.append(
            or_(
                func.lower(Lead.email).like(like),
                func.lower(func.coalesce(Lead.name, "")).like(like),
                func.lower(func.coalesce(Lead.company, "")).like(like),
            )
        )
    total = db.scalar(select(func.count()).select_from(Lead).where(*where)) or 0
    rows = db.scalars(
        select(Lead).where(*where).order_by(Lead.created_at.desc(), Lead.id).limit(limit).offset(offset)
    )
    return LeadPage(
        total=total,
        items=[
            LeadRow(
                id=r.id,
                name=r.name,
                email=r.email,
                company=r.company,
                state=r.state,
                notice_version=r.notice_version,
                source=r.source,
                marketing_ok=r.marketing_ok,
                created_at=r.created_at,
                confirmed_at=r.confirmed_at,
            )
            for r in rows
        ],
        totals=leads.totals(db, event.id),
    )


@router.delete("/events/{event_id}/leads/{lead_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_lead(event_id: uuid.UUID, lead_id: uuid.UUID, user: CurrentUser, db: DbSession) -> None:
    event = _load(db, user, event_id)
    lead = db.get(Lead, lead_id)
    if lead is None or lead.event_id != event.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Lead not found")
    leads.withdraw(db, lead_id)
    _audit(db, event, user, "leads.delete")  # no name, no address
    db.commit()


@router.get("/events/{event_id}/leads/export.csv")
def export_leads(event_id: uuid.UUID, user: CurrentUser, db: DbSession) -> Response:
    """The leads as a file, built now and never stored. Every cell is safe to open in a spreadsheet;
    the 'verified' column says whether the address was confirmed by mail."""
    event = _load(db, user, event_id)
    enforce(db, "analytics.read", f"user:{user.id}")
    rows = list(
        db.scalars(select(Lead).where(Lead.event_id == event.id).order_by(Lead.created_at, Lead.id))
    )
    out = io.StringIO(newline="")
    w = csv.writer(out, lineterminator="\r\n")
    w.writerow(["name", "email", "company", "verified", "may_contact", "given_for", "given_at", "wording_version"])
    for r in rows:
        w.writerow(
            [
                neutralise(r.name),
                neutralise(r.email),
                neutralise(r.company),
                "yes" if r.state == "confirmed" else "no",
                "yes" if r.marketing_ok else "no",
                "opening the gallery" if r.source == "gate" else "stay in touch card",
                r.created_at.isoformat(timespec="minutes"),
                r.notice_version,
            ]
        )
    slug = re.sub(r"[^a-z0-9]+", "-", event.name.lower()).strip("-")[:40] or "event"
    _audit(db, event, user, "leads.export", rows=len(rows))
    db.commit()
    return Response(
        content=b"\xef\xbb\xbf" + out.getvalue().encode("utf-8"),
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="{slug}-leads.csv"',
            "Cache-Control": "no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )
