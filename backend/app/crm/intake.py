"""The studio's public enquiry form: the notice text, and telling the team a new enquiry arrived."""

from __future__ import annotations

import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app import notifications, permissions
from app.models import CrmLead, CrmSettings, Membership

DEFAULT_NOTICE = (
    "{studio} will use the details you give here only to reply to your enquiry and to follow it up. "
    "They are not shared with anyone else, and you can ask the studio to delete them at any time."
)


def effective_notice(s: CrmSettings, studio_name: str) -> str:
    return (s.enquiry_notice.strip() or DEFAULT_NOTICE).replace("{studio}", studio_name)


def default_notice(studio_name: str) -> str:
    return DEFAULT_NOTICE.replace("{studio}", studio_name)


def team_for_leads(db: Session, org_id: uuid.UUID) -> list[uuid.UUID]:
    """Everyone in the workspace who may manage the CRM (owner, admins and granted photographers)."""
    rows = db.scalars(select(Membership).where(Membership.org_id == org_id)).all()
    return [m.user_id for m in rows if permissions.has_perm(m.role, m.permissions, "crm.manage")]


def notify_new_lead(db: Session, lead: CrmLead) -> None:
    notifications.notify(
        db,
        lead.org_id,
        team_for_leads(db, lead.org_id),
        "crm.lead_new",
        "New enquiry",
        body=lead.name,
        link=f"/app/crm/leads/{lead.id}",
    )
