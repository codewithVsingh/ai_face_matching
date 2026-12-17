"""Phase 19: the CRM dashboard and reports. Sales and operations reports need `crm.view`; anything about
money needs `finance.view`. CSV files are built when asked and never stored."""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime, timedelta
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Query, Response
from pydantic import BaseModel
from sqlalchemy import func, select

from app.api.crm_core import FollowUpOut, LeadOut, leads_out, list_follow_ups
from app.api.crm_ops import CalItem, _calendar
from app.crm import docs as crmdocs
from app.crm import reports
from app.crm.common import gate, holds, invalid, log, not_found, settings_of
from app.deps import CurrentUser, DbSession
from app.models import CrmDoc, CrmLead, CrmNote, Job, Payment
from app.ratelimit import enforce

router = APIRouter(prefix="/api/workspaces/{org_id}/crm", tags=["crm"])


class Tiles(BaseModel):
    open_leads: int
    new_leads_30d: int
    follow_ups_due: int
    booked_jobs: int
    upcoming_jobs_30d: int
    # money: None unless the caller holds `finance.view`
    revenue_month_minor: int | None = None
    invoiced_month_minor: int | None = None
    outstanding_minor: int | None = None
    overdue_minor: int | None = None
    overdue_count: int | None = None


class DashboardOut(BaseModel):
    currency: str
    tiles: Tiles
    next_14_days: list[CalItem]
    follow_ups: list[FollowUpOut]
    recent_leads: list[LeadOut]


@router.get("/dashboard", response_model=DashboardOut)
def dashboard(org_id: uuid.UUID, user: CurrentUser, db: DbSession) -> DashboardOut:
    m = gate(db, user, org_id, "crm.view")
    now = datetime.now(UTC)
    today = now.date()
    open_stages = ("new", "contacted", "quoted")
    cnt = lambda *w: db.scalar(select(func.count()).select_from(w[0]).where(*w[1:])) or 0
    tiles = Tiles(
        open_leads=cnt(CrmLead, CrmLead.org_id == org_id, CrmLead.stage.in_(open_stages)),
        new_leads_30d=cnt(CrmLead, CrmLead.org_id == org_id, CrmLead.created_at >= now - timedelta(days=30)),
        follow_ups_due=cnt(CrmNote, CrmNote.org_id == org_id, CrmNote.kind == "follow_up", CrmNote.done_at.is_(None), CrmNote.due_at <= now),
        booked_jobs=cnt(Job, Job.org_id == org_id, Job.state == "booked"),
        upcoming_jobs_30d=cnt(Job, Job.org_id == org_id, Job.state == "booked", Job.shoot_start.between(today, today + timedelta(days=30))),
    )
    finance_ok = holds(m, "finance.view")
    if finance_ok:
        first = today.replace(day=1)
        got = db.scalar(select(func.coalesce(func.sum(Payment.amount_minor), 0)).where(Payment.org_id == org_id, Payment.received_on >= first)) or 0
        billed = db.scalar(
            select(func.coalesce(func.sum(CrmDoc.total_minor), 0)).where(
                CrmDoc.org_id == org_id, CrmDoc.kind == "invoice", CrmDoc.state == "issued", CrmDoc.issued_on >= first
            )
        ) or 0
        invs = list(db.scalars(select(CrmDoc).where(CrmDoc.org_id == org_id, CrmDoc.kind == "invoice", CrmDoc.state == "issued")))
        paid = crmdocs.paid_map(db, [d.id for d in invs])
        outstanding = overdue = n_overdue = 0
        for d in invs:
            bal = d.total_minor - paid.get(d.id, 0)
            if bal > 0:
                outstanding += bal
                if d.due_on and today > d.due_on:
                    overdue += bal
                    n_overdue += 1
        tiles.revenue_month_minor, tiles.invoiced_month_minor = int(got), int(billed)
        tiles.outstanding_minor, tiles.overdue_minor, tiles.overdue_count = outstanding, overdue, n_overdue
    recent = list(db.scalars(select(CrmLead).where(CrmLead.org_id == org_id).order_by(CrmLead.created_at.desc()).limit(5)))
    return DashboardOut(
        currency=settings_of(db, org_id).currency,
        tiles=tiles,
        next_14_days=_calendar(db, org_id, today, today + timedelta(days=14), finance=finance_ok)[:20],
        follow_ups=list_follow_ups(org_id, user, db, due_within_days=7)[:6],
        recent_leads=leads_out(db, recent),
    )


Group = Literal["sales", "finance", "operations"]


def _build(db, org_id, m, group: str, a: date | None, b: date | None) -> reports.ReportOut:
    if group == "finance" and not holds(m, "finance.view"):
        raise HTTPException(403, "Your role does not allow this.")
    today = datetime.now(UTC).date()
    if group == "operations" and b is None:
        b = today + timedelta(days=60)  # workload looks ahead as well as back
    try:
        d0, d1 = reports.clamp_range(a, b, today)
    except ValueError as e:
        raise invalid(str(e)) from None
    if group == "sales":
        sections = reports.sales(db, org_id, d0, d1)
    elif group == "finance":
        sections = reports.finance(db, org_id, d0, d1, today)
    else:
        sections = reports.operations(db, org_id, d0, d1, fees=holds(m, "finance.view"))
    return reports.ReportOut(currency=settings_of(db, org_id).currency, frm=d0, to=d1, sections=sections)


@router.get("/reports/{group}", response_model=reports.ReportOut)
def report(
    org_id: uuid.UUID,
    group: Group,
    user: CurrentUser,
    db: DbSession,
    frm: Annotated[date | None, Query(alias="from")] = None,
    to: date | None = None,
) -> reports.ReportOut:
    m = gate(db, user, org_id, "crm.view")
    out = _build(db, org_id, m, group, frm, to)
    db.commit()
    return out


@router.get("/reports/{group}/{section}.csv")
def report_csv(
    org_id: uuid.UUID,
    group: Group,
    section: str,
    user: CurrentUser,
    db: DbSession,
    frm: Annotated[date | None, Query(alias="from")] = None,
    to: date | None = None,
) -> Response:
    m = gate(db, user, org_id, "crm.view")
    enforce(db, "crm.export", str(user.id))
    out = _build(db, org_id, m, group, frm, to)
    sec = next((s for s in out.sections if s.key == section), None)
    if sec is None:
        raise not_found("Report")
    log(db, user, org_id, "crm.report_export", "organization", org_id, group=group, section=section, rows=len(sec.rows))
    db.commit()
    return Response(
        reports.section_csv(sec, out.currency),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{group}-{section}.csv"'},
    )
