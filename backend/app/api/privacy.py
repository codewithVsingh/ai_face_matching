"""Guest privacy requests (22.2): asked from the gallery, confirmed from the inbox, answered by the
studio. See `app.privacy`."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from fastapi import APIRouter, HTTPException, Request, status
from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator
from sqlalchemy import func, select

from app import mailer, permissions, privacy
from app.audit import audit
from app.deps import CurrentUser, DbSession, event_membership, load_event
from app.guest_deps import Guest
from app.models import MAX_PRIVACY_MESSAGE_CHARS, Organization, PrivacyRequest
from app.ratelimit import client_ip, enforce

guest_router = APIRouter(prefix="/api/guest", tags=["guest"])
public_router = APIRouter(prefix="/api/privacy", tags=["privacy"])
router = APIRouter(prefix="/api/events/{event_id}/privacy-requests", tags=["privacy-requests"])


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class AskIn(Strict):
    kind: Literal["remove_face", "delete_data", "copy", "other"]
    email: EmailStr
    message: str | None = Field(default=None, max_length=MAX_PRIVACY_MESSAGE_CHARS)

    @field_validator("message")
    @classmethod
    def _tidy(cls, v: str | None) -> str | None:
        return (v or "").strip() or None


class Contact(BaseModel):
    available: bool  # can a request be sent from here (the confirmation needs a mail server)
    studio_name: str
    contact_email: str | None


@guest_router.get("/privacy", response_model=Contact)
def privacy_contact(ctx: Guest, db: DbSession) -> Contact:
    org = db.get(Organization, ctx.event.org_id)
    return Contact(available=mailer.configured(), studio_name=org.name, contact_email=org.contact_email)


@guest_router.post("/privacy", status_code=status.HTTP_202_ACCEPTED)
def ask(body: AskIn, ctx: Guest, request: Request, db: DbSession) -> dict:
    if ctx.grant.preview:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "This is a preview: it cannot send requests or sign up.")
    if not mailer.configured():
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            {"code": "email_not_configured",
             "message": "E-mail is not set up here. Please contact the studio directly."},
        )
    address = mailer.valid_address(str(body.email))
    if address is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "That e-mail address is not valid")
    enforce(db, "privacy.request", f"ip:{client_ip(request)}")
    result = privacy.create(
        db, ctx.event, kind=body.kind, email=address, message=body.message,
        guest_session_id=ctx.session.id,
    )
    if result == "queued":
        audit(db, "guest.privacy_request", org_id=ctx.event.org_id, event_id=ctx.event.id,
              object_type="grant", object_id=ctx.grant.id, kind=body.kind)
        db.commit()
    else:
        db.rollback()  # nothing is kept that cannot be confirmed
    return {"status": "check_your_inbox"}


class TokenIn(Strict):
    token: str = Field(min_length=10, max_length=400)


@public_router.post("/confirm")
def confirm(body: TokenIn, request: Request, db: DbSession) -> dict:
    """A button on the page the e-mail links to (mail scanners open links, so a GET does nothing)."""
    enforce(db, "guest.mail_link", f"ip:{client_ip(request)}")
    studio = privacy.confirm(db, body.token)
    db.commit()
    if studio is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "This link is not valid any more")
    return {"studio_name": studio}


# ---- the studio -----------------------------------------------------------------------------------
class RequestOut(BaseModel):
    id: uuid.UUID
    kind: str
    email: str | None
    message: str | None
    state: str
    photos: int  # how many photos the guest's search had matched
    thumb_urls: list[str]
    created_at: datetime
    resolved_at: datetime | None
    resolution: str | None


class RequestPage(BaseModel):
    open: int
    can_remove_faces: bool
    items: list[RequestOut]


def _page(db, user, event, state: str) -> RequestPage:
    wanted = ("open",) if state == "open" else ("done", "declined")
    rows = db.scalars(
        select(PrivacyRequest)
        .where(PrivacyRequest.event_id == event.id, PrivacyRequest.state.in_(wanted))
        .order_by(PrivacyRequest.created_at.desc())
        .limit(200)
    ).all()
    open_n = db.scalar(
        select(func.count()).select_from(PrivacyRequest)
        .where(PrivacyRequest.event_id == event.id, PrivacyRequest.state == "open")
    )
    m = event_membership(db, user, event)
    return RequestPage(
        open=int(open_n or 0),
        can_remove_faces=permissions.has_perm(m.role, m.permissions, "ai.rescan"),
        items=[
            RequestOut(
                id=r.id, kind=r.kind, email=r.email, message=r.message, state=r.state,
                photos=len(r.faces),
                thumb_urls=[f"/api/assets/{f['asset_id']}/thumb" for f in r.faces[:12]],
                created_at=r.created_at, resolved_at=r.resolved_at, resolution=r.resolution,
            )
            for r in rows
        ],
    )


@router.get("", response_model=RequestPage)
def list_requests(
    event_id: uuid.UUID, user: CurrentUser, db: DbSession, state: Literal["open", "resolved"] = "open"
) -> RequestPage:
    event = load_event(db, user, event_id, need="assets.visibility")
    return _page(db, user, event, state)


class ResolveIn(Strict):
    action: Literal["done", "declined"]
    note: str | None = Field(default=None, max_length=MAX_PRIVACY_MESSAGE_CHARS)
    remove_faces: bool = False


@router.post("/{request_id}/resolve", response_model=RequestPage)
def resolve_request(
    event_id: uuid.UUID, request_id: uuid.UUID, body: ResolveIn, user: CurrentUser, db: DbSession
) -> RequestPage:
    event = load_event(db, user, event_id, need="ai.rescan" if body.remove_faces else "assets.visibility")
    row = db.scalar(
        select(PrivacyRequest)
        .where(PrivacyRequest.id == request_id, PrivacyRequest.event_id == event.id)
        .with_for_update()
    )
    if row is None or row.state != "open":
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No open request")
    removed = privacy.resolve(
        db, event, row, done=body.action == "done", note=(body.note or "").strip() or None,
        with_faces=body.remove_faces, actor=user.id,
    )
    audit(db, "guest.privacy_resolved", org_id=event.org_id, event_id=event.id, actor=user.id,
          object_type="privacy_request", object_id=row.id, outcome=body.action, **removed)
    db.commit()
    return _page(db, user, event, "open")
