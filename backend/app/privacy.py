"""A guest asking a studio about their own data (22.2, P7-9 / D2).

The guest asks from inside the gallery and confirms from their inbox, so an address cannot be used in
someone else's name. The studio decides and answers. Removing face data means deleting the vectors the
guest's own search matched and remembering the rectangles, so a later re-scan skips them; it never
hides or deletes a photo."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session

from app import invitations, leads, mailer, mailtext, mailtokens, notifications, outbox, removals
from app.models import (
    Event,
    FaceEmbedding,
    FaceSuppression,
    GuestMatch,
    GuestSubscription,
    Lead,
    MediaAsset,
    Organization,
    PrivacyRequest,
    RsvpResponse,
)

CONFIRM_HOURS = 48
MAX_FACES = 200
MAX_OPEN_PER_EVENT = 500
KEEP_ADDRESS = timedelta(days=30)  # after the answer
KEEP_ROW = timedelta(days=365)


def studio_name(db: Session, org_id: uuid.UUID) -> str:
    return db.scalar(select(Organization.name).where(Organization.id == org_id)) or "the studio"


def create(
    db: Session,
    event: Event,
    *,
    kind: str,
    email: str,
    message: str | None,
    guest_session_id: uuid.UUID,
) -> str:
    """Store the request unconfirmed and mail the confirmation link. The caller commits."""
    waiting = db.scalar(
        select(func.count())
        .select_from(PrivacyRequest)
        .where(PrivacyRequest.event_id == event.id, PrivacyRequest.state.in_(("unconfirmed", "open")))
    )
    if (waiting or 0) >= MAX_OPEN_PER_EVENT:
        return "event_full"
    faces = []
    if kind in ("remove_face", "delete_data"):
        rows = db.execute(
            select(GuestMatch.asset_id, GuestMatch.face_id)
            .where(GuestMatch.guest_session_id == guest_session_id, GuestMatch.face_id.is_not(None))
            .order_by(GuestMatch.rank)
            .limit(MAX_FACES)
        ).all()
        faces = [{"asset_id": str(a), "face_id": f} for a, f in rows]
    request = PrivacyRequest(
        id=uuid.uuid4(), org_id=event.org_id, event_id=event.id, kind=kind, email=email,
        message=message, faces=faces, state="unconfirmed",
    )
    db.add(request)
    db.flush()
    token = mailtokens.sign_timed("privacy", request.id, CONFIRM_HOURS * 3600, extra=email)
    subject, body = mailtext.privacy_confirm(
        event.name, studio_name(db, event.org_id), mailer.absolute_url(f"/privacy-request#token={token}")
    )
    return outbox.enqueue(
        db, kind="guest.privacy_confirm", to_email=email, subject=subject, body=body,
        org_id=event.org_id, event_id=event.id, min_gap_seconds=300,
    )


def confirm(db: Session, token: str) -> str | None:
    """The studio receives it now. None = the link is no good."""
    rid = mailtokens.peek(token)
    request = db.get(PrivacyRequest, rid, with_for_update=True) if rid else None
    if request is None or not request.email:
        return None
    if mailtokens.verify_timed("privacy", token, extra=request.email) != request.id:
        return None
    event = db.get(Event, request.event_id)
    if request.state == "unconfirmed":
        request.state, request.confirmed_at = "open", datetime.now(UTC)
        notifications.notify(
            db, event.org_id, removals.recipients(db, event), "guests.privacy_request",
            "A guest asked about their data", body=event.name,
            link=f"/app/events/{event.id}/requests",
        )
    return studio_name(db, event.org_id)


def remove_faces(db: Session, event: Event, faces: list[FaceEmbedding], actor: uuid.UUID) -> set[uuid.UUID]:
    """Delete these vectors for good and remember WHERE they were (a rectangle on a photo, nothing that
    could identify anyone) so a later re-index skips them. The photos stay visible. The caller holds
    the photo rows and commits."""
    asset_ids = {f.asset_id for f in faces}
    for f in faces:
        db.add(
            FaceSuppression(
                org_id=event.org_id, event_id=event.id, asset_id=f.asset_id,
                box_x=f.box_x, box_y=f.box_y, box_w=f.box_w, box_h=f.box_h, created_by=actor,
            )
        )
    db.execute(delete(FaceEmbedding).where(FaceEmbedding.id.in_([f.id for f in faces])))
    if asset_ids:
        left = (
            select(func.count())
            .select_from(FaceEmbedding)
            .where(FaceEmbedding.asset_id == MediaAsset.id)
            .scalar_subquery()
        )
        db.execute(update(MediaAsset).where(MediaAsset.id.in_(asset_ids)).values(faces_indexed=left))
        # what guests were matched to is derived from those vectors
        db.execute(
            delete(GuestMatch).where(GuestMatch.event_id == event.id, GuestMatch.asset_id.in_(asset_ids))
        )
    return asset_ids


def resolve(
    db: Session,
    event: Event,
    request: PrivacyRequest,
    *,
    done: bool,
    note: str | None,
    with_faces: bool,
    actor: uuid.UUID,
) -> dict[str, int]:
    removed = {"faces": 0, "records": 0}
    if done and with_faces and request.faces:
        ids = [f["face_id"] for f in request.faces]
        assets = sorted({uuid.UUID(f["asset_id"]) for f in request.faces})
        db.execute(select(MediaAsset.id).where(MediaAsset.id.in_(assets)).order_by(MediaAsset.id).with_for_update()).all()
        faces = list(
            db.scalars(
                select(FaceEmbedding).where(FaceEmbedding.event_id == event.id, FaceEmbedding.id.in_(ids))
            )
        )
        if faces:
            remove_faces(db, event, faces, actor)
        removed["faces"] = len(faces)
    if done and request.kind == "delete_data" and request.email:
        removed["records"] = forget_address(db, event.id, request.email)
    request.state = "done" if done else "declined"
    request.resolved_at, request.resolved_by, request.resolution = datetime.now(UTC), actor, note
    if request.email:
        subject, body = mailtext.privacy_answer(event.name, studio_name(db, event.org_id), done, note)
        outbox.enqueue(
            db, kind="guest.privacy_answer", to_email=request.email, subject=subject, body=body,
            org_id=event.org_id, event_id=event.id,
        )
    return removed


def forget_address(db: Session, event_id: uuid.UUID, email: str) -> int:
    """Every record this event keeps against that address."""
    address = email.lower()
    n = db.execute(
        delete(GuestSubscription).where(
            GuestSubscription.event_id == event_id, func.lower(GuestSubscription.email) == address
        )
    ).rowcount
    for lead_id in db.scalars(select(Lead.id).where(Lead.event_id == event_id, func.lower(Lead.email) == address)).all():
        leads.withdraw(db, lead_id)
        n += 1
    for reply in db.scalars(
        select(RsvpResponse).where(RsvpResponse.event_id == event_id, func.lower(RsvpResponse.email) == address)
    ).all():
        invitations.drop_email(db, reply)
        n += 1
    return n


def sweep(db: Session, *, now: datetime | None = None) -> dict[str, int]:
    """Unconfirmed requests go after 48 hours, addresses 30 days after the answer, rows after a year."""
    now = now or datetime.now(UTC)
    stale = db.execute(
        delete(PrivacyRequest).where(
            PrivacyRequest.state == "unconfirmed",
            PrivacyRequest.created_at < now - timedelta(hours=CONFIRM_HOURS),
        )
    ).rowcount
    forgotten = db.execute(
        update(PrivacyRequest)
        .where(PrivacyRequest.resolved_at < now - KEEP_ADDRESS, PrivacyRequest.email.is_not(None))
        .values(email=None, message=None, faces=[])
    ).rowcount
    old = db.execute(delete(PrivacyRequest).where(PrivacyRequest.resolved_at < now - KEEP_ROW)).rowcount
    db.commit()
    return {"unconfirmed": stale, "addresses": forgotten, "removed": old}
