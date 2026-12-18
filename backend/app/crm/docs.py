"""Quotations, contracts and invoices: numbering, freezing at issue, derived invoice state and the
client's private link.

* A draft can be edited and deleted. **Issuing** assigns the next number under a lock on the
  workspace's settings row (so numbers are gap-free and unique), resolves the `{{variables}}` in the
  text once, copies the client's details and the payment instructions into the document and hashes
  the result. After that nothing about the document can change: void it and issue a new one.
* An invoice's paid / part paid / overdue state is **derived** from its payments and due date.
* The client's link is `<id>.<HMAC>` derived from the server key and the document's `link_version`
  (never stored); "Replace link" raises the version and the old link answers the same 404 as a link
  that never existed."""

from __future__ import annotations

import hashlib
import json
import re
import uuid
from datetime import UTC, date, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import linkpass, mailtokens
from app.closed import workspace_closed
from app.crm import money
from app.crm.common import conflict, invalid, settings_of
from app.models import Contact, CrmDoc, Job, Organization, Payment

PREFIX = {"quote": "quote_prefix", "contract": "contract_prefix", "invoice": "invoice_prefix"}
COUNTER = {"quote": "next_quote", "contract": "next_contract", "invoice": "next_invoice"}

VARIABLES: dict[str, str] = {
    "client_name": "The client's name",
    "client_email": "The client's e-mail address",
    "client_phone": "The client's phone number",
    "client_address": "The client's address",
    "studio_name": "Your studio's name",
    "job_name": "The job's name",
    "event_date": "The first shoot date of the job",
    "venue": "The job's venue",
    "doc_number": "This document's number",
    "issue_date": "The date the document is issued",
    "due_date": "The due date (invoice) or valid-until date (quotation)",
    "total": "The total with the currency, e.g. INR 1,234.50",
    "today": "Today's date",
}
_VAR = re.compile(r"\{\{\s*([A-Za-z_]+)\s*\}\}")


def unknown_variables(text: str) -> list[str]:
    return sorted({m for m in _VAR.findall(text or "") if m not in VARIABLES})


def check_text(text: str) -> None:
    bad = unknown_variables(text)
    if bad:
        raise invalid("Unknown variable: " + ", ".join("{{" + b + "}}" for b in bad))


def _fmt_date(d: date | None) -> str:
    return d.strftime("%d %b %Y") if d else ""


def _resolve(text: str, values: dict[str, str]) -> str:
    return _VAR.sub(lambda m: values.get(m.group(1), ""), text or "")


def today() -> date:
    return datetime.now(UTC).date()


# ---- issue / void --------------------------------------------------------------------------------
def next_number(db: Session, org_id: uuid.UUID, kind: str) -> str:
    s = settings_of(db, org_id, lock=True)
    n = getattr(s, COUNTER[kind])
    setattr(s, COUNTER[kind], n + 1)
    return f"{getattr(s, PREFIX[kind])}{n:04d}"


def issue(db: Session, doc: CrmDoc) -> None:
    """Freeze a draft. The caller has checked the permission and commits."""
    if doc.state != "draft":
        raise conflict("Only a draft can be issued")
    if doc.kind == "contract" and not doc.lines:
        totals = money.Totals([], 0, 0, 0)  # an agreement may carry no prices
    else:
        try:
            totals = money.compute(list(doc.lines))
        except money.BadLines as e:
            raise invalid(str(e)) from None
    contact = db.scalar(select(Contact).where(Contact.id == doc.contact_id, Contact.org_id == doc.org_id))
    if contact is None or contact.erased_at is not None:
        raise conflict("This client's details were erased; choose another contact")
    s = settings_of(db, doc.org_id, lock=True)
    org = db.get(Organization, doc.org_id)
    job = db.scalar(select(Job).where(Job.id == doc.job_id, Job.org_id == doc.org_id)) if doc.job_id else None
    now_day = today()
    due = doc.due_on
    if doc.kind == "invoice" and due is None:
        due = now_day + timedelta(days=s.payment_terms_days)
    if doc.kind == "quote" and due is None:
        due = now_day + timedelta(days=s.quote_valid_days)
    if doc.kind == "contract":
        due = None
    if due is not None and due < now_day:
        raise invalid("The due date is in the past")
    number = next_number(db, doc.org_id, doc.kind)
    values = {
        "client_name": contact.name,
        "client_email": contact.email or "",
        "client_phone": contact.phone or "",
        "client_address": (contact.address or "").replace("\n", ", "),
        "studio_name": org.name if org else "",
        "job_name": job.name if job else "",
        "event_date": _fmt_date(job.shoot_start) if job else "",
        "venue": (job.venue or "") if job else "",
        "doc_number": number,
        "issue_date": _fmt_date(now_day),
        "due_date": _fmt_date(due),
        "total": money.format_amount(totals.total_minor, doc.currency),
        "today": _fmt_date(now_day),
    }
    doc.body = _resolve(doc.body, values)
    doc.title = _resolve(doc.title, values)[:160] or doc.title
    doc.lines = [x.as_json() for x in totals.lines]
    doc.subtotal_minor, doc.tax_minor, doc.total_minor = (
        totals.subtotal_minor,
        totals.tax_minor,
        totals.total_minor,
    )
    doc.client_snapshot = {
        "name": contact.name,
        "email": contact.email,
        "phone": contact.phone,
        "address": contact.address,
        "tax_id": contact.tax_id,
    }
    doc.payment_instructions = s.payment_instructions if doc.kind == "invoice" else ""
    doc.number, doc.state, doc.issued_on, doc.due_on = number, "issued", now_day, due
    doc.text_sha256 = fingerprint(doc)
    doc.updated_at = datetime.now(UTC)


def fingerprint(doc: CrmDoc) -> str:
    """SHA-256 of what a client sees (and so of what an 'agreed' typed name refers to)."""
    canonical = json.dumps(
        {
            "kind": doc.kind,
            "number": doc.number,
            "title": doc.title,
            "body": doc.body,
            "lines": doc.lines,
            "total": doc.total_minor,
            "currency": doc.currency,
            "client": doc.client_snapshot,
            "issued_on": doc.issued_on.isoformat() if doc.issued_on else None,
            "due_on": doc.due_on.isoformat() if doc.due_on else None,
        },
        sort_keys=True,
        ensure_ascii=False,
    )
    return hashlib.sha256(canonical.encode()).hexdigest()


# ---- payments -----------------------------------------------------------------------------------
def paid_of(db: Session, invoice_id: uuid.UUID) -> int:
    return int(
        db.scalar(select(func.coalesce(func.sum(Payment.amount_minor), 0)).where(Payment.invoice_id == invoice_id))
        or 0
    )


def paid_map(db: Session, invoice_ids: list[uuid.UUID]) -> dict[uuid.UUID, int]:
    if not invoice_ids:
        return {}
    return {
        i: int(v)
        for i, v in db.execute(
            select(Payment.invoice_id, func.sum(Payment.amount_minor))
            .where(Payment.invoice_id.in_(invoice_ids))
            .group_by(Payment.invoice_id)
        )
    }


def invoice_status(doc: CrmDoc, paid: int, on: date | None = None) -> str:
    """draft | void | unpaid | part_paid | paid | overdue (overdue = unpaid or part paid past the due date)."""
    if doc.state == "draft":
        return "draft"
    if doc.state == "void":
        return "void"
    balance = doc.total_minor - paid
    if balance <= 0 and doc.total_minor > 0:
        return "paid"
    if doc.total_minor == 0:
        return "paid"
    late = doc.due_on is not None and (on or today()) > doc.due_on
    if late:
        return "overdue"
    return "part_paid" if paid > 0 else "unpaid"


# ---- the client's link ----------------------------------------------------------------------------
def link_token(doc: CrmDoc) -> str:
    return mailtokens.sign("doc", doc.id, str(doc.link_version))


def doc_for_link(db: Session, token: str) -> CrmDoc | None:
    """The live document a link opens (password not checked), or None for anything unknown, forged,
    replaced, void or past its end date: all the same answer, so nothing can be told apart."""
    doc_id = mailtokens.peek(token)
    if doc_id is None:
        return None
    doc = db.get(CrmDoc, doc_id)
    if doc is None or doc.state != "issued":
        return None
    if mailtokens.verify("doc", token, str(doc.link_version)) != doc.id:
        return None
    if doc.link_expires_at is not None and datetime.now(UTC) >= doc.link_expires_at:
        return None
    return None if workspace_closed(db, doc.org_id) else doc


def doc_for_token(db: Session, token: str, pass_value: str | None = None) -> CrmDoc | None:
    """`doc_for_link`, and when the studio set a password also the short-lived pass from `/unlock`."""
    doc = doc_for_link(db, token)
    if doc is not None and not pass_ok(doc, pass_value):
        return None
    return doc


# ---- the optional password on a link -----------------------------------------------------------------
def make_pass(doc: CrmDoc, *, now: float | None = None) -> str:
    return linkpass.make("doc", doc.id, doc.link_version, doc.link_password_hash, now=now)


def pass_ok(doc: CrmDoc, value: str | None, *, now: float | None = None) -> bool:
    """No password = open. Changing or clearing the password, or replacing the link, ends every pass."""
    return linkpass.ok("doc", doc.id, doc.link_version, doc.link_password_hash, value, now=now)


def enquiry_token(org_id: uuid.UUID, version: int) -> str:
    return mailtokens.sign("enquiry", org_id, str(version))
