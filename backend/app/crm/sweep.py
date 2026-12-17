"""The worker's CRM pass: tell the right people, once, that a follow-up is due or an invoice is late.
Nothing is e-mailed from here except through the ordinary notification e-mail copy (which only exists
when the server can send mail)."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app import notifications, permissions
from app.crm import docs as crmdocs
from app.crm import intake
from app.models import Contact, CrmDoc, CrmLead, CrmNote, Job, Membership


def _who_may(db: Session, org_id: uuid.UUID, perm: str) -> list[uuid.UUID]:
    rows = db.scalars(select(Membership).where(Membership.org_id == org_id)).all()
    return [m.user_id for m in rows if permissions.has_perm(m.role, m.permissions, perm)]


def sweep(db: Session, *, now: datetime | None = None) -> dict[str, int]:
    now = now or datetime.now(UTC)
    follow_ups = overdue = 0
    due = db.scalars(
        select(CrmNote).where(
            CrmNote.kind == "follow_up", CrmNote.done_at.is_(None), CrmNote.notified_at.is_(None), CrmNote.due_at <= now
        ).limit(500)
    ).all()
    for n in due:
        owner = None
        if n.lead_id:
            lead = db.get(CrmLead, n.lead_id)
            owner = lead.owner_user_id if lead else None
            name = lead.name if lead else ""
            link = f"/app/crm/leads/{n.lead_id}"
        elif n.contact_id:
            c = db.get(Contact, n.contact_id)
            name = c.name if c else ""
            link = f"/app/crm/contacts/{n.contact_id}"
        else:
            j = db.get(Job, n.job_id)
            name = j.name if j else ""
            link = f"/app/crm/jobs/{n.job_id}"
        who = [x for x in (owner, n.created_by) if x] or intake.team_for_leads(db, n.org_id)
        notifications.notify(db, n.org_id, set(who), "crm.follow_up_due", "A follow-up is due", body=name, link=link)
        n.notified_at = now
        follow_ups += 1
    today = now.date()
    late = db.scalars(
        select(CrmDoc).where(
            CrmDoc.kind == "invoice", CrmDoc.state == "issued", CrmDoc.overdue_notified_at.is_(None), CrmDoc.due_on < today
        ).limit(500)
    ).all()
    paid = crmdocs.paid_map(db, [d.id for d in late])
    for d in late:
        if d.total_minor - paid.get(d.id, 0) <= 0:
            d.overdue_notified_at = now  # settled: never remind about it
            continue
        notifications.notify(
            db, d.org_id, _who_may(db, d.org_id, "finance.manage"), "crm.invoice_overdue", "An invoice is overdue",
            body=d.number, link=f"/app/crm/docs/{d.id}",
        )
        d.overdue_notified_at = now
        overdue += 1
    db.commit()
    return {"follow_ups": follow_ups, "overdue": overdue}
