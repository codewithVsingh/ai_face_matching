"""Phase 19: the two public pages of the CRM - the studio's enquiry form and a client's document page.

No login, no cookie. The link token is in the path; every refusal about the link itself (unknown,
forged, replaced, switched off, document void or not issued) is the same 404. A client's answer to a
document is a typed name and a time, never an IP address or a browser fingerprint, and the page says
plainly that it is not a certified electronic signature."""

from __future__ import annotations

import re
from datetime import UTC, date, datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Header, HTTPException, Request, Response, status
from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator
from sqlalchemy import select

from app import mailtokens, notifications
from app.audit import audit
from app.billing import studio as studio_pay
from app.closed import workspace_closed
from app.crm import docs as crmdocs
from app.crm import intake
from app.crm import pdf as crmpdf
from app.crm.common import line, opt_block, opt_line, settings_of
from app.deps import DbSession
from app.models import CrmDoc, CrmSettings, Organization
from app.ratelimit import (
    RateLimited,
    client_ip,
    enforce,
    grant_password_limiter,
    guest_entry_limiter,
)
from app.security import verify_password

router = APIRouter(prefix="/api", tags=["crm-public"])

_NOT_FOUND = "This page is not available"
_PHONE = re.compile(r"^[0-9+()\-. ]{5,30}$")
NO_STORE = {"Cache-Control": "no-store", "X-Robots-Tag": "noindex, nofollow"}


def _nf() -> HTTPException:
    return HTTPException(status.HTTP_404_NOT_FOUND, _NOT_FOUND)


# =========================================================================================
# the enquiry form
# =========================================================================================
def _org_for_enquiry(db, token: str) -> tuple[Organization, object]:
    org_id = mailtokens.peek(token)
    if org_id is None:
        raise _nf()
    org = db.get(Organization, org_id)
    if org is None or workspace_closed(db, org_id):
        raise _nf()
    s = settings_of(db, org_id)
    if mailtokens.verify("enquiry", token, str(s.enquiry_link_version)) != org.id or not s.enquiry_enabled:
        raise _nf()
    return org, s


class EnquiryPage(BaseModel):
    studio_name: str
    has_logo: bool
    brand_color: str | None
    notice: str
    notice_version: int
    event_types: list[str]


EVENT_TYPES = ["Wedding", "Birthday", "Corporate event", "Conference", "Portrait session", "Product shoot", "Other"]


@router.get("/enquire/{token}", response_model=EnquiryPage)
def enquiry_page(token: str, request: Request, response: Response, db: DbSession) -> EnquiryPage:
    enforce(db, "enquiry.view", client_ip(request))
    org, s = _org_for_enquiry(db, token)
    db.commit()
    response.headers.update(NO_STORE)
    return EnquiryPage(
        studio_name=org.name,
        has_logo=org.logo_data is not None,
        brand_color=org.brand_color,
        notice=intake.effective_notice(s, org.name),
        notice_version=s.enquiry_notice_version,
        event_types=EVENT_TYPES,
    )


class EnquiryIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=240)
    email: EmailStr
    phone: str | None = Field(default=None, max_length=40)
    event_type: str | None = Field(default=None, max_length=60)
    wanted_date: date | None = None
    location: str | None = Field(default=None, max_length=160)
    message: str | None = Field(default=None, max_length=1500)
    consent: bool
    notice_version: int
    website: str = Field(default="", max_length=200)  # a hidden field only a bot fills in

    @field_validator("name")
    @classmethod
    def _name(cls, v: str) -> str:
        v = line(v, 120)
        if not v:
            raise ValueError("Please give your name")
        return v

    @field_validator("phone")
    @classmethod
    def _phone(cls, v: str | None) -> str | None:
        v = opt_line(v, 30)
        if v is not None and not _PHONE.match(v):
            raise ValueError("Enter a phone number with digits only")
        return v


class EnquiryOk(BaseModel):
    ok: bool = True


@router.post("/enquire/{token}", response_model=EnquiryOk, status_code=status.HTTP_201_CREATED)
def send_enquiry(token: str, body: EnquiryIn, request: Request, response: Response, db: DbSession) -> EnquiryOk:
    """Always the same answer whatever the address; a bot's hidden field gets the same answer and
    nothing is stored."""
    enforce(db, "enquiry.submit", client_ip(request))
    org, s = _org_for_enquiry(db, token)
    enforce(db, "enquiry.link", str(org.id))
    enforce(db, "enquiry.address", str(body.email).lower())
    response.headers.update(NO_STORE)
    if body.website.strip():
        return EnquiryOk()
    if not body.consent:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Please tick the box to send your enquiry")
    if body.notice_version != s.enquiry_notice_version:
        raise HTTPException(status.HTTP_409_CONFLICT, "The wording changed; please reload the page and try again")
    intake.create_enquiry_lead(db, org, s, body, "enquiry_form")
    db.commit()
    return EnquiryOk()


@router.get("/enquire/{token}/logo")
def enquiry_logo(token: str, request: Request, db: DbSession) -> Response:
    enforce(db, "doc.logo", client_ip(request))
    org, _ = _org_for_enquiry(db, token)
    if org.logo_data is None:
        raise _nf()
    return Response(org.logo_data, media_type=org.logo_content_type or "image/png",
                    headers={"Cache-Control": "private, max-age=300", "X-Robots-Tag": "noindex"})


# =========================================================================================
# a client's document
# =========================================================================================
class PublicLine(BaseModel):
    description: str
    qty_x100: int
    unit_minor: int
    discount_bp: int
    tax_bp: int
    net_minor: int
    tax_minor: int


class PublicDoc(BaseModel):
    kind: str
    number: str
    title: str
    studio_name: str
    has_logo: bool
    brand_color: str | None
    client_name: str
    client_address: str | None
    client_tax_id: str | None
    currency: str
    lines: list[PublicLine]
    subtotal_minor: int
    tax_minor: int
    total_minor: int
    body: str
    issued_on: date | None
    due_on: date | None
    expired: bool
    decision: str | None
    decided_at: datetime | None
    decided_name: str | None
    can_decide: bool
    fingerprint: str | None
    # invoices only
    status: str | None = None
    paid_minor: int | None = None
    balance_minor: int | None = None
    payment_instructions: str | None = None
    # set when the studio's own payment account can take what is still owed
    online_pay: dict | None = None


def _public(db, d: CrmDoc) -> PublicDoc:
    org = db.get(Organization, d.org_id)
    snap = d.client_snapshot or {}
    today = crmdocs.today()
    expired = bool(d.kind == "quote" and d.decision is None and d.due_on and today > d.due_on)
    out = PublicDoc(
        kind=d.kind, number=d.number or "", title=d.title, studio_name=org.name, has_logo=org.logo_data is not None,
        brand_color=org.brand_color, client_name=snap.get("name") or "", client_address=snap.get("address"),
        client_tax_id=snap.get("tax_id"), currency=d.currency, lines=[PublicLine(**x) for x in d.lines],
        subtotal_minor=d.subtotal_minor, tax_minor=d.tax_minor, total_minor=d.total_minor, body=d.body,
        issued_on=d.issued_on, due_on=d.due_on, expired=expired, decision=d.decision, decided_at=d.decided_at,
        decided_name=d.decided_name, can_decide=bool(d.kind in ("quote", "contract") and d.decision is None and not expired),
        fingerprint=d.text_sha256,
    )
    if d.kind == "invoice":
        paid = crmdocs.paid_of(db, d.id)
        out.status = crmdocs.invoice_status(d, paid)
        out.paid_minor, out.balance_minor = paid, d.total_minor - paid
        out.payment_instructions = d.payment_instructions or None
        payable = studio_pay.can_pay(db, d)
        if payable:
            out.online_pay = {"simulated": payable[1].name == "fake"}
    return out


@router.get("/studio-feed/{token}.ics")
def studio_feed(token: str, request: Request, db: DbSession) -> Response:
    """The studio calendar a calendar app subscribes to. The address is the key: it stops working when
    the studio switches it off or replaces it, and every refusal is the same 404."""
    from app.api import (
        crm_ops,  # late: crm_ops is a staff module, only its calendar helpers are used here
    )

    enforce(db, "crm.feed", client_ip(request))
    org_id = mailtokens.peek(token)
    s = db.get(CrmSettings, org_id) if org_id else None
    if s is None or not s.feed_enabled or mailtokens.verify("feed", token, str(s.feed_version)) != s.org_id or workspace_closed(db, s.org_id):
        raise _nf()
    org = db.get(Organization, s.org_id)
    body = crm_ops.build_ics(crm_ops.feed_items(db, s.org_id, invoices=s.feed_invoices), now=datetime.now(UTC), name=org.name if org else "EventLens")
    return Response(body, media_type="text/calendar; charset=utf-8", headers={"Cache-Control": "private, max-age=900", "X-Robots-Tag": "noindex"})


PassHeader = Annotated[str | None, Header(alias="X-Doc-Pass")]


@router.get("/doc/{token}", response_model=PublicDoc)
def public_doc(token: str, request: Request, response: Response, db: DbSession, x_doc_pass: PassHeader = None) -> PublicDoc:
    enforce(db, "doc.view", client_ip(request))
    d = crmdocs.doc_for_link(db, token)
    if d is None:
        raise _nf()
    if not crmdocs.pass_ok(d, x_doc_pass):  # the studio set a password: say so, show nothing else
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, {"code": "password_required", "message": "This page has a password."})
    if d.viewed_at is None:
        d.viewed_at = datetime.now(UTC)
    out = _public(db, d)
    db.commit()
    response.headers.update(NO_STORE)
    return out


class UnlockIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    password: str = Field(min_length=1, max_length=128)


@router.post("/doc/{token}/unlock")
def unlock_doc(token: str, body: UnlockIn, request: Request, db: DbSession) -> dict:
    ip_key = f"ip:{client_ip(request)}"
    if guest_entry_limiter.blocked(db, ip_key):
        raise RateLimited(guest_entry_limiter.retry_after(), "Too many attempts. Try again later.")
    enforce(db, "doc.view", client_ip(request))
    d = crmdocs.doc_for_link(db, token)
    if d is None:
        guest_entry_limiter.record_failure(db, ip_key)
        raise _nf()
    link_key = f"doc:{d.id}"
    grant_password_limiter.raise_if_blocked(db, link_key)
    if d.link_password_hash is not None and not verify_password(body.password, d.link_password_hash):
        grant_password_limiter.record_failure(db, link_key)
        guest_entry_limiter.record_failure(db, ip_key)
        raise HTTPException(status.HTTP_403_FORBIDDEN, "That password is not right")
    return {"pass": crmdocs.make_pass(d)}


@router.get("/doc/{token}/pdf")
def doc_pdf(token: str, request: Request, db: DbSession, x_doc_pass: PassHeader = None) -> Response:
    """The document as a PDF, the same text the page shows (the studio's copy has its own endpoint)."""
    enforce(db, "doc.view", client_ip(request))
    d = crmdocs.doc_for_token(db, token, x_doc_pass)
    if d is None:
        raise _nf()
    return Response(
        crmpdf.build(db, d), media_type="application/pdf",
        headers={**NO_STORE, "Content-Disposition": f'attachment; filename="{crmpdf.file_name(d)}"'},
    )


@router.get("/doc/{token}/logo")
def doc_logo(token: str, request: Request, db: DbSession, x_doc_pass: PassHeader = None) -> Response:
    enforce(db, "doc.logo", client_ip(request))
    d = crmdocs.doc_for_token(db, token, x_doc_pass)
    if d is None:
        raise _nf()
    org = db.get(Organization, d.org_id)
    if org is None or org.logo_data is None:
        raise _nf()
    return Response(org.logo_data, media_type=org.logo_content_type or "image/png",
                    headers={"Cache-Control": "private, max-age=300", "X-Robots-Tag": "noindex"})


class DecisionIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    decision: Literal["accepted", "declined", "agreed"]
    name: str | None = Field(default=None, max_length=240)
    note: str | None = Field(default=None, max_length=500)
    confirm: bool = False

    @field_validator("name")
    @classmethod
    def _n(cls, v: str | None) -> str | None:
        return opt_line(v, 120)


DECISION_TITLE = {
    "accepted": "A client accepted a quotation",
    "declined": "A client declined a quotation",
    "agreed": "A client agreed to a contract",
}


@router.post("/doc/{token}/decision", response_model=PublicDoc)
def decide(token: str, body: DecisionIn, request: Request, response: Response, db: DbSession, x_doc_pass: PassHeader = None) -> PublicDoc:
    enforce(db, "doc.decide", client_ip(request))
    found = crmdocs.doc_for_token(db, token, x_doc_pass)
    if found is None:
        raise _nf()
    d = db.scalar(select(CrmDoc).where(CrmDoc.id == found.id).with_for_update())
    if d is None or d.state != "issued":
        raise _nf()
    if d.kind == "invoice":
        raise HTTPException(status.HTTP_409_CONFLICT, "An invoice is not answered here")
    ok = {"quote": ("accepted", "declined"), "contract": ("agreed",)}[d.kind]
    if body.decision not in ok:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "That answer does not fit this document")
    if d.decision is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, "This has already been answered")
    if d.kind == "quote" and d.due_on and crmdocs.today() > d.due_on:
        raise HTTPException(status.HTTP_409_CONFLICT, "This quotation has expired; please ask the studio for a new one")
    if body.decision in ("accepted", "agreed") and not body.confirm:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Please tick the box to confirm")
    if body.decision == "agreed" and not body.name:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Please type your full name to agree")
    d.decision = body.decision
    d.decided_at = datetime.now(UTC)
    d.decided_name = body.name
    d.decision_note = opt_block(body.note, 500)
    audit(db, "crm.doc_decision", org_id=d.org_id, object_type="crm_doc", object_id=d.id, kind=d.kind, decision=d.decision)
    notifications.notify(
        db, d.org_id, intake.team_for_leads(db, d.org_id), "crm.doc_decided", DECISION_TITLE[body.decision],
        body=d.number, link=f"/app/crm/docs/{d.id}",
    )
    out = _public(db, d)
    db.commit()
    response.headers.update(NO_STORE)
    return out

