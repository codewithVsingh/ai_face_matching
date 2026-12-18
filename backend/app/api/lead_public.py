"""Phase 18: the links in a lead's confirmation e-mail (no login, no cookie).

Confirming is a button on a page (a plain GET must never switch anything on: mail scanners open
links). Withdrawing deletes the lead - name, address, company, everything - and always answers 204
for a well-formed call, so nothing can be learned by probing."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, Request, status
from pydantic import BaseModel, ConfigDict, Field

from app import leads, mailtokens
from app import register as deletion_register
from app.deps import DbSession
from app.ratelimit import client_ip, enforce

router = APIRouter(prefix="/api/lead", tags=["lead-public"])


class TokenIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    token: str = Field(min_length=10, max_length=200)


class ConfirmOut(BaseModel):
    event_name: str
    recipient: str


@router.post("/mail/confirm", response_model=ConfirmOut)
def confirm_mail(body: TokenIn, request: Request, db: DbSession) -> ConfirmOut:
    enforce(db, "guest.mail_link", f"ip:{client_ip(request)}")
    lead_id = mailtokens.verify("lead_confirm", body.token)
    found = leads.confirm(db, lead_id) if lead_id else None
    db.commit()
    if found is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "This link is not valid any more")
    _lead, event, cfg = found
    return ConfirmOut(event_name=event.name, recipient=leads.recipient_name(db, event, cfg))


def _withdraw(request: Request, db, token: str) -> None:
    enforce(db, "guest.mail_link", f"ip:{client_ip(request)}")
    lead_id = mailtokens.verify("lead_unsub", token)
    if lead_id is not None:
        deletion_register.note(
            db, "guest_unsubscribed", f"lead_{lead_id}", data={"what": "lead", "id": str(lead_id)},
            best_effort=True,
        )
        leads.withdraw(db, lead_id)
    db.commit()


@router.post("/mail/withdraw", status_code=status.HTTP_204_NO_CONTENT)
def withdraw_mail(body: TokenIn, request: Request, db: DbSession) -> None:
    _withdraw(request, db, body.token)


@router.post("/mail/one-click", status_code=status.HTTP_204_NO_CONTENT)
def withdraw_one_click(
    request: Request, db: DbSession, t: Annotated[str, Query(min_length=10, max_length=200)]
) -> None:
    """The RFC 8058 target named in `List-Unsubscribe`: mail apps POST here."""
    _withdraw(request, db, t)
