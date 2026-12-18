"""Phase 19: quotations, contracts and invoices, the packages and templates behind them, and the money
recorded against them (payments, refunds, expenses). Everything is the studio's own act: a document
is shared by copying the client's link or, when asked, sent to the client (22.3). No payment is ever
taken online."""

from __future__ import annotations

import csv
import io
import uuid
from datetime import UTC, date, datetime, time
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, File, HTTPException, Query, Response, UploadFile, status
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import func, or_, select

from app import mailer, mailtext, outbox
from app.crm import docs as crmdocs
from app.crm import money
from app.crm import pdf as crmpdf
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
from app.deps import CurrentUser, DbSession
from app.models import (
    Contact,
    CrmDoc,
    CrmLead,
    CrmPackage,
    CrmTemplate,
    Expense,
    ExpenseReceipt,
    Job,
    Organization,
    Payment,
)
from app.proofing_export import neutralise
from app.ratelimit import enforce
from app.security import hash_password

router = APIRouter(prefix="/api/workspaces/{org_id}/crm", tags=["crm"], dependencies=[Depends(plan_writes)])

DocKind = Literal["quote", "contract", "invoice"]
WRITE = {"quote": "crm.manage", "contract": "crm.manage", "invoice": "finance.manage"}
READ = {"quote": "crm.view", "contract": "crm.view", "invoice": "finance.view"}
TEMPLATE_FOR = {"quote": "quote_terms", "contract": "contract", "invoice": "invoice_terms"}


def _forbidden() -> HTTPException:
    return HTTPException(status.HTTP_403_FORBIDDEN, "Your role does not allow this.")


# =========================================================================================
# line shapes
# =========================================================================================
class LineIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    description: str = Field(min_length=1, max_length=400)
    qty_x100: int = Field(default=100, ge=1, le=10**7)  # 100 = one
    unit_minor: int = Field(ge=-(10**12), le=10**12)
    discount_bp: int = Field(default=0, ge=0, le=10000)
    tax_bp: int | None = Field(default=None, ge=0, le=10000)  # None = the workspace default


def _lines(db, org_id, lines: list[LineIn]) -> list[dict]:
    default = settings_of(db, org_id).default_tax_bp
    raw = [
        {**x.model_dump(), "tax_bp": default if x.tax_bp is None else x.tax_bp}
        for x in lines
    ]
    try:
        return [ln.as_json() for ln in money.compute(raw).lines]
    except money.BadLines as e:
        raise invalid(str(e)) from None


# =========================================================================================
# packages and templates
# =========================================================================================
class PackageIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=240)
    description: str | None = Field(default=None, max_length=1000)
    lines: list[LineIn] = Field(min_length=1, max_length=money.MAX_CRM_LINES)

    @field_validator("name")
    @classmethod
    def _name(cls, v: str) -> str:
        v = line(v, 120)
        if not v:
            raise ValueError("Give it a name")
        return v


class PackageOut(BaseModel):
    id: uuid.UUID
    name: str
    description: str | None
    lines: list[dict]
    total_minor: int


def _pkg_out(p: CrmPackage) -> PackageOut:
    return PackageOut(
        id=p.id, name=p.name, description=p.description, lines=list(p.lines),
        total_minor=sum(x["net_minor"] + x["tax_minor"] for x in p.lines),
    )


@router.get("/packages", response_model=list[PackageOut])
def list_packages(org_id: uuid.UUID, user: CurrentUser, db: DbSession) -> list[PackageOut]:
    gate(db, user, org_id, "crm.view")
    return [_pkg_out(p) for p in db.scalars(select(CrmPackage).where(CrmPackage.org_id == org_id).order_by(func.lower(CrmPackage.name)))]


@router.post("/packages", response_model=PackageOut, status_code=status.HTTP_201_CREATED)
def create_package(org_id: uuid.UUID, body: PackageIn, user: CurrentUser, db: DbSession) -> PackageOut:
    gate(db, user, org_id, "crm.manage")
    p = CrmPackage(org_id=org_id, name=body.name, description=opt_block(body.description, 1000), lines=_lines(db, org_id, body.lines))
    db.add(p)
    db.flush()
    log(db, user, org_id, "crm.package_create", "crm_package", p.id)
    out = _pkg_out(p)
    db.commit()
    return out


def _load_pkg(db, org_id, pkg_id) -> CrmPackage:
    p = db.scalar(select(CrmPackage).where(CrmPackage.id == pkg_id, CrmPackage.org_id == org_id))
    if p is None:
        raise not_found("Package")
    return p


@router.put("/packages/{pkg_id}", response_model=PackageOut)
def update_package(org_id: uuid.UUID, pkg_id: uuid.UUID, body: PackageIn, user: CurrentUser, db: DbSession) -> PackageOut:
    gate(db, user, org_id, "crm.manage")
    p = _load_pkg(db, org_id, pkg_id)
    p.name, p.description, p.lines = body.name, opt_block(body.description, 1000), _lines(db, org_id, body.lines)
    log(db, user, org_id, "crm.package_update", "crm_package", p.id)
    out = _pkg_out(p)
    db.commit()
    return out


@router.delete("/packages/{pkg_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_package(org_id: uuid.UUID, pkg_id: uuid.UUID, user: CurrentUser, db: DbSession) -> None:
    gate(db, user, org_id, "crm.manage")
    p = _load_pkg(db, org_id, pkg_id)
    db.delete(p)
    log(db, user, org_id, "crm.package_delete", "crm_package", pkg_id)
    db.commit()


TemplateKind = Literal["contract", "quote_terms", "invoice_terms", "enquiry_reply"]


class TemplateIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: TemplateKind
    name: str = Field(min_length=1, max_length=240)
    body: str = Field(min_length=1, max_length=8000)

    @field_validator("name")
    @classmethod
    def _name(cls, v: str) -> str:
        v = line(v, 120)
        if not v:
            raise ValueError("Give it a name")
        return v

    @field_validator("body")
    @classmethod
    def _body(cls, v: str) -> str:
        v = block(v, 8000)
        if not v:
            raise ValueError("Write the text")
        crmdocs.check_text(v)
        return v


class TemplateOut(BaseModel):
    id: uuid.UUID
    kind: str
    name: str
    body: str
    updated_at: datetime


def _tpl_out(t: CrmTemplate) -> TemplateOut:
    return TemplateOut(id=t.id, kind=t.kind, name=t.name, body=t.body, updated_at=t.updated_at)


@router.get("/template-variables")
def template_variables(org_id: uuid.UUID, user: CurrentUser, db: DbSession) -> dict[str, str]:
    gate(db, user, org_id, "crm.view")
    return crmdocs.VARIABLES


@router.get("/templates", response_model=list[TemplateOut])
def list_templates(org_id: uuid.UUID, user: CurrentUser, db: DbSession, kind: TemplateKind | None = None) -> list[TemplateOut]:
    gate(db, user, org_id, "crm.view")
    stmt = select(CrmTemplate).where(CrmTemplate.org_id == org_id)
    if kind:
        stmt = stmt.where(CrmTemplate.kind == kind)
    return [_tpl_out(t) for t in db.scalars(stmt.order_by(CrmTemplate.kind, func.lower(CrmTemplate.name)))]


@router.post("/templates", response_model=TemplateOut, status_code=status.HTTP_201_CREATED)
def create_template(org_id: uuid.UUID, body: TemplateIn, user: CurrentUser, db: DbSession) -> TemplateOut:
    gate(db, user, org_id, "crm.manage")
    t = CrmTemplate(org_id=org_id, kind=body.kind, name=body.name, body=body.body)
    db.add(t)
    db.flush()
    log(db, user, org_id, "crm.template_create", "crm_template", t.id, kind=t.kind)
    out = _tpl_out(t)
    db.commit()
    return out


def _load_tpl(db, org_id, tpl_id) -> CrmTemplate:
    t = db.scalar(select(CrmTemplate).where(CrmTemplate.id == tpl_id, CrmTemplate.org_id == org_id))
    if t is None:
        raise not_found("Template")
    return t


@router.put("/templates/{tpl_id}", response_model=TemplateOut)
def update_template(org_id: uuid.UUID, tpl_id: uuid.UUID, body: TemplateIn, user: CurrentUser, db: DbSession) -> TemplateOut:
    gate(db, user, org_id, "crm.manage")
    t = _load_tpl(db, org_id, tpl_id)
    t.kind, t.name, t.body, t.updated_at = body.kind, body.name, body.body, datetime.now(UTC)
    log(db, user, org_id, "crm.template_update", "crm_template", t.id)
    out = _tpl_out(t)
    db.commit()
    return out


@router.delete("/templates/{tpl_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_template(org_id: uuid.UUID, tpl_id: uuid.UUID, user: CurrentUser, db: DbSession) -> None:
    gate(db, user, org_id, "crm.manage")
    t = _load_tpl(db, org_id, tpl_id)
    db.delete(t)
    log(db, user, org_id, "crm.template_delete", "crm_template", tpl_id)
    db.commit()


# =========================================================================================
# documents
# =========================================================================================
class DocIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: DocKind
    contact_id: uuid.UUID
    job_id: uuid.UUID | None = None
    lead_id: uuid.UUID | None = None
    title: str = Field(min_length=1, max_length=320)
    lines: list[LineIn] | None = Field(default=None, max_length=money.MAX_CRM_LINES)
    body: str | None = Field(default=None, max_length=8000)
    package_id: uuid.UUID | None = None
    template_id: uuid.UUID | None = None
    due_on: date | None = None

    @field_validator("title")
    @classmethod
    def _title(cls, v: str) -> str:
        v = line(v, 160)
        if not v:
            raise ValueError("Give it a title")
        return v


class DocPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: str | None = Field(default=None, min_length=1, max_length=320)
    contact_id: uuid.UUID | None = None
    job_id: uuid.UUID | None = None
    lead_id: uuid.UUID | None = None
    lines: list[LineIn] | None = Field(default=None, max_length=money.MAX_CRM_LINES)
    body: str | None = Field(default=None, max_length=8000)
    due_on: date | None = None

    @field_validator("title")
    @classmethod
    def _title(cls, v: str | None) -> str | None:
        if v is None:
            return v
        v = line(v, 160)
        if not v:
            raise ValueError("Give it a title")
        return v


class DocOut(BaseModel):
    id: uuid.UUID
    kind: str
    state: str
    status: str | None  # invoices: draft | unpaid | part_paid | paid | overdue | void
    number: str | None
    title: str
    contact_id: uuid.UUID
    contact_name: str
    job_id: uuid.UUID | None
    lead_id: uuid.UUID | None
    source_doc_id: uuid.UUID | None
    currency: str
    lines: list[dict]
    subtotal_minor: int
    tax_minor: int
    total_minor: int
    paid_minor: int | None
    balance_minor: int | None
    body: str
    payment_instructions: str
    issued_on: date | None
    due_on: date | None
    expired: bool
    sent_at: datetime | None
    viewed_at: datetime | None
    decision: str | None
    decided_at: datetime | None
    decided_name: str | None
    decision_note: str | None
    voided_at: datetime | None
    void_reason: str | None
    created_at: datetime
    # the client block as it was when the document was issued (name, address, tax number only)
    client: dict | None = None


def load_doc(db, org_id, doc_id, *, lock: bool = False) -> CrmDoc:
    q = select(CrmDoc).where(CrmDoc.id == doc_id, CrmDoc.org_id == org_id)
    if lock:
        q = q.with_for_update()
    d = db.scalar(q)
    if d is None:
        raise not_found("Document")
    return d


def _doc_out(db, docs: list[CrmDoc], m) -> list[DocOut]:
    if not docs:
        return []
    money_ok = holds(m, "finance.view")
    names = dict(db.execute(select(Contact.id, Contact.name).where(Contact.id.in_({d.contact_id for d in docs}))).all())
    inv_ids = [d.id for d in docs if d.kind == "invoice"]
    paid = crmdocs.paid_map(db, inv_ids)
    today = crmdocs.today()
    out = []
    for d in docs:
        inv = d.kind == "invoice"
        if inv and not money_ok:
            raise _forbidden()
        p = paid.get(d.id, 0) if inv else None
        out.append(
            DocOut(
                id=d.id, kind=d.kind, state=d.state,
                status=crmdocs.invoice_status(d, p or 0) if inv else None,
                number=d.number, title=d.title, contact_id=d.contact_id, contact_name=names.get(d.contact_id, ""),
                job_id=d.job_id, lead_id=d.lead_id, source_doc_id=d.source_doc_id, currency=d.currency,
                lines=list(d.lines), subtotal_minor=d.subtotal_minor, tax_minor=d.tax_minor, total_minor=d.total_minor,
                paid_minor=p, balance_minor=(d.total_minor - p) if inv else None,
                body=d.body, payment_instructions=d.payment_instructions, issued_on=d.issued_on, due_on=d.due_on,
                expired=bool(d.kind == "quote" and d.state == "issued" and d.decision is None and d.due_on and today > d.due_on),
                sent_at=d.sent_at, viewed_at=d.viewed_at, decision=d.decision, decided_at=d.decided_at,
                decided_name=d.decided_name, decision_note=d.decision_note, voided_at=d.voided_at,
                void_reason=d.void_reason, created_at=d.created_at,
                client=(
                    {k: (d.client_snapshot or {}).get(k) for k in ("name", "address", "tax_id")}
                    if d.state != "draft" and d.client_snapshot
                    else None
                ),
            )
        )
    return out


def _check_refs(db, org_id, contact_id, job_id, lead_id) -> None:
    if contact_id is not None:
        c = db.scalar(select(Contact).where(Contact.id == contact_id, Contact.org_id == org_id))
        if c is None:
            raise invalid("Choose a client from this workspace")
        if c.erased_at is not None:
            raise conflict("This client's details were erased")
    if job_id and not db.scalar(select(Job.id).where(Job.id == job_id, Job.org_id == org_id)):
        raise invalid("Choose a job from this workspace")
    if lead_id and not db.scalar(select(CrmLead.id).where(CrmLead.id == lead_id, CrmLead.org_id == org_id)):
        raise invalid("Choose a lead from this workspace")


@router.get("/docs", response_model=list[DocOut])
def list_docs(
    org_id: uuid.UUID,
    user: CurrentUser,
    db: DbSession,
    kind: DocKind | None = None,
    state: Literal["draft", "issued", "void"] | None = None,
    contact_id: uuid.UUID | None = None,
    job_id: uuid.UUID | None = None,
    q: Annotated[str | None, Query(max_length=100)] = None,
    limit: Annotated[int, Query(ge=1, le=500)] = 300,
) -> list[DocOut]:
    m = gate(db, user, org_id, READ[kind] if kind else "crm.view")
    stmt = select(CrmDoc).where(CrmDoc.org_id == org_id)
    if kind:
        stmt = stmt.where(CrmDoc.kind == kind)
    elif not holds(m, "finance.view"):
        stmt = stmt.where(CrmDoc.kind != "invoice")
    if state:
        stmt = stmt.where(CrmDoc.state == state)
    if contact_id:
        stmt = stmt.where(CrmDoc.contact_id == contact_id)
    if job_id:
        stmt = stmt.where(CrmDoc.job_id == job_id)
    if q:
        like = f"%{q.strip()}%"
        stmt = stmt.where(or_(CrmDoc.title.ilike(like), CrmDoc.number.ilike(like)))
    rows = list(db.scalars(stmt.order_by(CrmDoc.created_at.desc()).limit(limit)))
    return _doc_out(db, rows, m)


@router.post("/docs", response_model=DocOut, status_code=status.HTTP_201_CREATED)
def create_doc(org_id: uuid.UUID, body: DocIn, user: CurrentUser, db: DbSession) -> DocOut:
    m = gate(db, user, org_id, WRITE[body.kind])
    _check_refs(db, org_id, body.contact_id, body.job_id, body.lead_id)
    s = settings_of(db, org_id)
    lines: list[dict] = []
    if body.package_id:
        lines = list(_load_pkg(db, org_id, body.package_id).lines)
    if body.lines:
        lines = _lines(db, org_id, body.lines)
    text = block(body.body, 8000) if body.body is not None else None
    if text is None:
        if body.template_id:
            t = _load_tpl(db, org_id, body.template_id)
            if t.kind != TEMPLATE_FOR[body.kind]:
                raise invalid("That template is for another kind of document")
            text = t.body
        elif body.kind == "invoice":
            text = s.invoice_terms
        else:
            text = ""
    crmdocs.check_text(text)
    crmdocs.check_text(body.title)
    # a draft may start empty; it cannot be issued until it has lines (or, for a contract, text)
    totals =money.compute(lines) if lines else money.Totals([], 0, 0, 0)
    d = CrmDoc(
        org_id=org_id, kind=body.kind, title=body.title, contact_id=body.contact_id, job_id=body.job_id,
        lead_id=body.lead_id, currency=s.currency, lines=[x.as_json() for x in totals.lines],
        subtotal_minor=totals.subtotal_minor, tax_minor=totals.tax_minor, total_minor=totals.total_minor,
        body=text, due_on=body.due_on, created_by=user.id,
    )
    db.add(d)
    db.flush()
    log(db, user, org_id, "crm.doc_create", "crm_doc", d.id, kind=d.kind)
    out = _doc_out(db, [d], m)[0]
    db.commit()
    return out


@router.get("/docs/{doc_id}", response_model=DocOut)
def get_doc(org_id: uuid.UUID, doc_id: uuid.UUID, user: CurrentUser, db: DbSession) -> DocOut:
    m = gate(db, user, org_id, "crm.view")
    d = load_doc(db, org_id, doc_id)
    if not holds(m, READ[d.kind]):
        raise _forbidden()
    return _doc_out(db, [d], m)[0]


@router.patch("/docs/{doc_id}", response_model=DocOut)
def patch_doc(org_id: uuid.UUID, doc_id: uuid.UUID, body: DocPatch, user: CurrentUser, db: DbSession) -> DocOut:
    m = gate(db, user, org_id, "crm.view")
    d = load_doc(db, org_id, doc_id, lock=True)
    if not holds(m, WRITE[d.kind]):
        raise _forbidden()
    if d.state != "draft":
        raise conflict("An issued document cannot be changed: void it and issue a new one")
    ch = body.model_dump(exclude_unset=True)
    _check_refs(db, org_id, ch.get("contact_id"), ch.get("job_id"), ch.get("lead_id"))
    if ch.get("contact_id") is None and "contact_id" in ch:
        raise invalid("A document needs a client")
    if ch.get("title"):
        crmdocs.check_text(ch["title"])
        d.title = ch["title"]
    for k in ("contact_id", "job_id", "lead_id", "due_on"):
        if k in ch:
            setattr(d, k, ch[k])
    if "body" in ch:
        text = block(ch["body"], 8000)
        crmdocs.check_text(text)
        d.body = text
    if body.lines is not None:
        if not body.lines and d.kind == "contract":
            # an agreement may carry no prices
            d.lines, d.subtotal_minor, d.tax_minor, d.total_minor = [], 0, 0, 0
        else:
            totals_lines = _lines(db, org_id, body.lines)
            t = money.compute(totals_lines)
            d.lines = [x.as_json() for x in t.lines]
            d.subtotal_minor, d.tax_minor, d.total_minor = t.subtotal_minor, t.tax_minor, t.total_minor
    d.updated_at = datetime.now(UTC)
    log(db, user, org_id, "crm.doc_update", "crm_doc", d.id, fields=sorted(ch))
    out = _doc_out(db, [d], m)[0]
    db.commit()
    return out


@router.delete("/docs/{doc_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_doc(org_id: uuid.UUID, doc_id: uuid.UUID, user: CurrentUser, db: DbSession) -> None:
    m = gate(db, user, org_id, "crm.view")
    d = load_doc(db, org_id, doc_id, lock=True)
    if not holds(m, WRITE[d.kind]):
        raise _forbidden()
    if d.state != "draft":
        raise conflict("Only a draft can be deleted; void an issued document instead")
    db.delete(d)
    log(db, user, org_id, "crm.doc_delete", "crm_doc", doc_id)
    db.commit()


@router.post("/docs/{doc_id}/issue", response_model=DocOut)
def issue_doc(org_id: uuid.UUID, doc_id: uuid.UUID, user: CurrentUser, db: DbSession) -> DocOut:
    m = gate(db, user, org_id, "crm.view")
    d = load_doc(db, org_id, doc_id, lock=True)
    if not holds(m, WRITE[d.kind]):
        raise _forbidden()
    crmdocs.issue(db, d)
    if d.kind == "quote" and d.lead_id:
        lead = db.get(CrmLead, d.lead_id)
        if lead is not None and lead.stage in ("new", "contacted"):
            from app.api.crm_core import set_stage

            set_stage(lead, "quoted")
    log(db, user, org_id, "crm.doc_issue", "crm_doc", d.id, kind=d.kind)
    out = _doc_out(db, [d], m)[0]
    db.commit()
    return out


class VoidIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    reason: str = Field(min_length=1, max_length=200)


@router.post("/docs/{doc_id}/void", response_model=DocOut)
def void_doc(org_id: uuid.UUID, doc_id: uuid.UUID, body: VoidIn, user: CurrentUser, db: DbSession) -> DocOut:
    m = gate(db, user, org_id, "crm.view")
    d = load_doc(db, org_id, doc_id, lock=True)
    if not holds(m, WRITE[d.kind]):
        raise _forbidden()
    if d.state != "issued":
        raise conflict("Only an issued document can be voided")
    if d.kind == "invoice" and crmdocs.paid_of(db, d.id) != 0:
        raise conflict("This invoice has payments: refund them first")
    reason = line(body.reason, 200)
    if not reason:
        raise invalid("Say why")
    d.state, d.voided_at, d.void_reason = "void", datetime.now(UTC), reason
    log(db, user, org_id, "crm.doc_void", "crm_doc", d.id, kind=d.kind)
    out = _doc_out(db, [d], m)[0]
    db.commit()
    return out


class LinkOut(BaseModel):
    path: str  # the in-app path of the client's page; only staff who may manage the document see it


@router.get("/docs/{doc_id}/link", response_model=LinkOut)
def doc_link(org_id: uuid.UUID, doc_id: uuid.UUID, user: CurrentUser, db: DbSession) -> LinkOut:
    m = gate(db, user, org_id, "crm.view")
    d = load_doc(db, org_id, doc_id)
    if not holds(m, WRITE[d.kind]):
        raise _forbidden()
    if d.state != "issued":
        raise conflict("Issue the document first")
    return LinkOut(path=f"/d/{crmdocs.link_token(d)}")


@router.post("/docs/{doc_id}/replace-link", response_model=LinkOut)
def replace_doc_link(org_id: uuid.UUID, doc_id: uuid.UUID, user: CurrentUser, db: DbSession) -> LinkOut:
    m = gate(db, user, org_id, "crm.view")
    d = load_doc(db, org_id, doc_id, lock=True)
    if not holds(m, WRITE[d.kind]):
        raise _forbidden()
    if d.state != "issued":
        raise conflict("Issue the document first")
    d.link_version += 1
    log(db, user, org_id, "crm.doc_link_replace", "crm_doc", d.id)
    out = LinkOut(path=f"/d/{crmdocs.link_token(d)}")
    db.commit()
    return out


class LinkSettingsIn(BaseModel):
    """Sent whole: the password (new, or null to keep the current one) / remove it, and the end date."""

    model_config = ConfigDict(extra="forbid")
    password: str | None = Field(default=None, min_length=6, max_length=128)
    remove_password: bool = False
    expires_on: date | None = None  # the link stops working at the end of this day (UTC); null = never


class LinkSettingsOut(BaseModel):
    has_password: bool
    expires_at: datetime | None


def _link_settings(d: CrmDoc) -> LinkSettingsOut:
    return LinkSettingsOut(has_password=d.link_password_hash is not None, expires_at=d.link_expires_at)


def _load_issued_for_link(db, org_id, doc_id, m, *, lock: bool = False) -> CrmDoc:
    d = load_doc(db, org_id, doc_id, lock=lock)
    if not holds(m, WRITE[d.kind]):
        raise _forbidden()
    if d.state != "issued":
        raise conflict("Issue the document first")
    return d


@router.get("/docs/{doc_id}/link-settings", response_model=LinkSettingsOut)
def get_link_settings(org_id: uuid.UUID, doc_id: uuid.UUID, user: CurrentUser, db: DbSession) -> LinkSettingsOut:
    m = gate(db, user, org_id, "crm.view")
    return _link_settings(_load_issued_for_link(db, org_id, doc_id, m))


@router.put("/docs/{doc_id}/link-settings", response_model=LinkSettingsOut)
def put_link_settings(org_id: uuid.UUID, doc_id: uuid.UUID, body: LinkSettingsIn, user: CurrentUser, db: DbSession) -> LinkSettingsOut:
    """A password and/or an end date on the client's link. Changing or removing the password ends every
    page already opened with the old one (the pass is tied to the password)."""
    m = gate(db, user, org_id, "crm.view")
    d = _load_issued_for_link(db, org_id, doc_id, m, lock=True)
    if body.password is not None and body.remove_password:
        raise invalid("Set a password or remove it, not both")
    if body.password is not None:
        d.link_password_hash = hash_password(body.password)
    elif body.remove_password:
        d.link_password_hash = None
    if body.expires_on is None:
        d.link_expires_at = None
    else:
        if body.expires_on < crmdocs.today():
            raise invalid("The end date cannot be in the past")
        d.link_expires_at = datetime.combine(body.expires_on, time(23, 59, 59), tzinfo=UTC)
    log(db, user, org_id, "crm.doc_link_settings", "crm_doc", d.id,
        protected=d.link_password_hash is not None, expires=d.link_expires_at is not None)
    out = _link_settings(d)
    db.commit()
    return out


@router.get("/docs/{doc_id}/pdf")
def staff_pdf(org_id: uuid.UUID, doc_id: uuid.UUID, user: CurrentUser, db: DbSession) -> Response:
    """The studio's copy as a PDF (a draft too, so it can be checked before issuing)."""
    m = gate(db, user, org_id, "crm.view")
    d = load_doc(db, org_id, doc_id)
    if not holds(m, READ[d.kind]):
        raise _forbidden()
    enforce(db, "crm.export", str(user.id))
    body = crmpdf.build(db, d)
    log(db, user, org_id, "crm.doc_pdf", "crm_doc", d.id)
    db.commit()
    return Response(body, media_type="application/pdf",
                    headers={"Content-Disposition": f'attachment; filename="{crmpdf.file_name(d)}"', "Cache-Control": "no-store"})


@router.post("/docs/{doc_id}/mark-sent", response_model=DocOut)
def mark_sent(org_id: uuid.UUID, doc_id: uuid.UUID, user: CurrentUser, db: DbSession) -> DocOut:
    """The host's own note that they passed the link on (the platform sends nothing)."""
    m = gate(db, user, org_id, "crm.view")
    d = load_doc(db, org_id, doc_id)
    if not holds(m, WRITE[d.kind]):
        raise _forbidden()
    if d.state != "issued":
        raise conflict("Issue the document first")
    d.sent_at = d.sent_at or datetime.now(UTC)
    log(db, user, org_id, "crm.doc_sent", "crm_doc", d.id)
    out = _doc_out(db, [d], m)[0]
    db.commit()
    return out


class DocSendIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    channel: Literal["email", "sms", "whatsapp"]


class DocSendOut(BaseModel):
    result: str
    message: str


@router.post("/docs/{doc_id}/send", response_model=DocSendOut)
def send_doc(
    org_id: uuid.UUID, doc_id: uuid.UUID, body: DocSendIn, user: CurrentUser, db: DbSession
) -> DocSendOut:
    """Send the client the private link to this document (22.3). Marks it as sent when queued."""
    m = gate(db, user, org_id, "crm.view")
    d = load_doc(db, org_id, doc_id, lock=True)
    if not holds(m, WRITE[d.kind]):
        raise _forbidden()
    if d.state != "issued":
        raise conflict("Issue the document first")
    enforce(db, "message.send", f"user:{user.id}")
    contact = db.get(Contact, d.contact_id)
    address = (contact.email if body.channel == "email" else contact.phone) if contact else None
    if not address:
        raise conflict(
            "This client has no e-mail address." if body.channel == "email" else "This client has no phone number."
        )
    studio = db.scalar(select(Organization.name).where(Organization.id == org_id)) or "Your photographer"
    label = {"quote": "Quotation", "contract": "Contract", "invoice": "Invoice"}[d.kind]
    link = mailer.absolute_url(f"/d/{crmdocs.link_token(d)}")
    common = {"kind": "crm.document", "org_id": org_id, "min_gap_seconds": 600}
    if body.channel == "email":
        subject, text = mailtext.client_document(contact.name, studio, label, link)
        result = outbox.enqueue(db, to_email=address, subject=subject, body=text, **common)
    else:
        result = outbox.enqueue(
            db, channel=body.channel, to_phone=address, body=mailtext.client_document_short(studio, label, link),
            purpose="document", params={"name": contact.name, "studio": studio, "document": label, "link": link},
            **common,
        )
    if result == "queued":
        d.sent_at = d.sent_at or datetime.now(UTC)
        log(db, user, org_id, "crm.doc_sent", "crm_doc", d.id)
    db.commit()
    return DocSendOut(result=result, message=SEND_RESULTS.get(result, "The message was not sent."))


SEND_RESULTS = {
    "queued": "Sent for delivery.",
    "not_configured": "That way of sending is not set up on this server. Copy the link and send it yourself.",
    "invalid_address": "That address or number is not valid.",
    "too_soon": "The same document was sent a few minutes ago.",
    "suppressed": "This address asked us to stop, or could not be reached before.",
    "over_allowance": "This month's SMS and WhatsApp messages on your plan are used up.",
}


@router.post("/docs/{doc_id}/to-invoice", response_model=DocOut, status_code=status.HTTP_201_CREATED)
def quote_to_invoice(org_id: uuid.UUID, doc_id: uuid.UUID, user: CurrentUser, db: DbSession) -> DocOut:
    """A draft invoice with the lines of an accepted quotation (edit it to bill a deposit or a stage)."""
    m = gate(db, user, org_id, "finance.manage")
    q = load_doc(db, org_id, doc_id)
    if q.kind != "quote" or q.state != "issued" or q.decision != "accepted":
        raise conflict("Only an accepted quotation can be turned into an invoice")
    s = settings_of(db, org_id)
    d = CrmDoc(
        org_id=org_id, kind="invoice", title=f"Invoice: {q.title}"[:160], contact_id=q.contact_id,
        job_id=q.job_id, lead_id=q.lead_id, source_doc_id=q.id, currency=q.currency, lines=list(q.lines),
        subtotal_minor=q.subtotal_minor, tax_minor=q.tax_minor, total_minor=q.total_minor,
        body=s.invoice_terms, created_by=user.id,
    )
    db.add(d)
    db.flush()
    log(db, user, org_id, "crm.doc_create", "crm_doc", d.id, kind="invoice", from_quote=str(q.id))
    out = _doc_out(db, [d], m)[0]
    db.commit()
    return out


@router.post("/docs/{doc_id}/create-job", response_model=dict, status_code=status.HTTP_201_CREATED)
def quote_to_job(org_id: uuid.UUID, doc_id: uuid.UUID, user: CurrentUser, db: DbSession) -> dict:
    """An accepted quotation becomes a confirmed job (the lead is won, dates come from the enquiry)."""
    gate(db, user, org_id, "crm.manage")
    q = load_doc(db, org_id, doc_id, lock=True)
    if q.kind != "quote" or q.state != "issued" or q.decision != "accepted":
        raise conflict("Only an accepted quotation can become a job")
    if q.job_id:
        raise conflict("This quotation already has a job")
    lead = db.get(CrmLead, q.lead_id) if q.lead_id else None
    j = Job(
        org_id=org_id, contact_id=q.contact_id, lead_id=q.lead_id, name=q.title[:160],
        shoot_start=lead.wanted_date if lead else None, shoot_end=lead.wanted_date if lead else None,
        venue=lead.location if lead else None, created_by=user.id,
    )
    db.add(j)
    db.flush()
    q.job_id = j.id
    if lead is not None and lead.stage != "won":
        from app.api.crm_core import set_stage

        set_stage(lead, "won")
    log(db, user, org_id, "crm.job_create", "job", j.id, from_quote=str(q.id))
    db.commit()
    return {"job_id": str(j.id)}


# =========================================================================================
# payments
# =========================================================================================
Method = Literal["cash", "bank", "upi", "card", "cheque", "other"]


class PaymentIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    amount_minor: int = Field(ge=-(10**12), le=10**12)  # negative = a refund
    method: Method = "bank"
    received_on: date | None = None
    reference: str | None = Field(default=None, max_length=100)
    note: str | None = Field(default=None, max_length=300)
    allow_overpay: bool = False

    @field_validator("amount_minor")
    @classmethod
    def _nonzero(cls, v: int) -> int:
        if v == 0:
            raise ValueError("The amount cannot be zero")
        return v


class PaymentOut(BaseModel):
    id: uuid.UUID
    invoice_id: uuid.UUID
    invoice_number: str | None
    contact_name: str | None
    amount_minor: int
    method: str
    received_on: date
    reference: str | None
    note: str | None
    created_at: datetime


def _pay_out(db, rows: list[Payment]) -> list[PaymentOut]:
    if not rows:
        return []
    docs = {d.id: d for d in db.scalars(select(CrmDoc).where(CrmDoc.id.in_({r.invoice_id for r in rows})))}
    names = dict(db.execute(select(Contact.id, Contact.name).where(Contact.id.in_({d.contact_id for d in docs.values()}))).all())
    return [
        PaymentOut(
            id=r.id, invoice_id=r.invoice_id, invoice_number=docs[r.invoice_id].number,
            contact_name=names.get(docs[r.invoice_id].contact_id), amount_minor=r.amount_minor, method=r.method,
            received_on=r.received_on, reference=r.reference, note=r.note, created_at=r.created_at,
        )
        for r in rows
    ]


@router.get("/docs/{doc_id}/payments", response_model=list[PaymentOut])
def invoice_payments(org_id: uuid.UUID, doc_id: uuid.UUID, user: CurrentUser, db: DbSession) -> list[PaymentOut]:
    gate(db, user, org_id, "finance.view")
    d = load_doc(db, org_id, doc_id)
    if d.kind != "invoice":
        raise conflict("Payments belong to invoices")
    rows = list(db.scalars(select(Payment).where(Payment.invoice_id == d.id).order_by(Payment.received_on, Payment.created_at)))
    return _pay_out(db, rows)


@router.post("/docs/{doc_id}/payments", response_model=PaymentOut, status_code=status.HTTP_201_CREATED)
def record_payment(org_id: uuid.UUID, doc_id: uuid.UUID, body: PaymentIn, user: CurrentUser, db: DbSession) -> PaymentOut:
    """Record money received (or, negative, refunded) by hand. The invoice row is locked so two
    people recording at once cannot together overpay."""
    gate(db, user, org_id, "finance.manage")
    d = load_doc(db, org_id, doc_id, lock=True)
    if d.kind != "invoice":
        raise conflict("Payments belong to invoices")
    if d.state != "issued":
        raise conflict("Only an issued invoice can take payments")
    paid = crmdocs.paid_of(db, d.id)
    if body.amount_minor > 0 and not body.allow_overpay and paid + body.amount_minor > d.total_minor:
        raise conflict("That is more than the invoice still owes")
    if body.amount_minor < 0 and paid + body.amount_minor < 0:
        raise conflict("A refund cannot be more than what was paid")
    p = Payment(
        org_id=org_id, invoice_id=d.id, amount_minor=body.amount_minor, method=body.method,
        received_on=body.received_on or crmdocs.today(), reference=opt_line(body.reference, 100),
        note=opt_line(body.note, 300), recorded_by=user.id,
    )
    db.add(p)
    db.flush()
    log(db, user, org_id, "crm.payment_refund" if body.amount_minor < 0 else "crm.payment_record", "payment", p.id, invoice_id=str(d.id))
    out = _pay_out(db, [p])[0]
    db.commit()
    return out


@router.delete("/payments/{payment_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_payment(org_id: uuid.UUID, payment_id: uuid.UUID, user: CurrentUser, db: DbSession) -> None:
    """Remove an entry made by mistake (a real refund is a negative payment, not a deletion)."""
    gate(db, user, org_id, "finance.manage")
    p = db.scalar(select(Payment).where(Payment.id == payment_id, Payment.org_id == org_id))
    if p is None:
        raise not_found("Payment")
    if p.method == "online":
        raise conflict("This money went through your payment account. Refund it instead of removing the entry.")
    d = load_doc(db, org_id, p.invoice_id, lock=True)
    after = crmdocs.paid_of(db, d.id) - p.amount_minor
    if after < 0:
        raise conflict("Removing this would leave refunds larger than payments")
    db.delete(p)
    log(db, user, org_id, "crm.payment_delete", "payment", payment_id, invoice_id=str(d.id))
    db.commit()


@router.get("/payments", response_model=list[PaymentOut])
def list_payments(
    org_id: uuid.UUID,
    user: CurrentUser,
    db: DbSession,
    frm: Annotated[date | None, Query(alias="from")] = None,
    to: date | None = None,
    limit: Annotated[int, Query(ge=1, le=500)] = 300,
) -> list[PaymentOut]:
    gate(db, user, org_id, "finance.view")
    stmt = select(Payment).where(Payment.org_id == org_id)
    if frm:
        stmt = stmt.where(Payment.received_on >= frm)
    if to:
        stmt = stmt.where(Payment.received_on <= to)
    return _pay_out(db, list(db.scalars(stmt.order_by(Payment.received_on.desc(), Payment.created_at.desc()).limit(limit))))


# =========================================================================================
# expenses
# =========================================================================================
ExpCategory = Literal["travel", "equipment", "accommodation", "food", "software", "marketing", "printing", "fees", "other"]


class ExpenseIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    job_id: uuid.UUID | None = None
    vendor_id: uuid.UUID | None = None
    category: ExpCategory = "other"
    description: str = Field(min_length=1, max_length=400)
    amount_minor: int = Field(ge=0, le=10**12)
    incurred_on: date | None = None
    billable: bool = False

    @field_validator("description")
    @classmethod
    def _d(cls, v: str) -> str:
        v = line(v, 200)
        if not v:
            raise ValueError("Say what it was for")
        return v


class ExpenseOut(BaseModel):
    id: uuid.UUID
    job_id: uuid.UUID | None
    job_name: str | None
    vendor_id: uuid.UUID | None
    vendor_name: str | None
    category: str
    description: str
    amount_minor: int
    incurred_on: date
    billable: bool
    receipt_name: str | None = None


def _exp_out(db, rows: list[Expense]) -> list[ExpenseOut]:
    receipts = dict(db.execute(select(ExpenseReceipt.expense_id, ExpenseReceipt.name).where(ExpenseReceipt.expense_id.in_([r.id for r in rows]))).all()) if rows else {}
    jobs = dict(db.execute(select(Job.id, Job.name).where(Job.id.in_([r.job_id for r in rows if r.job_id]))).all()) if any(r.job_id for r in rows) else {}
    vendors = dict(db.execute(select(Contact.id, Contact.name).where(Contact.id.in_([r.vendor_id for r in rows if r.vendor_id]))).all()) if any(r.vendor_id for r in rows) else {}
    return [
        ExpenseOut(
            id=r.id, job_id=r.job_id, job_name=jobs.get(r.job_id), vendor_id=r.vendor_id,
            vendor_name=vendors.get(r.vendor_id), category=r.category, description=r.description,
            amount_minor=r.amount_minor, incurred_on=r.incurred_on, billable=r.billable,
            receipt_name=receipts.get(r.id),
        )
        for r in rows
    ]


def _check_expense_refs(db, org_id, job_id, vendor_id) -> None:
    if job_id and not db.scalar(select(Job.id).where(Job.id == job_id, Job.org_id == org_id)):
        raise invalid("Choose a job from this workspace")
    if vendor_id:
        v = db.scalar(select(Contact).where(Contact.id == vendor_id, Contact.org_id == org_id))
        if v is None or v.kind not in ("vendor", "freelancer"):
            raise invalid("Choose a vendor or freelancer from your contacts")


@router.get("/expenses", response_model=list[ExpenseOut])
def list_expenses(
    org_id: uuid.UUID,
    user: CurrentUser,
    db: DbSession,
    frm: Annotated[date | None, Query(alias="from")] = None,
    to: date | None = None,
    job_id: uuid.UUID | None = None,
    category: ExpCategory | None = None,
    limit: Annotated[int, Query(ge=1, le=500)] = 300,
) -> list[ExpenseOut]:
    gate(db, user, org_id, "finance.view")
    stmt = select(Expense).where(Expense.org_id == org_id)
    if frm:
        stmt = stmt.where(Expense.incurred_on >= frm)
    if to:
        stmt = stmt.where(Expense.incurred_on <= to)
    if job_id:
        stmt = stmt.where(Expense.job_id == job_id)
    if category:
        stmt = stmt.where(Expense.category == category)
    return _exp_out(db, list(db.scalars(stmt.order_by(Expense.incurred_on.desc(), Expense.created_at.desc()).limit(limit))))


@router.post("/expenses", response_model=ExpenseOut, status_code=status.HTTP_201_CREATED)
def create_expense(org_id: uuid.UUID, body: ExpenseIn, user: CurrentUser, db: DbSession) -> ExpenseOut:
    gate(db, user, org_id, "finance.manage")
    _check_expense_refs(db, org_id, body.job_id, body.vendor_id)
    e = Expense(
        org_id=org_id, job_id=body.job_id, vendor_id=body.vendor_id, category=body.category,
        description=body.description, amount_minor=body.amount_minor,
        incurred_on=body.incurred_on or crmdocs.today(), billable=body.billable, created_by=user.id,
    )
    db.add(e)
    db.flush()
    log(db, user, org_id, "crm.expense_create", "expense", e.id, category=e.category)
    out = _exp_out(db, [e])[0]
    db.commit()
    return out


def _load_expense(db, org_id, expense_id) -> Expense:
    e = db.scalar(select(Expense).where(Expense.id == expense_id, Expense.org_id == org_id))
    if e is None:
        raise not_found("Expense")
    return e


@router.put("/expenses/{expense_id}", response_model=ExpenseOut)
def update_expense(org_id: uuid.UUID, expense_id: uuid.UUID, body: ExpenseIn, user: CurrentUser, db: DbSession) -> ExpenseOut:
    gate(db, user, org_id, "finance.manage")
    e = _load_expense(db, org_id, expense_id)
    _check_expense_refs(db, org_id, body.job_id, body.vendor_id)
    e.job_id, e.vendor_id, e.category = body.job_id, body.vendor_id, body.category
    e.description, e.amount_minor, e.billable = body.description, body.amount_minor, body.billable
    if body.incurred_on:
        e.incurred_on = body.incurred_on
    log(db, user, org_id, "crm.expense_update", "expense", e.id)
    out = _exp_out(db, [e])[0]
    db.commit()
    return out


@router.delete("/expenses/{expense_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_expense(org_id: uuid.UUID, expense_id: uuid.UUID, user: CurrentUser, db: DbSession) -> None:
    gate(db, user, org_id, "finance.manage")
    e = _load_expense(db, org_id, expense_id)
    db.delete(e)
    log(db, user, org_id, "crm.expense_delete", "expense", expense_id)
    db.commit()


# =========================================================================================
# 22.7: receipts on expenses
# =========================================================================================
RECEIPT_MAX = 3 * 1024 * 1024
_RECEIPT_MAGIC = {
    b"\xff\xd8\xff": "image/jpeg",
    b"\x89PNG\r\n\x1a\n": "image/png",
    b"%PDF-": "application/pdf",
}


def _receipt_type(raw: bytes) -> str | None:
    for magic, kind in _RECEIPT_MAGIC.items():
        if raw.startswith(magic):
            return kind
    if raw[:4] == b"RIFF" and raw[8:12] == b"WEBP":
        return "image/webp"
    return None


@router.put("/expenses/{expense_id}/receipt", response_model=ExpenseOut)
async def put_receipt(org_id: uuid.UUID, expense_id: uuid.UUID, user: CurrentUser, db: DbSession, file: Annotated[UploadFile, File()]) -> ExpenseOut:
    """Attach (or replace) the receipt: a JPEG, PNG, WebP or PDF up to 3 MB. The type is read from the
    bytes, not from the name or the header the browser sent."""
    gate(db, user, org_id, "finance.manage")
    enforce(db, "crm.receipt", str(user.id))
    e = _load_expense(db, org_id, expense_id)
    raw = await file.read(RECEIPT_MAX + 1)
    if len(raw) > RECEIPT_MAX:
        raise HTTPException(status.HTTP_413_CONTENT_TOO_LARGE, "A receipt can be at most 3 MB.")
    kind = _receipt_type(raw)
    if kind is None:
        raise invalid("Upload a JPEG, PNG, WebP or PDF file")
    name = line(file.filename or "receipt", 120).replace("/", "-").replace("\\", "-") or "receipt"
    row = db.get(ExpenseReceipt, e.id)
    if row is None:
        db.add(ExpenseReceipt(expense_id=e.id, org_id=org_id, name=name, content_type=kind, size=len(raw), data=raw))
    else:
        row.name, row.content_type, row.size, row.data = name, kind, len(raw), raw
    db.flush()
    log(db, user, org_id, "crm.expense_receipt_set", "expense", e.id, size=len(raw))
    out = _exp_out(db, [e])[0]
    db.commit()
    return out


@router.get("/expenses/{expense_id}/receipt")
def get_receipt(org_id: uuid.UUID, expense_id: uuid.UUID, user: CurrentUser, db: DbSession) -> Response:
    gate(db, user, org_id, "finance.view")
    _load_expense(db, org_id, expense_id)
    row = db.get(ExpenseReceipt, expense_id)
    if row is None or row.org_id != org_id:
        raise not_found("Receipt")
    safe = "".join(ch if ch.isascii() and (ch.isalnum() or ch in "._- ") else "_" for ch in row.name) or "receipt"
    return Response(row.data, media_type=row.content_type, headers={
        "Content-Disposition": f'attachment; filename="{safe}"', "Cache-Control": "no-store",
        "X-Content-Type-Options": "nosniff", "Content-Security-Policy": "default-src 'none'; sandbox",
    })


@router.delete("/expenses/{expense_id}/receipt", status_code=status.HTTP_204_NO_CONTENT)
def delete_receipt(org_id: uuid.UUID, expense_id: uuid.UUID, user: CurrentUser, db: DbSession) -> None:
    gate(db, user, org_id, "finance.manage")
    _load_expense(db, org_id, expense_id)
    row = db.get(ExpenseReceipt, expense_id)
    if row is not None:
        db.delete(row)
        log(db, user, org_id, "crm.expense_receipt_delete", "expense", expense_id)
    db.commit()


# =========================================================================================
# 22.7: accounting export (one CSV an accountant can open, or import into Tally / Zoho / QuickBooks)
# =========================================================================================
@router.get("/accounting.csv")
def accounting_csv(
    org_id: uuid.UUID,
    user: CurrentUser,
    db: DbSession,
    what: Literal["invoices", "payments", "expenses"],
    frm: Annotated[date | None, Query(alias="from")] = None,
    to: date | None = None,
) -> Response:
    """Invoices (issued and void), payments and refunds, or expenses in a date range. Money is plain
    decimals in the document's own currency; text cells cannot run as spreadsheet formulas."""
    gate(db, user, org_id, "finance.view")
    enforce(db, "crm.export", str(user.id))
    if frm and to and (to - frm).days > 800:
        raise invalid("At most about two years at a time")
    out = io.StringIO(newline="")
    w = csv.writer(out, lineterminator="\r\n")
    rows = 0
    if what == "invoices":
        w.writerow(["Date", "Number", "Client", "Client tax no.", "Currency", "Subtotal", "Tax", "Total", "Paid", "Balance", "Status", "Due date"])
        q = select(CrmDoc).where(CrmDoc.org_id == org_id, CrmDoc.kind == "invoice", CrmDoc.state.in_(["issued", "void"]))
        if frm:
            q = q.where(CrmDoc.issued_on >= frm)
        if to:
            q = q.where(CrmDoc.issued_on <= to)
        docs = list(db.scalars(q.order_by(CrmDoc.issued_on, CrmDoc.number)))
        paid = crmdocs.paid_map(db, [d.id for d in docs])
        for d in docs:
            p = paid.get(d.id, 0)
            snap = d.client_snapshot or {}
            w.writerow([
                d.issued_on, neutralise(d.number), neutralise(snap.get("name")), neutralise(snap.get("tax_id")), d.currency,
                money.to_major_text(d.subtotal_minor, d.currency), money.to_major_text(d.tax_minor, d.currency),
                money.to_major_text(d.total_minor, d.currency), money.to_major_text(p, d.currency),
                money.to_major_text(d.total_minor - p, d.currency), crmdocs.invoice_status(d, p), d.due_on or "",
            ])
            rows += 1
    elif what == "payments":
        w.writerow(["Date", "Invoice", "Client", "Currency", "Amount (refund is negative)", "Method", "Reference"])
        q = (select(Payment, CrmDoc).join(CrmDoc, (CrmDoc.id == Payment.invoice_id) & (CrmDoc.org_id == Payment.org_id))
             .where(Payment.org_id == org_id))
        if frm:
            q = q.where(Payment.received_on >= frm)
        if to:
            q = q.where(Payment.received_on <= to)
        for p, d in db.execute(q.order_by(Payment.received_on, Payment.created_at)):
            w.writerow([p.received_on, neutralise(d.number), neutralise((d.client_snapshot or {}).get("name")), d.currency,
                        money.to_major_text(p.amount_minor, d.currency), p.method, neutralise(p.reference)])
            rows += 1
    else:
        w.writerow(["Date", "Category", "Description", "Vendor", "Job", "Amount", "Billable", "Receipt attached"])
        q = select(Expense).where(Expense.org_id == org_id)
        if frm:
            q = q.where(Expense.incurred_on >= frm)
        if to:
            q = q.where(Expense.incurred_on <= to)
        exps = list(db.scalars(q.order_by(Expense.incurred_on, Expense.created_at)))
        outs = _exp_out(db, exps)
        cur = settings_of(db, org_id).currency
        for o in outs:
            w.writerow([o.incurred_on, o.category, neutralise(o.description), neutralise(o.vendor_name), neutralise(o.job_name),
                        money.to_major_text(o.amount_minor, cur), "yes" if o.billable else "no", "yes" if o.receipt_name else "no"])
            rows += 1
    log(db, user, org_id, "crm.accounting_export", "organization", org_id, what=what, rows=rows)
    db.commit()
    return Response(
        b"\xef\xbb\xbf" + out.getvalue().encode("utf-8"), media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{what}.csv"', "Cache-Control": "no-store"},
    )
