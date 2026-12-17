"""CRM reports: plain tables computed from the CRM's own records, on request. Each report is a list of
sections (title, columns, rows); the portal draws charts from the same rows and offers the same rows as
a data table and a CSV, so a number on a chart can always be read as text. Nothing here reads guest,
face or photo data."""

from __future__ import annotations

import csv
import io
import uuid
from collections import defaultdict
from datetime import date

from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.crm import docs as crmdocs
from app.crm import money
from app.models import (
    Contact,
    CrmDoc,
    CrmLead,
    Expense,
    Job,
    JobAssignment,
    Payment,
    User,
)
from app.proofing_export import neutralise

MAX_DAYS = 800
STAGES = ("new", "contacted", "quoted", "won", "lost")


class Column(BaseModel):
    key: str
    label: str
    kind: str  # text | int | money | percent | days


class Section(BaseModel):
    key: str
    title: str
    note: str = ""
    columns: list[Column]
    rows: list[dict]


class ReportOut(BaseModel):
    currency: str
    frm: date
    to: date
    sections: list[Section]


def default_range(today: date) -> tuple[date, date]:
    first = today.replace(day=1)
    y, m = first.year, first.month - 11
    while m < 1:
        m += 12
        y -= 1
    return date(y, m, 1), today


def months_between(a: date, b: date) -> list[str]:
    out, y, m = [], a.year, a.month
    while (y, m) <= (b.year, b.month):
        out.append(f"{y:04d}-{m:02d}")
        m += 1
        if m > 12:
            m, y = 1, y + 1
    return out


def _col(key: str, label: str, kind: str = "text") -> Column:
    return Column(key=key, label=label, kind=kind)


# ---- sales ------------------------------------------------------------------------------------
def sales(db: Session, org_id: uuid.UUID, a: date, b: date) -> list[Section]:
    leads = list(db.scalars(select(CrmLead).where(CrmLead.org_id == org_id, func.date(CrmLead.created_at) >= a, func.date(CrmLead.created_at) <= b)))
    by_stage = {s: [x for x in leads if x.stage == s] for s in STAGES}
    pipeline = [
        {
            "stage": s,
            "count": len(by_stage[s]),
            "budget_minor": sum(x.budget_minor or 0 for x in by_stage[s]),
        }
        for s in STAGES
    ]
    won = [x for x in db.scalars(select(CrmLead).where(CrmLead.org_id == org_id, CrmLead.stage == "won", func.date(CrmLead.closed_at) >= a, func.date(CrmLead.closed_at) <= b))]
    lost = db.scalar(select(func.count()).select_from(CrmLead).where(CrmLead.org_id == org_id, CrmLead.stage == "lost", func.date(CrmLead.closed_at) >= a, func.date(CrmLead.closed_at) <= b)) or 0
    days = [(x.closed_at - x.created_at).total_seconds() / 86400 for x in won if x.closed_at]
    closed = len(won) + lost
    summary = [
        {
            "measure": "Enquiries received",
            "value": len(leads),
        },
        {"measure": "Won", "value": len(won)},
        {"measure": "Lost", "value": lost},
        {"measure": "Win rate (won of won + lost)", "value": round(100 * len(won) / closed) if closed else None},
        {"measure": "Average days from enquiry to win", "value": round(sum(days) / len(days), 1) if days else None},
    ]
    sources: dict[str, int] = defaultdict(int)
    for x in leads:
        sources[x.source] += 1
    return [
        Section(
            key="pipeline", title="Sales pipeline", note="Enquiries created in the period, by where they stand now.",
            columns=[_col("stage", "Stage"), _col("count", "Enquiries", "int"), _col("budget_minor", "Stated budget", "money")],
            rows=pipeline,
        ),
        Section(
            key="sales_summary", title="Conversion", note="Won and lost are counted by the day they were closed.",
            columns=[_col("measure", "Measure"), _col("value", "Value", "int")],
            rows=summary,
        ),
        Section(
            key="sources", title="Where enquiries come from",
            columns=[_col("source", "Source"), _col("count", "Enquiries", "int")],
            rows=[{"source": k.replace("_", " "), "count": v} for k, v in sorted(sources.items(), key=lambda kv: -kv[1])],
        ),
    ]


# ---- finance ----------------------------------------------------------------------------------
def finance(db: Session, org_id: uuid.UUID, a: date, b: date, today: date) -> list[Section]:
    months = months_between(a, b)
    m_pay = func.to_char(Payment.received_on, "YYYY-MM")
    m_inv = func.to_char(CrmDoc.issued_on, "YYYY-MM")
    m_exp = func.to_char(Expense.incurred_on, "YYYY-MM")
    received = dict(
        db.execute(
            select(m_pay, func.sum(Payment.amount_minor))
            .where(Payment.org_id == org_id, Payment.received_on >= a, Payment.received_on <= b)
            .group_by(m_pay)
        ).all()
    )
    invoiced = dict(
        db.execute(
            select(m_inv, func.sum(CrmDoc.total_minor))
            .where(CrmDoc.org_id == org_id, CrmDoc.kind == "invoice", CrmDoc.state == "issued", CrmDoc.issued_on >= a, CrmDoc.issued_on <= b)
            .group_by(m_inv)
        ).all()
    )
    spent = dict(
        db.execute(
            select(m_exp, func.sum(Expense.amount_minor))
            .where(Expense.org_id == org_id, Expense.incurred_on >= a, Expense.incurred_on <= b)
            .group_by(m_exp)
        ).all()
    )
    revenue = [
        {
            "month": mo,
            "invoiced_minor": int(invoiced.get(mo, 0)),
            "received_minor": int(received.get(mo, 0)),
            "expenses_minor": int(spent.get(mo, 0)),
        }
        for mo in months
    ]
    open_invoices = list(db.scalars(select(CrmDoc).where(CrmDoc.org_id == org_id, CrmDoc.kind == "invoice", CrmDoc.state == "issued")))
    paid = crmdocs.paid_map(db, [d.id for d in open_invoices])
    buckets = {"Not yet due": [0, 0], "1-30 days late": [0, 0], "31-60 days late": [0, 0], "61-90 days late": [0, 0], "Over 90 days late": [0, 0]}
    for d in open_invoices:
        balance = d.total_minor - paid.get(d.id, 0)
        if balance <= 0:
            continue
        late = (today - d.due_on).days if d.due_on else 0
        key = (
            "Not yet due" if late <= 0 else "1-30 days late" if late <= 30 else "31-60 days late" if late <= 60
            else "61-90 days late" if late <= 90 else "Over 90 days late"
        )
        buckets[key][0] += 1
        buckets[key][1] += balance
    ageing = [{"bucket": k, "count": v[0], "balance_minor": v[1]} for k, v in buckets.items()]
    cats = db.execute(
        select(Expense.category, func.count(), func.sum(Expense.amount_minor))
        .where(Expense.org_id == org_id, Expense.incurred_on >= a, Expense.incurred_on <= b)
        .group_by(Expense.category)
        .order_by(func.sum(Expense.amount_minor).desc())
    ).all()
    expenses = [{"category": c, "count": n, "amount_minor": int(t)} for c, n, t in cats]
    profit = _profit_per_job(db, org_id, a, b)
    return [
        Section(
            key="revenue", title="Money by month",
            note="Received counts payments by the day they were received (refunds reduce it). Invoiced counts issued invoices by issue date.",
            columns=[_col("month", "Month"), _col("invoiced_minor", "Invoiced", "money"), _col("received_minor", "Received", "money"), _col("expenses_minor", "Expenses", "money")],
            rows=revenue,
        ),
        Section(
            key="ageing", title="Money owed", note="Open invoices as of today, by how late they are.",
            columns=[_col("bucket", "How late"), _col("count", "Invoices", "int"), _col("balance_minor", "Still to pay", "money")],
            rows=ageing,
        ),
        Section(
            key="expenses", title="Expenses by category",
            columns=[_col("category", "Category"), _col("count", "Entries", "int"), _col("amount_minor", "Amount", "money")],
            rows=expenses,
        ),
        Section(
            key="profit", title="Profit per job",
            note="Jobs shot in the period. Received so far, less recorded expenses and freelancer or team fees.",
            columns=[_col("job", "Job"), _col("received_minor", "Received", "money"), _col("expenses_minor", "Expenses", "money"), _col("fees_minor", "Fees", "money"), _col("profit_minor", "Profit", "money")],
            rows=profit,
        ),
    ]


def _profit_per_job(db: Session, org_id: uuid.UUID, a: date, b: date) -> list[dict]:
    jobs = list(
        db.scalars(
            select(Job).where(Job.org_id == org_id, Job.state != "cancelled", Job.shoot_start >= a, Job.shoot_start <= b).order_by(Job.shoot_start)
        )
    )
    if not jobs:
        return []
    ids = [j.id for j in jobs]
    got = dict(
        db.execute(
            select(CrmDoc.job_id, func.sum(Payment.amount_minor))
            .join(Payment, Payment.invoice_id == CrmDoc.id)
            .where(CrmDoc.job_id.in_(ids))
            .group_by(CrmDoc.job_id)
        ).all()
    )
    exp = dict(db.execute(select(Expense.job_id, func.sum(Expense.amount_minor)).where(Expense.job_id.in_(ids)).group_by(Expense.job_id)).all())
    fees = dict(db.execute(select(JobAssignment.job_id, func.sum(JobAssignment.fee_minor)).where(JobAssignment.job_id.in_(ids)).group_by(JobAssignment.job_id)).all())
    out = []
    for j in jobs:
        r, e, f = int(got.get(j.id, 0)), int(exp.get(j.id, 0)), int(fees.get(j.id, 0))
        out.append({"job": j.name, "received_minor": r, "expenses_minor": e, "fees_minor": f, "profit_minor": r - e - f})
    return out


# ---- operations --------------------------------------------------------------------------------
def operations(db: Session, org_id: uuid.UUID, a: date, b: date, *, fees: bool) -> list[Section]:
    jobs = list(db.scalars(select(Job.id).where(Job.org_id == org_id, Job.state != "cancelled", Job.shoot_start >= a, Job.shoot_start <= b)))
    people: dict[str, dict] = {}
    if jobs:
        for asg in db.scalars(select(JobAssignment).where(JobAssignment.job_id.in_(jobs))):
            if asg.user_id:
                name = db.scalar(select(User.display_name).where(User.id == asg.user_id)) or "Team member"
                key = f"u:{asg.user_id}"
            else:
                name = (db.scalar(select(Contact.name).where(Contact.id == asg.contact_id)) or "Freelancer") + " (freelancer)"
                key = f"c:{asg.contact_id}"
            row = people.setdefault(key, {"person": name, "jobs": 0, "fees_minor": 0})
            row["jobs"] += 1
            row["fees_minor"] += asg.fee_minor
    rows = sorted(people.values(), key=lambda r: -r["jobs"])
    cols = [_col("person", "Person"), _col("jobs", "Jobs", "int")]
    if fees:
        cols.append(_col("fees_minor", "Fees", "money"))
    else:
        for r in rows:
            r.pop("fees_minor", None)
    state_rows = [
        {"state": s, "count": n}
        for s, n in db.execute(select(Job.state, func.count()).where(Job.org_id == org_id, Job.shoot_start >= a, Job.shoot_start <= b).group_by(Job.state)).all()
    ]
    return [
        Section(key="team", title="Jobs per person", note="Jobs shot in the period, by who was allocated.", columns=cols, rows=rows),
        Section(key="job_states", title="Jobs by state", columns=[_col("state", "State"), _col("count", "Jobs", "int")], rows=state_rows),
    ]


# ---- csv ------------------------------------------------------------------------------------------
def section_csv(section: Section, currency: str) -> bytes:
    """One section as a UTF-8 (with BOM) CSV; money as plain decimals, text made formula-safe."""
    out = io.StringIO(newline="")
    w = csv.writer(out, lineterminator="\r\n")
    w.writerow([neutralise(c.label) for c in section.columns])
    for r in section.rows:
        cells = []
        for c in section.columns:
            v = r.get(c.key)
            if v is None:
                cells.append("")
            elif c.kind == "money":
                cells.append(money.to_major_text(int(v), currency))
            elif c.kind == "text":
                cells.append(neutralise(v))
            else:
                cells.append(str(v))
        w.writerow(cells)
    return b"\xef\xbb\xbf" + out.getvalue().encode("utf-8")


def clamp_range(a: date | None, b: date | None, today: date) -> tuple[date, date]:
    d0, d1 = default_range(today)
    a, b = a or d0, b or d1
    if b < a:
        raise ValueError("The end is before the start")
    if (b - a).days > MAX_DAYS:
        raise ValueError(f"At most {MAX_DAYS} days at a time")
    return a, b

