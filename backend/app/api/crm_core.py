"""Phase 19: the CRM's core - settings, enquiry link, contacts (and the client account view), notes and
follow-ups, and leads. Everything is workspace-wide and gated by `crm.view` / `crm.manage` (the owner
holds both; others only when the owner grants them; event-scoped roles can never hold them)."""

from __future__ import annotations

import re
import uuid
from datetime import UTC, date, datetime, timedelta
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query, status
from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator
from sqlalchemy import func, or_, select

from app.billing import entitlements
from app.crm import docs as crmdocs
from app.crm import erase, intake
from app.crm.common import (
    block,
    conflict,
    gate,
    holds,
    invalid,
    line,
    log,
    not_found,
    opt_block,
    opt_line,
    plan_writes,
    settings_of,
)
from app.deps import CurrentUser, DbSession, load_event, load_membership
from app.models import (
    CRM_CURRENCIES,
    LEAD_SOURCES,
    Contact,
    CrmDoc,
    CrmLead,
    CrmNote,
    Event,
    Expense,
    Job,
    Lead,
    Membership,
    Organization,
    User,
)

router = APIRouter(prefix="/api/workspaces/{org_id}/crm", tags=["crm"], dependencies=[Depends(plan_writes)])
events_router = APIRouter(prefix="/api/events", tags=["crm"], dependencies=[Depends(plan_writes)])

_PHONE = re.compile(r"^[0-9+()\-. ]{5,30}$")


def _phone(v: str | None) -> str | None:
    v = opt_line(v, 30)
    if v is not None and not _PHONE.match(v):
        raise ValueError("Enter a phone number with digits only (and + ( ) - .)")
    return v


# =========================================================================================
# settings
# =========================================================================================
class SettingsOut(BaseModel):
    currency: str
    currency_locked: bool
    currencies: list[dict]
    default_tax_bp: int
    payment_terms_days: int
    quote_valid_days: int
    quote_prefix: str
    contract_prefix: str
    invoice_prefix: str
    next_quote: int
    next_contract: int
    next_invoice: int
    payment_instructions: str
    invoice_terms: str


class SettingsIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    currency: str | None = None
    default_tax_bp: int | None = Field(default=None, ge=0, le=10000)
    payment_terms_days: int | None = Field(default=None, ge=0, le=365)
    quote_valid_days: int | None = Field(default=None, ge=1, le=365)
    quote_prefix: str | None = Field(default=None, max_length=10)
    contract_prefix: str | None = Field(default=None, max_length=10)
    invoice_prefix: str | None = Field(default=None, max_length=10)
    next_quote: int | None = Field(default=None, ge=1, le=10**7)
    next_contract: int | None = Field(default=None, ge=1, le=10**7)
    next_invoice: int | None = Field(default=None, ge=1, le=10**7)
    payment_instructions: str | None = Field(default=None, max_length=1000)
    invoice_terms: str | None = Field(default=None, max_length=2000)


def _money_used(db, org_id) -> bool:
    """Currency is fixed once any document has been issued or an expense recorded."""
    issued = db.scalar(
        select(func.count()).select_from(CrmDoc).where(CrmDoc.org_id == org_id, CrmDoc.state != "draft")
    )
    spent = db.scalar(select(func.count()).select_from(Expense).where(Expense.org_id == org_id))
    return bool(issued or spent)


def _settings_out(db, org_id) -> SettingsOut:
    s = settings_of(db, org_id)
    return SettingsOut(
        currency=s.currency,
        currency_locked=_money_used(db, org_id),
        currencies=[{"code": c, "decimals": d} for c, d in CRM_CURRENCIES.items()],
        default_tax_bp=s.default_tax_bp,
        payment_terms_days=s.payment_terms_days,
        quote_valid_days=s.quote_valid_days,
        quote_prefix=s.quote_prefix,
        contract_prefix=s.contract_prefix,
        invoice_prefix=s.invoice_prefix,
        next_quote=s.next_quote,
        next_contract=s.next_contract,
        next_invoice=s.next_invoice,
        payment_instructions=s.payment_instructions,
        invoice_terms=s.invoice_terms,
    )


@router.get("/settings", response_model=SettingsOut)
def get_settings_(org_id: uuid.UUID, user: CurrentUser, db: DbSession) -> SettingsOut:
    gate(db, user, org_id, "crm.view")
    out = _settings_out(db, org_id)
    db.commit()
    return out


@router.patch("/settings", response_model=SettingsOut)
def patch_settings(org_id: uuid.UUID, body: SettingsIn, user: CurrentUser, db: DbSession) -> SettingsOut:
    gate(db, user, org_id, "finance.manage")
    s = settings_of(db, org_id, lock=True)
    changes = body.model_dump(exclude_unset=True, exclude_none=True)
    if "currency" in changes and changes["currency"] != s.currency:
        if changes["currency"] not in CRM_CURRENCIES:
            raise invalid("That currency is not available")
        if _money_used(db, org_id):
            raise conflict("The currency cannot change once a document is issued or an expense is recorded")
    for k in ("quote_prefix", "contract_prefix", "invoice_prefix"):
        if k in changes:
            changes[k] = re.sub(r"[^A-Za-z0-9\-_/]", "", changes[k])[:10]
    for k in ("next_quote", "next_contract", "next_invoice"):
        if k in changes and changes[k] < getattr(s, k):
            raise conflict("Numbers can only move forward, so no number is ever used twice")
    for k in ("payment_instructions", "invoice_terms"):
        if k in changes:
            changes[k] = block(changes[k], 2000)
    for k, v in changes.items():
        setattr(s, k, v)
    s.updated_at = datetime.now(UTC)
    log(db, user, org_id, "crm.settings", "organization", org_id, fields=sorted(changes))
    out = _settings_out(db, org_id)
    db.commit()
    return out


# ---- the enquiry link ------------------------------------------------------------------------
class EnquiryOut(BaseModel):
    enabled: bool
    path: str  # the in-app path of the public form; only staff who may manage the CRM see it
    notice: str
    default_notice: str
    notice_version: int


class EnquiryIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    enabled: bool
    notice: str = Field(default="", max_length=600)


def _enquiry_out(db, org_id) -> EnquiryOut:
    s = settings_of(db, org_id)
    studio = db.get(Organization, org_id).name
    return EnquiryOut(
        enabled=s.enquiry_enabled,
        path=f"/enquire/{crmdocs.enquiry_token(org_id, s.enquiry_link_version)}",
        notice=s.enquiry_notice,
        default_notice=intake.default_notice(studio),
        notice_version=s.enquiry_notice_version,
    )


@router.get("/enquiry", response_model=EnquiryOut)
def get_enquiry(org_id: uuid.UUID, user: CurrentUser, db: DbSession) -> EnquiryOut:
    gate(db, user, org_id, "crm.manage")
    out = _enquiry_out(db, org_id)
    db.commit()
    return out


@router.put("/enquiry", response_model=EnquiryOut)
def put_enquiry(org_id: uuid.UUID, body: EnquiryIn, user: CurrentUser, db: DbSession) -> EnquiryOut:
    gate(db, user, org_id, "crm.manage")
    if body.enabled:  # switching the form off is never refused
        entitlements.require_feature(db, db.get(Organization, org_id), "crm")
    s = settings_of(db, org_id, lock=True)
    notice = block(body.notice, 600)
    if notice != s.enquiry_notice:
        s.enquiry_notice = notice
        s.enquiry_notice_version += 1
    s.enquiry_enabled = body.enabled
    log(db, user, org_id, "crm.enquiry_settings", "organization", org_id, enabled=body.enabled)
    out = _enquiry_out(db, org_id)
    db.commit()
    return out


@router.post("/enquiry/replace", response_model=EnquiryOut)
def replace_enquiry(org_id: uuid.UUID, user: CurrentUser, db: DbSession) -> EnquiryOut:
    gate(db, user, org_id, "crm.manage")
    s = settings_of(db, org_id, lock=True)
    s.enquiry_link_version += 1
    log(db, user, org_id, "crm.enquiry_replace", "organization", org_id)
    out = _enquiry_out(db, org_id)
    db.commit()
    return out


# =========================================================================================
# contacts
# =========================================================================================
ContactKind = Literal["person", "company", "vendor", "freelancer"]


class ContactIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: ContactKind = "person"
    name: str = Field(min_length=1, max_length=240)
    company_id: uuid.UUID | None = None
    email: EmailStr | None = None
    phone: str | None = None
    address: str | None = Field(default=None, max_length=500)
    tax_id: str | None = Field(default=None, max_length=40)
    notes: str | None = Field(default=None, max_length=2000)

    @field_validator("name")
    @classmethod
    def _name(cls, v: str) -> str:
        v = line(v, 120)
        if not v:
            raise ValueError("Give a name")
        return v

    @field_validator("phone")
    @classmethod
    def _ph(cls, v: str | None) -> str | None:
        return _phone(v)


class ContactPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: ContactKind | None = None
    name: str | None = Field(default=None, min_length=1, max_length=240)
    company_id: uuid.UUID | None = None
    email: EmailStr | None = None
    phone: str | None = None
    address: str | None = Field(default=None, max_length=500)
    tax_id: str | None = Field(default=None, max_length=40)
    notes: str | None = Field(default=None, max_length=2000)

    @field_validator("name")
    @classmethod
    def _name(cls, v: str | None) -> str | None:
        if v is None:
            return v
        v = line(v, 120)
        if not v:
            raise ValueError("Give a name")
        return v

    @field_validator("phone")
    @classmethod
    def _ph(cls, v: str | None) -> str | None:
        return _phone(v)


class ContactOut(BaseModel):
    id: uuid.UUID
    kind: str
    name: str
    company_id: uuid.UUID | None
    company_name: str | None
    email: str | None
    phone: str | None
    address: str | None
    tax_id: str | None
    notes: str | None
    archived: bool
    erased: bool
    created_at: datetime


def contact_out(c: Contact, company_names: dict) -> ContactOut:
    return ContactOut(
        id=c.id,
        kind=c.kind,
        name=c.name,
        company_id=c.company_id,
        company_name=company_names.get(c.company_id),
        email=c.email,
        phone=c.phone,
        address=c.address,
        tax_id=c.tax_id,
        notes=c.notes,
        archived=c.archived_at is not None,
        erased=c.erased_at is not None,
        created_at=c.created_at,
    )


def _company_names(db, contacts: list[Contact]) -> dict:
    ids = {c.company_id for c in contacts if c.company_id}
    if not ids:
        return {}
    return dict(db.execute(select(Contact.id, Contact.name).where(Contact.id.in_(ids))).all())


def load_contact(db, org_id: uuid.UUID, contact_id: uuid.UUID) -> Contact:
    c = db.scalar(select(Contact).where(Contact.id == contact_id, Contact.org_id == org_id))
    if c is None:
        raise not_found("Contact")
    return c


def _check_company(db, org_id, company_id, self_id=None) -> None:
    if company_id is None:
        return
    co = db.scalar(select(Contact).where(Contact.id == company_id, Contact.org_id == org_id))
    if co is None or co.kind != "company":
        raise invalid("Choose a company from this workspace")
    if self_id is not None and co.id == self_id:
        raise invalid("A contact cannot belong to itself")


@router.get("/contacts", response_model=list[ContactOut])
def list_contacts(
    org_id: uuid.UUID,
    user: CurrentUser,
    db: DbSession,
    q: Annotated[str | None, Query(max_length=100)] = None,
    kind: ContactKind | None = None,
    archived: bool = False,
    limit: Annotated[int, Query(ge=1, le=500)] = 200,
) -> list[ContactOut]:
    gate(db, user, org_id, "crm.view")
    stmt = select(Contact).where(Contact.org_id == org_id)
    stmt = stmt.where(Contact.archived_at.is_not(None) if archived else Contact.archived_at.is_(None))
    if kind:
        stmt = stmt.where(Contact.kind == kind)
    if q:
        like = f"%{q.strip()}%"
        stmt = stmt.where(or_(Contact.name.ilike(like), Contact.email.ilike(like)))
    rows = db.scalars(stmt.order_by(func.lower(Contact.name)).limit(limit)).all()
    names = _company_names(db, list(rows))
    return [contact_out(c, names) for c in rows]


@router.post("/contacts", response_model=ContactOut, status_code=status.HTTP_201_CREATED)
def create_contact(org_id: uuid.UUID, body: ContactIn, user: CurrentUser, db: DbSession) -> ContactOut:
    gate(db, user, org_id, "crm.manage")
    _check_company(db, org_id, body.company_id)
    c = Contact(
        org_id=org_id,
        kind=body.kind,
        name=body.name,
        company_id=body.company_id if body.kind != "company" else None,
        email=str(body.email).lower() if body.email else None,
        phone=body.phone,
        address=opt_block(body.address, 500),
        tax_id=opt_line(body.tax_id, 40),
        notes=opt_block(body.notes, 2000),
        created_by=user.id,
    )
    db.add(c)
    db.flush()
    log(db, user, org_id, "crm.contact_create", "contact", c.id, kind=c.kind)
    out = contact_out(c, _company_names(db, [c]))
    db.commit()
    return out


@router.get("/contacts/{contact_id}", response_model=ContactOut)
def get_contact(org_id: uuid.UUID, contact_id: uuid.UUID, user: CurrentUser, db: DbSession) -> ContactOut:
    gate(db, user, org_id, "crm.view")
    c = load_contact(db, org_id, contact_id)
    return contact_out(c, _company_names(db, [c]))


@router.patch("/contacts/{contact_id}", response_model=ContactOut)
def patch_contact(
    org_id: uuid.UUID, contact_id: uuid.UUID, body: ContactPatch, user: CurrentUser, db: DbSession
) -> ContactOut:
    gate(db, user, org_id, "crm.manage")
    c = load_contact(db, org_id, contact_id)
    if c.erased_at is not None:
        raise conflict("This contact's details were erased")
    ch = body.model_dump(exclude_unset=True)
    if "company_id" in ch:
        _check_company(db, org_id, ch["company_id"], c.id)
    for k, v in ch.items():
        if k == "email":
            v = str(v).lower() if v else None
        elif k == "address":
            v = opt_block(v, 500)
        elif k == "notes":
            v = opt_block(v, 2000)
        elif k == "tax_id":
            v = opt_line(v, 40)
        elif k in ("name", "kind") and v is None:
            continue
        setattr(c, k, v)
    if c.kind == "company":
        c.company_id = None
    log(db, user, org_id, "crm.contact_update", "contact", c.id, fields=sorted(ch))
    out = contact_out(c, _company_names(db, [c]))
    db.commit()
    return out


@router.post("/contacts/{contact_id}/archive", response_model=ContactOut)
def archive_contact(org_id: uuid.UUID, contact_id: uuid.UUID, user: CurrentUser, db: DbSession) -> ContactOut:
    gate(db, user, org_id, "crm.manage")
    c = load_contact(db, org_id, contact_id)
    c.archived_at = c.archived_at or datetime.now(UTC)
    log(db, user, org_id, "crm.contact_archive", "contact", c.id)
    out = contact_out(c, _company_names(db, [c]))
    db.commit()
    return out


@router.post("/contacts/{contact_id}/unarchive", response_model=ContactOut)
def unarchive_contact(org_id: uuid.UUID, contact_id: uuid.UUID, user: CurrentUser, db: DbSession) -> ContactOut:
    gate(db, user, org_id, "crm.manage")
    c = load_contact(db, org_id, contact_id)
    if c.erased_at is not None:
        raise conflict("An erased contact cannot be restored")
    c.archived_at = None
    log(db, user, org_id, "crm.contact_unarchive", "contact", c.id)
    out = contact_out(c, _company_names(db, [c]))
    db.commit()
    return out


class EraseIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    confirm_text: str


@router.post("/contacts/{contact_id}/erase", response_model=ContactOut)
def erase_contact(
    org_id: uuid.UUID, contact_id: uuid.UUID, body: EraseIn, user: CurrentUser, db: DbSession
) -> ContactOut:
    """Remove a person's details everywhere except the issued documents and payments (the studio's
    accounting records, which keep the name and address as they were issued)."""
    gate(db, user, org_id, "crm.manage")
    if body.confirm_text.strip() != "ERASE":
        raise invalid("Type ERASE to confirm")
    c = load_contact(db, org_id, contact_id)
    if c.erased_at is not None:
        raise conflict("Already erased")
    counts = erase.erase_contact(db, c)
    log(db, user, org_id, "crm.contact_erase", "contact", c.id, **counts)
    out = contact_out(c, {})
    db.commit()
    return out


# =========================================================================================
# notes and follow-ups
# =========================================================================================
NoteKind = Literal["note", "call", "meeting", "follow_up"]


class NoteIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    lead_id: uuid.UUID | None = None
    contact_id: uuid.UUID | None = None
    job_id: uuid.UUID | None = None
    kind: NoteKind = "note"
    body: str = Field(min_length=1, max_length=2000)
    due_at: datetime | None = None

    @field_validator("body")
    @classmethod
    def _body(cls, v: str) -> str:
        v = block(v, 2000)
        if not v:
            raise ValueError("Write something")
        return v


class NotePatch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    body: str | None = Field(default=None, min_length=1, max_length=2000)
    due_at: datetime | None = None
    done: bool | None = None


class NoteOut(BaseModel):
    id: uuid.UUID
    lead_id: uuid.UUID | None
    contact_id: uuid.UUID | None
    job_id: uuid.UUID | None
    kind: str
    body: str
    due_at: datetime | None
    done_at: datetime | None
    overdue: bool
    by: str | None
    created_at: datetime


def note_out(n: CrmNote, who: dict) -> NoteOut:
    now = datetime.now(UTC)
    return NoteOut(
        id=n.id,
        lead_id=n.lead_id,
        contact_id=n.contact_id,
        job_id=n.job_id,
        kind=n.kind,
        body=n.body,
        due_at=n.due_at,
        done_at=n.done_at,
        overdue=bool(n.kind == "follow_up" and n.done_at is None and n.due_at and n.due_at < now),
        by=who.get(n.created_by),
        created_at=n.created_at,
    )


def _who(db, notes: list[CrmNote]) -> dict:
    ids = {n.created_by for n in notes if n.created_by}
    if not ids:
        return {}
    return dict(db.execute(select(User.id, User.display_name).where(User.id.in_(ids))).all())


@router.get("/notes", response_model=list[NoteOut])
def list_notes(
    org_id: uuid.UUID,
    user: CurrentUser,
    db: DbSession,
    lead_id: uuid.UUID | None = None,
    contact_id: uuid.UUID | None = None,
    job_id: uuid.UUID | None = None,
) -> list[NoteOut]:
    gate(db, user, org_id, "crm.view")
    if not (lead_id or contact_id or job_id):
        raise invalid("Say whose notes to list")
    stmt = select(CrmNote).where(CrmNote.org_id == org_id)
    if lead_id:
        stmt = stmt.where(CrmNote.lead_id == lead_id)
    if contact_id:
        stmt = stmt.where(CrmNote.contact_id == contact_id)
    if job_id:
        stmt = stmt.where(CrmNote.job_id == job_id)
    rows = db.scalars(stmt.order_by(CrmNote.created_at.desc()).limit(300)).all()
    who = _who(db, list(rows))
    return [note_out(n, who) for n in rows]


def _check_subject(db, org_id, body: NoteIn) -> None:
    given = [x for x in (body.lead_id, body.contact_id, body.job_id) if x]
    if len(given) != 1:
        raise invalid("A note belongs to exactly one lead, contact or job")
    if body.lead_id and not db.scalar(select(CrmLead.id).where(CrmLead.id == body.lead_id, CrmLead.org_id == org_id)):
        raise not_found("Lead")
    if body.contact_id and not db.scalar(select(Contact.id).where(Contact.id == body.contact_id, Contact.org_id == org_id)):
        raise not_found("Contact")
    if body.job_id and not db.scalar(select(Job.id).where(Job.id == body.job_id, Job.org_id == org_id)):
        raise not_found("Job")


@router.post("/notes", response_model=NoteOut, status_code=status.HTTP_201_CREATED)
def create_note(org_id: uuid.UUID, body: NoteIn, user: CurrentUser, db: DbSession) -> NoteOut:
    gate(db, user, org_id, "crm.manage")
    _check_subject(db, org_id, body)
    if body.kind == "follow_up" and body.due_at is None:
        raise invalid("A follow-up needs a date and time")
    if body.kind != "follow_up" and body.due_at is not None:
        raise invalid("Only a follow-up has a due time")
    n = CrmNote(
        org_id=org_id,
        lead_id=body.lead_id,
        contact_id=body.contact_id,
        job_id=body.job_id,
        kind=body.kind,
        body=body.body,
        due_at=body.due_at,
        created_by=user.id,
    )
    db.add(n)
    db.flush()
    log(db, user, org_id, "crm.note_create", "crm_note", n.id, kind=n.kind)
    out = note_out(n, {user.id: user.display_name})
    db.commit()
    return out


def _load_note(db, org_id, note_id) -> CrmNote:
    n = db.scalar(select(CrmNote).where(CrmNote.id == note_id, CrmNote.org_id == org_id))
    if n is None:
        raise not_found("Note")
    return n


@router.patch("/notes/{note_id}", response_model=NoteOut)
def patch_note(
    org_id: uuid.UUID, note_id: uuid.UUID, body: NotePatch, user: CurrentUser, db: DbSession
) -> NoteOut:
    gate(db, user, org_id, "crm.manage")
    n = _load_note(db, org_id, note_id)
    ch = body.model_dump(exclude_unset=True)
    if ch.get("body"):
        n.body = block(ch["body"], 2000) or n.body
    if "due_at" in ch:
        if n.kind != "follow_up":
            raise invalid("Only a follow-up has a due time")
        if ch["due_at"] is None:
            raise invalid("A follow-up needs a date and time")
        n.due_at = ch["due_at"]
        n.notified_at = None
    if ch.get("done") is not None:
        n.done_at = datetime.now(UTC) if ch["done"] else None
    log(db, user, org_id, "crm.note_update", "crm_note", n.id)
    out = note_out(n, _who(db, [n]))
    db.commit()
    return out


@router.delete("/notes/{note_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_note(org_id: uuid.UUID, note_id: uuid.UUID, user: CurrentUser, db: DbSession) -> None:
    gate(db, user, org_id, "crm.manage")
    n = _load_note(db, org_id, note_id)
    db.delete(n)
    log(db, user, org_id, "crm.note_delete", "crm_note", note_id)
    db.commit()


class FollowUpOut(NoteOut):
    subject_type: str
    subject_id: uuid.UUID
    subject_name: str


def _names(db, model, ids) -> dict:
    ids = [i for i in ids if i]
    if not ids:
        return {}
    return dict(db.execute(select(model.id, model.name).where(model.id.in_(ids))).all())


@router.get("/follow-ups", response_model=list[FollowUpOut])
def list_follow_ups(
    org_id: uuid.UUID,
    user: CurrentUser,
    db: DbSession,
    due_within_days: Annotated[int | None, Query(ge=0, le=365)] = None,
) -> list[FollowUpOut]:
    """Open follow-ups, soonest first; with `due_within_days` only those due by then (overdue included)."""
    gate(db, user, org_id, "crm.view")
    stmt = select(CrmNote).where(
        CrmNote.org_id == org_id, CrmNote.kind == "follow_up", CrmNote.done_at.is_(None)
    )
    if due_within_days is not None:
        stmt = stmt.where(CrmNote.due_at <= datetime.now(UTC) + timedelta(days=due_within_days))
    rows = list(db.scalars(stmt.order_by(CrmNote.due_at).limit(300)))
    who = _who(db, rows)
    leads = _names(db, CrmLead, [n.lead_id for n in rows])
    contacts = _names(db, Contact, [n.contact_id for n in rows])
    jobs = _names(db, Job, [n.job_id for n in rows])
    out = []
    for n in rows:
        if n.lead_id:
            st, sid, sn = "lead", n.lead_id, leads.get(n.lead_id, "")
        elif n.contact_id:
            st, sid, sn = "contact", n.contact_id, contacts.get(n.contact_id, "")
        else:
            st, sid, sn = "job", n.job_id, jobs.get(n.job_id, "")
        out.append(FollowUpOut(**note_out(n, who).model_dump(), subject_type=st, subject_id=sid, subject_name=sn))
    return out


# =========================================================================================
# leads
# =========================================================================================
Stage = Literal["new", "contacted", "quoted", "won", "lost"]
ManualSource = Literal["manual", "referral", "other"]


class LeadIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=240)
    email: EmailStr | None = None
    phone: str | None = None
    source: ManualSource = "manual"
    source_detail: str | None = Field(default=None, max_length=120)
    event_type: str | None = Field(default=None, max_length=60)
    wanted_date: date | None = None
    location: str | None = Field(default=None, max_length=160)
    budget_minor: int | None = Field(default=None, ge=0, le=10**12)
    message: str | None = Field(default=None, max_length=2000)
    owner_user_id: uuid.UUID | None = None
    contact_id: uuid.UUID | None = None

    @field_validator("name")
    @classmethod
    def _name(cls, v: str) -> str:
        v = line(v, 120)
        if not v:
            raise ValueError("Give a name")
        return v

    @field_validator("phone")
    @classmethod
    def _ph(cls, v: str | None) -> str | None:
        return _phone(v)


class LeadPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str | None = Field(default=None, min_length=1, max_length=240)
    email: EmailStr | None = None
    phone: str | None = None
    source: ManualSource | None = None
    source_detail: str | None = Field(default=None, max_length=120)
    event_type: str | None = Field(default=None, max_length=60)
    wanted_date: date | None = None
    location: str | None = Field(default=None, max_length=160)
    budget_minor: int | None = Field(default=None, ge=0, le=10**12)
    message: str | None = Field(default=None, max_length=2000)
    owner_user_id: uuid.UUID | None = None
    contact_id: uuid.UUID | None = None

    @field_validator("name")
    @classmethod
    def _name(cls, v: str | None) -> str | None:
        if v is None:
            return v
        v = line(v, 120)
        if not v:
            raise ValueError("Give a name")
        return v

    @field_validator("phone")
    @classmethod
    def _ph(cls, v: str | None) -> str | None:
        return _phone(v)


class StageIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    stage: Stage
    lost_reason: str | None = Field(default=None, max_length=300)


class LeadOut(BaseModel):
    id: uuid.UUID
    name: str
    email: str | None
    phone: str | None
    source: str
    source_detail: str | None
    stage: str
    event_type: str | None
    wanted_date: date | None
    location: str | None
    budget_minor: int | None
    message: str | None
    owner_user_id: uuid.UUID | None
    owner_name: str | None
    contact_id: uuid.UUID | None
    lost_reason: str | None
    next_follow_up: datetime | None
    follow_up_overdue: bool
    created_at: datetime
    updated_at: datetime
    closed_at: datetime | None


def leads_out(db, rows: list[CrmLead]) -> list[LeadOut]:
    if not rows:
        return []
    ids = [r.id for r in rows]
    nxt = dict(
        db.execute(
            select(CrmNote.lead_id, func.min(CrmNote.due_at))
            .where(CrmNote.lead_id.in_(ids), CrmNote.kind == "follow_up", CrmNote.done_at.is_(None))
            .group_by(CrmNote.lead_id)
        ).all()
    )
    owner_ids = [r.owner_user_id for r in rows if r.owner_user_id]
    owners = (
        dict(db.execute(select(User.id, User.display_name).where(User.id.in_(owner_ids))).all())
        if owner_ids
        else {}
    )
    now = datetime.now(UTC)
    return [
        LeadOut(
            id=r.id,
            name=r.name,
            email=r.email,
            phone=r.phone,
            source=r.source,
            source_detail=r.source_detail,
            stage=r.stage,
            event_type=r.event_type,
            wanted_date=r.wanted_date,
            location=r.location,
            budget_minor=r.budget_minor,
            message=r.message,
            owner_user_id=r.owner_user_id,
            owner_name=owners.get(r.owner_user_id),
            contact_id=r.contact_id,
            lost_reason=r.lost_reason,
            next_follow_up=nxt.get(r.id),
            follow_up_overdue=bool(nxt.get(r.id) and nxt[r.id] < now and r.stage not in ("won", "lost")),
            created_at=r.created_at,
            updated_at=r.updated_at,
            closed_at=r.closed_at,
        )
        for r in rows
    ]


def load_lead(db, org_id, lead_id) -> CrmLead:
    r = db.scalar(select(CrmLead).where(CrmLead.id == lead_id, CrmLead.org_id == org_id))
    if r is None:
        raise not_found("Lead")
    return r


def _check_owner(db, org_id, user_id) -> None:
    if user_id is None:
        return
    m = db.scalar(select(Membership).where(Membership.org_id == org_id, Membership.user_id == user_id))
    if m is None or not holds(m, "crm.view"):
        raise invalid("Choose a team member who can use the CRM")


@router.get("/leads", response_model=list[LeadOut])
def list_leads(
    org_id: uuid.UUID,
    user: CurrentUser,
    db: DbSession,
    stage: Stage | None = None,
    source: str | None = None,
    q: Annotated[str | None, Query(max_length=100)] = None,
    limit: Annotated[int, Query(ge=1, le=500)] = 300,
) -> list[LeadOut]:
    gate(db, user, org_id, "crm.view")
    stmt = select(CrmLead).where(CrmLead.org_id == org_id)
    if stage:
        stmt = stmt.where(CrmLead.stage == stage)
    if source:
        if source not in LEAD_SOURCES:
            raise invalid("Unknown source")
        stmt = stmt.where(CrmLead.source == source)
    if q:
        like = f"%{q.strip()}%"
        stmt = stmt.where(or_(CrmLead.name.ilike(like), CrmLead.email.ilike(like)))
    rows = list(db.scalars(stmt.order_by(CrmLead.created_at.desc()).limit(limit)))
    return leads_out(db, rows)


@router.post("/leads", response_model=LeadOut, status_code=status.HTTP_201_CREATED)
def create_lead(org_id: uuid.UUID, body: LeadIn, user: CurrentUser, db: DbSession) -> LeadOut:
    gate(db, user, org_id, "crm.manage")
    _check_owner(db, org_id, body.owner_user_id)
    if body.contact_id is not None:
        load_contact(db, org_id, body.contact_id)
    r = CrmLead(
        org_id=org_id,
        name=body.name,
        email=str(body.email).lower() if body.email else None,
        phone=body.phone,
        source=body.source,
        source_detail=opt_line(body.source_detail, 120),
        event_type=opt_line(body.event_type, 60),
        wanted_date=body.wanted_date,
        location=opt_line(body.location, 160),
        budget_minor=body.budget_minor,
        message=opt_block(body.message, 2000),
        owner_user_id=body.owner_user_id or user.id,
        contact_id=body.contact_id,
    )
    db.add(r)
    db.flush()
    log(db, user, org_id, "crm.lead_create", "crm_lead", r.id, source=r.source)
    out = leads_out(db, [r])[0]
    db.commit()
    return out


@router.get("/leads/{lead_id}", response_model=LeadOut)
def get_lead(org_id: uuid.UUID, lead_id: uuid.UUID, user: CurrentUser, db: DbSession) -> LeadOut:
    gate(db, user, org_id, "crm.view")
    return leads_out(db, [load_lead(db, org_id, lead_id)])[0]


@router.patch("/leads/{lead_id}", response_model=LeadOut)
def patch_lead(
    org_id: uuid.UUID, lead_id: uuid.UUID, body: LeadPatch, user: CurrentUser, db: DbSession
) -> LeadOut:
    gate(db, user, org_id, "crm.manage")
    r = load_lead(db, org_id, lead_id)
    ch = body.model_dump(exclude_unset=True)
    if "owner_user_id" in ch:
        _check_owner(db, org_id, ch["owner_user_id"])
    if ch.get("contact_id") is not None:
        load_contact(db, org_id, ch["contact_id"])
    for k, v in ch.items():
        if k == "email":
            v = str(v).lower() if v else None
        elif k == "message":
            v = opt_block(v, 2000)
        elif k in ("source_detail", "event_type", "location"):
            v = opt_line(v, 160)
        elif k in ("name", "source") and v is None:
            continue
        setattr(r, k, v)
    r.updated_at = datetime.now(UTC)
    log(db, user, org_id, "crm.lead_update", "crm_lead", r.id, fields=sorted(ch))
    out = leads_out(db, [r])[0]
    db.commit()
    return out


def set_stage(r: CrmLead, stage: str, lost_reason: str | None = None) -> None:
    """Move a lead; `lost` needs a reason, `won` and `lost` close it, anything else reopens it."""
    if stage == "lost":
        reason = line(lost_reason, 300)
        if not reason:
            raise invalid("Say why the enquiry was lost")
        r.lost_reason = reason
    else:
        r.lost_reason = None
    r.stage = stage
    r.closed_at = datetime.now(UTC) if stage in ("won", "lost") else None
    r.updated_at = datetime.now(UTC)


@router.post("/leads/{lead_id}/stage", response_model=LeadOut)
def move_lead(
    org_id: uuid.UUID, lead_id: uuid.UUID, body: StageIn, user: CurrentUser, db: DbSession
) -> LeadOut:
    gate(db, user, org_id, "crm.manage")
    r = load_lead(db, org_id, lead_id)
    before = r.stage
    set_stage(r, body.stage, body.lost_reason)
    log(db, user, org_id, "crm.lead_stage", "crm_lead", r.id, from_stage=before, to_stage=r.stage)
    out = leads_out(db, [r])[0]
    db.commit()
    return out


@router.post("/leads/{lead_id}/convert", response_model=ContactOut)
def convert_lead(org_id: uuid.UUID, lead_id: uuid.UUID, user: CurrentUser, db: DbSession) -> ContactOut:
    """Make (or reuse) a contact from the lead's details so quotations and jobs can be made."""
    gate(db, user, org_id, "crm.manage")
    r = load_lead(db, org_id, lead_id)
    if r.contact_id:
        c = load_contact(db, org_id, r.contact_id)
        return contact_out(c, _company_names(db, [c]))
    c = Contact(org_id=org_id, kind="person", name=r.name, email=r.email, phone=r.phone, created_by=user.id)
    db.add(c)
    db.flush()
    r.contact_id = c.id
    r.updated_at = datetime.now(UTC)
    log(db, user, org_id, "crm.lead_convert", "crm_lead", r.id, contact_id=str(c.id))
    out = contact_out(c, {})
    db.commit()
    return out


@router.delete("/leads/{lead_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_lead(org_id: uuid.UUID, lead_id: uuid.UUID, user: CurrentUser, db: DbSession) -> None:
    gate(db, user, org_id, "crm.manage")
    r = load_lead(db, org_id, lead_id)
    db.delete(r)  # its notes go with it; documents and jobs only lose the link
    log(db, user, org_id, "crm.lead_delete", "crm_lead", lead_id)
    db.commit()


# ---- from a Phase 18 guest lead -----------------------------------------------------------------
class ToCrmOut(BaseModel):
    lead_id: uuid.UUID


@events_router.post("/{event_id}/leads/{guest_lead_id}/to-crm", response_model=ToCrmOut, status_code=201)
def guest_lead_to_crm(
    event_id: uuid.UUID, guest_lead_id: uuid.UUID, user: CurrentUser, db: DbSession
) -> ToCrmOut:
    """The host's own act: copy ONE confirmed guest e-mail from an event's lead card into the CRM.
    Only the name, e-mail and company the guest typed are copied, together with the wording version
    they ticked. Nothing about what the guest looked at exists on either side."""
    event: Event = load_event(db, user, event_id, need="leads.manage")
    load_membership(db, user, event.org_id, perm="crm.manage")
    g = db.scalar(select(Lead).where(Lead.id == guest_lead_id, Lead.event_id == event.id))
    if g is None:
        raise not_found("Lead")
    if g.state != "confirmed":
        raise conflict("Only an address the guest has confirmed can be added to the CRM")
    detail = f"Guest card, {event.name}"[:120]
    exists = db.scalar(
        select(CrmLead.id).where(
            CrmLead.org_id == event.org_id,
            CrmLead.source == "event_guest",
            CrmLead.source_detail == detail,
            func.lower(CrmLead.email) == g.email.lower(),
        )
    )
    if exists:
        raise conflict("This guest is already in the CRM")
    name = " ".join(x for x in (g.name, f"({g.company})" if g.company else None) if x) or g.email
    r = CrmLead(
        org_id=event.org_id,
        name=line(name, 120),
        email=g.email.lower(),
        source="event_guest",
        source_detail=detail,
        notice_version=g.notice_version,
        owner_user_id=user.id,
    )
    db.add(r)
    db.flush()
    log(db, user, event.org_id, "crm.lead_from_guest", "crm_lead", r.id, event_id=str(event.id))
    db.commit()
    return ToCrmOut(lead_id=r.id)


# =========================================================================================
# the client account view (agency management)
# =========================================================================================
class AccountDoc(BaseModel):
    id: uuid.UUID
    kind: str
    number: str | None
    title: str
    state: str
    status: str | None  # invoices: unpaid | part_paid | paid | overdue | void
    decision: str | None
    total_minor: int | None  # None unless the caller may see finance
    paid_minor: int | None
    issued_on: date | None


class AccountJob(BaseModel):
    id: uuid.UUID
    name: str
    state: str
    shoot_start: date | None
    event_id: uuid.UUID | None
    event_name: str | None


class AccountOut(BaseModel):
    contact: ContactOut
    people: list[ContactOut]  # for a company: the people who belong to it
    leads: list[LeadOut]
    jobs: list[AccountJob]
    docs: list[AccountDoc]
    billed_minor: int | None
    paid_minor: int | None
    owed_minor: int | None
    currency: str
    timeline: list[NoteOut]


@router.get("/contacts/{contact_id}/account", response_model=AccountOut)
def account(org_id: uuid.UUID, contact_id: uuid.UUID, user: CurrentUser, db: DbSession) -> AccountOut:
    """Everything the studio has with one client (a company includes its people): jobs, events,
    documents, what has been billed, paid and is owed, and the notes. Money only for `finance.view`."""
    m = gate(db, user, org_id, "crm.view")
    c = load_contact(db, org_id, contact_id)
    people = list(
        db.scalars(select(Contact).where(Contact.org_id == org_id, Contact.company_id == c.id).order_by(Contact.name))
    )
    ids = [c.id, *[p.id for p in people]]
    leads = list(
        db.scalars(
            select(CrmLead).where(CrmLead.org_id == org_id, CrmLead.contact_id.in_(ids)).order_by(CrmLead.created_at.desc())
        )
    )
    jobs = list(
        db.scalars(
            select(Job).where(Job.org_id == org_id, Job.contact_id.in_(ids)).order_by(Job.shoot_start.desc().nulls_last())
        )
    )
    ev_names = _names(db, Event, [j.event_id for j in jobs])
    docs = list(
        db.scalars(
            select(CrmDoc)
            .where(CrmDoc.org_id == org_id, CrmDoc.contact_id.in_(ids), CrmDoc.state != "draft")
            .order_by(CrmDoc.issued_on.desc())
        )
    )
    money_ok = holds(m, "finance.view")
    visible = [d for d in docs if d.kind != "invoice" or money_ok]
    paid = crmdocs.paid_map(db, [d.id for d in visible if d.kind == "invoice"])
    billed_docs = [d for d in visible if d.kind == "invoice" and d.state == "issued"]
    conds = [CrmNote.contact_id.in_(ids)]
    if leads:
        conds.append(CrmNote.lead_id.in_([x.id for x in leads]))
    if jobs:
        conds.append(CrmNote.job_id.in_([x.id for x in jobs]))
    notes = list(
        db.scalars(select(CrmNote).where(CrmNote.org_id == org_id, or_(*conds)).order_by(CrmNote.created_at.desc()).limit(60))
    )
    billed = sum(d.total_minor for d in billed_docs) if money_ok else None
    got = sum(paid.get(d.id, 0) for d in billed_docs) if money_ok else None
    out_docs = [
        AccountDoc(
            id=d.id,
            kind=d.kind,
            number=d.number,
            title=d.title,
            state=d.state,
            status=crmdocs.invoice_status(d, paid.get(d.id, 0)) if d.kind == "invoice" else None,
            decision=d.decision,
            total_minor=d.total_minor if money_ok else None,
            paid_minor=paid.get(d.id, 0) if (d.kind == "invoice" and money_ok) else None,
            issued_on=d.issued_on,
        )
        for d in visible
    ]
    names = _company_names(db, [c, *people])
    who = _who(db, notes)
    return AccountOut(
        contact=contact_out(c, names),
        people=[contact_out(p, names) for p in people],
        leads=leads_out(db, leads),
        jobs=[
            AccountJob(
                id=j.id,
                name=j.name,
                state=j.state,
                shoot_start=j.shoot_start,
                event_id=j.event_id,
                event_name=ev_names.get(j.event_id),
            )
            for j in jobs
        ],
        docs=out_docs,
        billed_minor=billed,
        paid_minor=got,
        owed_minor=(billed - got) if (billed is not None and got is not None) else None,
        currency=settings_of(db, org_id).currency,
        timeline=[note_out(n, who) for n in notes],
    )
