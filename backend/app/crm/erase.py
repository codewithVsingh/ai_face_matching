"""Erasing a client's personal details.

What goes: the contact's e-mail, phone, address, tax id and notes; the name (replaced by a neutral
label); the details copied onto their enquiries; every note about them, their enquiries and their
jobs; their appointments; their draft documents; the names and notes of their jobs; and the client
name, e-mail and phone copied onto the events of their jobs.

What stays: issued quotations, contracts and invoices and the payments against them, exactly as
they were issued (the studio's accounting records); the jobs themselves (dates, venue, team) under a
neutral name; and the events, whose names the studio typed itself and which this does not rewrite."""

from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from app.models import Appointment, Contact, CrmDoc, CrmLead, CrmNote, Event, Job

ERASED_NAME = "Erased contact"


def erase_contact(db: Session, c: Contact) -> dict[str, int]:
    now = datetime.now(UTC)
    # a company's people are separate contacts: they are not erased with it, only detached
    db.execute(update(Contact).where(Contact.company_id == c.id, Contact.org_id == c.org_id).values(company_id=None))
    lead_ids = list(db.scalars(select(CrmLead.id).where(CrmLead.contact_id == c.id, CrmLead.org_id == c.org_id)))
    job_ids = list(db.scalars(select(Job.id).where(Job.contact_id == c.id, Job.org_id == c.org_id)))
    event_ids = [e for e in db.scalars(select(Job.event_id).where(Job.contact_id == c.id, Job.org_id == c.org_id)) if e]
    notes = db.execute(
        delete(CrmNote).where(
            CrmNote.org_id == c.org_id,
            (CrmNote.contact_id == c.id)
            | (CrmNote.lead_id.in_(lead_ids) if lead_ids else False)
            | (CrmNote.job_id.in_(job_ids) if job_ids else False),
        )
    ).rowcount
    appts = db.execute(
        delete(Appointment).where(
            Appointment.org_id == c.org_id,
            (Appointment.contact_id == c.id)
            | (Appointment.lead_id.in_(lead_ids) if lead_ids else False)
            | (Appointment.job_id.in_(job_ids) if job_ids else False),
        )
    ).rowcount
    drafts = db.execute(
        delete(CrmDoc).where(CrmDoc.org_id == c.org_id, CrmDoc.contact_id == c.id, CrmDoc.state == "draft")
    ).rowcount
    if job_ids:
        db.execute(update(Job).where(Job.id.in_(job_ids)).values(name="Job of an erased contact", notes=None))
    if lead_ids:
        db.execute(
            update(CrmLead)
            .where(CrmLead.id.in_(lead_ids))
            .values(name=ERASED_NAME, email=None, phone=None, message=None, location=None, source_detail=None)
        )
    if event_ids:
        db.execute(
            update(Event)
            .where(Event.id.in_(event_ids))
            .values(client_name=None, client_email=None, client_phone=None)
        )
    c.name = ERASED_NAME
    c.email = c.phone = c.address = c.tax_id = c.notes = None
    c.erased_at = now
    c.archived_at = c.archived_at or now
    return {
        "notes": notes,
        "leads": len(lead_ids),
        "events": len(event_ids),
        "appointments": appts,
        "drafts": drafts,
    }
