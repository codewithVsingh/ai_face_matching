from __future__ import annotations

import uuid

from sqlalchemy.orm import Session

from app.models import AuditEvent

# Keys that must never be written to the audit log.
_FORBIDDEN_META = {"password", "token", "selfie", "embedding", "url", "cookie"}


def audit(
    db: Session,
    action: str,
    *,
    org_id: uuid.UUID | None = None,
    event_id: uuid.UUID | None = None,
    actor: uuid.UUID | None = None,
    object_type: str | None = None,
    object_id: object | None = None,
    decision: str = "allow",
    **meta: object,
) -> None:
    bad = _FORBIDDEN_META & {k.lower() for k in meta}
    if bad:
        raise ValueError(f"refusing to audit sensitive fields: {sorted(bad)}")
    db.add(
        AuditEvent(
            org_id=org_id,
            event_id=event_id,
            actor_user_id=actor,
            action=action,
            object_type=object_type,
            object_id=str(object_id) if object_id is not None else None,
            decision=decision,
            meta=meta,
        )
    )
