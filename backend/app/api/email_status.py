"""E-mail delivery status for a workspace's owners and admins (Phase 14). Tells the truth: when no
SMTP server is configured it says so, and the test button sends a real message through the same
outbox as everything else - the result shown is what the worker actually did."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from typing import Literal

from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel
from sqlalchemy import func, select

from app import mailer, mailtext, outbox, permissions
from app.audit import audit
from app.config import get_settings
from app.deps import CurrentUser, DbSession, load_membership
from app.models import Organization, OutboundMessage
from app.ratelimit import enforce

router = APIRouter(prefix="/api/workspaces/{org_id}/email", tags=["email"])

TEST_KIND = "system.test"


class LastSendTestOut(BaseModel):
    state: str  # queued | sending | sent | failed
    failure_code: str | None
    created_at: datetime
    finished_at: datetime | None
    to_you: bool = True  # the test always goes to the person who pressed the button


class EmailStatus(BaseModel):
    configured: bool
    problem: str | None  # why not (safe wording), None when ready
    from_address: str | None
    support_address_set: bool
    waiting: int  # queued or being sent
    sent_24h: int
    failed_24h: int
    last_test: LastSendTestOut | None


class SendTestOut(BaseModel):
    result: Literal["queued", "not_configured", "too_soon", "invalid_address", "duplicate"]


def _need(db, user, org_id: uuid.UUID) -> Organization:
    m = load_membership(db, user, org_id)
    if not permissions.can(m.role, "workspace.manage"):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Your role does not allow this.")
    return db.get(Organization, org_id)


@router.get("", response_model=EmailStatus)
def get_status(org_id: uuid.UUID, user: CurrentUser, db: DbSession) -> EmailStatus:
    _need(db, user, org_id)
    since = datetime.now(UTC) - timedelta(hours=24)

    def count(*where) -> int:
        return int(
            db.scalar(
                select(func.count())
                .select_from(OutboundMessage)
                .where(OutboundMessage.org_id == org_id, *where)
            )
            or 0
        )

    last = db.scalar(
        select(OutboundMessage)
        .where(
            OutboundMessage.org_id == org_id,
            OutboundMessage.kind == TEST_KIND,
            OutboundMessage.to_email == user.email,
        )
        .order_by(OutboundMessage.created_at.desc())
        .limit(1)
    )
    return EmailStatus(
        configured=mailer.configured(),
        problem=mailer.problem(),
        from_address=mailer.valid_address(get_settings().mail_from_address),
        support_address_set=bool(mailer.valid_address(get_settings().support_email)),
        waiting=count(OutboundMessage.state.in_(("queued", "sending"))),
        sent_24h=count(OutboundMessage.state == "sent", OutboundMessage.sent_at > since),
        failed_24h=count(OutboundMessage.state == "failed", OutboundMessage.finished_at > since),
        last_test=None
        if last is None
        else LastSendTestOut(
            state=last.state,
            failure_code=last.failure_code,
            created_at=last.created_at,
            finished_at=last.finished_at,
        ),
    )


@router.post("/test", response_model=SendTestOut, status_code=status.HTTP_202_ACCEPTED)
def send_test(org_id: uuid.UUID, user: CurrentUser, db: DbSession) -> SendTestOut:
    """Queue one test message to the caller's own address (never to anyone else)."""
    org = _need(db, user, org_id)
    enforce(db, "mail.test", f"user:{user.id}")
    subject, body = mailtext.test_message(org.name)
    result = outbox.enqueue(
        db,
        kind=TEST_KIND,
        to_email=user.email,
        subject=subject,
        body=body,
        org_id=org_id,
        min_gap_seconds=10,
    )
    if result == "queued":
        audit(db, "workspace.email_test", org_id=org_id, actor=user.id, object_type="workspace")
    db.commit()
    return SendTestOut(result=result)  # type: ignore[arg-type]
