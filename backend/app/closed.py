"""Is a workspace closed to the public? (22.2) True once an owner has asked for it to be deleted, and
after it has been. Every page that needs no sign-in asks this: guest galleries, invitations, reports,
client documents, the enquiry form and the portfolio."""

from __future__ import annotations

import uuid

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.models import Organization


def workspace_closed(db: Session, org_id: uuid.UUID) -> bool:
    return (
        db.scalar(
            select(Organization.id).where(
                Organization.id == org_id,
                or_(Organization.deletion_due_at.is_not(None), Organization.deleted_at.is_not(None)),
            )
        )
        is not None
    )
