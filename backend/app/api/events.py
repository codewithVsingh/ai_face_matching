from __future__ import annotations

import logging
import re
import uuid
from datetime import UTC, date, datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import (
    BaseModel,
    EmailStr,
    Field,
    StringConstraints,
    field_validator,
    model_validator,
)
from sqlalchemy import and_, delete, func, or_, select, update

from app import alerts, delivery, exports, jobs, permissions, tombstones, usage, watermark
from app.audit import audit
from app.billing import entitlements
from app.deps import (
    OWNER_ONLY,
    WRITE_ROLES,
    ActiveWorkspace,
    CurrentUser,
    DbSession,
    event_membership,
    load_event,
    load_membership,
    require_event_perm,
)
from app.models import (
    UPLOAD_ACTIVE_STATES,
    AccessGrant,
    Album,
    AuditEvent,
    Event,
    EventAssignment,
    ExportJob,
    FaceEmbedding,
    GuestMatch,
    MediaAsset,
    Membership,
    ProcessingJob,
    StorageObject,
    UploadSession,
    User,
    WorkerHeartbeat,
)
from app.storage import get_storage
from app.storage.base import StorageAdapter, StorageError, export_key
from app.storage.registry import resolve
from app.team import event_assign as team_assign

WORKER_ALIVE_SECONDS = 45  # the worker writes a heartbeat every 10 s

log = logging.getLogger("afm.events")

router = APIRouter(prefix="/api/events", tags=["events"])
Storage = Annotated[StorageAdapter, Depends(get_storage)]

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]


EVENT_TYPES = (
    "wedding",
    "engagement",
    "birthday",
    "corporate",
    "conference",
    "sports",
    "exhibition",
    "graduation",
)  # anything else is a custom type, stored as the text the photographer typed
_PHONE = re.compile(r"^[0-9+()\-.\s]{5,25}$")


def _text(max_len: int):
    return Annotated[str, StringConstraints(strip_whitespace=True, max_length=max_len)]


class EventDetails(BaseModel):
    """Optional descriptive information. A blank string clears a field."""

    event_type: _text(60) | None = None
    end_date: date | None = None
    location: _text(160) | None = None
    description: _text(1500) | None = None
    client_name: _text(120) | None = None
    client_email: EmailStr | Literal[""] | None = None
    client_phone: _text(25) | None = None
    internal_notes: _text(2000) | None = None

    @field_validator("client_phone")
    @classmethod
    def _phone(cls, v):
        if v and not _PHONE.match(v):
            raise ValueError("Enter a valid phone number")
        return v


class EventIn(EventDetails):
    name: Name
    # "gallery" = a standalone gallery (same engine as an event, without face matching)
    kind: Literal["event", "gallery"] = "event"
    event_date: date | None = None
    org_id: uuid.UUID | None = None  # defaults to the workspace the portal is showing
    assign_user_ids: list[uuid.UUID] = Field(default_factory=list, max_length=50)

    @model_validator(mode="after")
    def _dates(self):
        if self.end_date and self.event_date and self.end_date < self.event_date:
            raise ValueError("The end date cannot be before the start date")
        return self


class EventPatch(EventDetails):
    name: Name | None = None
    event_date: date | None = None
    state: str | None = Field(default=None, pattern="^(active|archived)$")
    face_search_enabled: bool | None = None
    # text stamped over the photos guests see (never over originals); null or blank = no watermark
    watermark_text: str | None = None
    cover_asset_id: uuid.UUID | None = None  # null = remove the cover
    # Phase 22 (P11-8): hold collaborators' and organisers' new photos for approval
    review_new_uploads: bool | None = None


class EventDelete(BaseModel):
    confirm_name: str


class EventOut(BaseModel):
    id: uuid.UUID
    org_id: uuid.UUID
    name: str
    event_date: date | None
    state: str
    face_search_enabled: bool
    watermark_text: str | None = None
    created_at: datetime
    asset_count: int = 0
    kind: str = "event"
    # Phase 9
    event_type: str | None = None
    end_date: date | None = None
    location: str | None = None
    description: str | None = None
    client_name: str | None = None
    client_email: str | None = None
    client_phone: str | None = None
    internal_notes: str | None = None
    cover_asset_id: uuid.UUID | None = None
    cover_url: str | None = None
    guest_paused: bool = False  # Phase 18: guests are held out (staff previews still work)
    guest_pause_note: str | None = None
    review_new_uploads: bool = False  # Phase 22
    pending_review: int = 0  # photos waiting for approval (shown to members who may approve)
    poster_design: dict | None = None  # Phase 22: the saved QR poster design (writers only)
    album_count: int = 0
    # published = active and reachable through at least one live guest link (derived, never stored)
    published: bool = False
    last_activity_at: datetime | None = None
    my_role: str | None = None
    can_manage_face_search: bool = False
    owner_names: list[str] = Field(default_factory=list)
    access: list[str] = Field(
        default_factory=list
    )  # what the caller may do here (the server enforces it)


def access_for(role: str | None, granted: list[str] | None = None) -> list[str]:
    """Capabilities shown to the portal for this event."""
    if not role:
        return []
    return sorted(permissions.resolve_member_permissions(role, granted))


def visible_events(user, active: uuid.UUID | None = None):
    """Events the caller may see: every event of workspaces where they hold a workspace-wide role,
    plus the events they are assigned to as a collaborator or organiser."""
    assigned = select(EventAssignment.event_id).where(EventAssignment.user_id == user.id)
    q = (
        select(Event, Membership)
        .join(Membership, Membership.org_id == Event.org_id)
        .where(
            Membership.user_id == user.id,
            or_(
                Membership.role.in_(WRITE_ROLES),
                and_(Membership.role.in_(permissions.EVENT_SCOPED_ROLES), Event.id.in_(assigned)),
            ),
        )
    )
    if active:
        q = q.where(Event.org_id == active)
    return q


def _asset_count(db, event_id: uuid.UUID, *, include_trashed: bool = False) -> int:
    """Photos in the event. The number shown to the photographer excludes photos in the trash (they have
    their own count); the record kept when an event is deleted counts everything that was erased."""
    q = select(func.count()).select_from(MediaAsset).where(MediaAsset.event_id == event_id)
    if not include_trashed:
        q = q.where(MediaAsset.deleted_at.is_(None))
    return db.scalar(q) or 0


def _live_grant_clause():
    now = func.now()
    return and_(
        AccessGrant.revoked_at.is_(None),
        AccessGrant.preview.is_(False),  # a photographer's preview never "publishes" an event
        or_(AccessGrant.expires_at.is_(None), AccessGrant.expires_at > now),
    )


def _enrich(
    db, rows: list[tuple[Event, Membership | str]], actor_user_id: uuid.UUID | None = None
) -> list[EventOut]:
    """Event rows -> API objects, with counts, publication state and cover resolved in a few queries."""
    ids = [e.id for e, _ in rows]
    if not ids:
        return []
    photos = dict(
        db.execute(
            select(MediaAsset.event_id, func.count())
            .where(MediaAsset.event_id.in_(ids), MediaAsset.deleted_at.is_(None))
            .group_by(MediaAsset.event_id)
        ).all()
    )
    albums = dict(
        db.execute(
            select(Album.event_id, func.count())
            .where(Album.event_id.in_(ids))
            .group_by(Album.event_id)
        ).all()
    )
    live = set(
        db.scalars(
            select(AccessGrant.event_id).where(AccessGrant.event_id.in_(ids), _live_grant_clause())
        )
    )
    active_at = dict(
        db.execute(
            select(AuditEvent.event_id, func.max(AuditEvent.created_at))
            .where(AuditEvent.event_id.in_(ids))
            .group_by(AuditEvent.event_id)
        ).all()
    )
    pending = dict(
        db.execute(
            select(MediaAsset.event_id, func.count())
            .where(
                MediaAsset.event_id.in_(ids),
                MediaAsset.review_state == "pending",
                MediaAsset.deleted_at.is_(None),
            )
            .group_by(MediaAsset.event_id)
        ).all()
    )
    covers = {e.cover_asset_id for e, _ in rows if e.cover_asset_id}
    org_ids = {e.org_id for e, _ in rows}
    owners_by_org: dict[uuid.UUID, list[str]] = {}
    if org_ids:
        for oid, display_name in db.execute(
            select(Membership.org_id, User.display_name)
            .join(User, User.id == Membership.user_id)
            .where(Membership.org_id.in_(org_ids), Membership.role == "owner")
            .order_by(Membership.created_at)
        ).all():
            if display_name:
                owners_by_org.setdefault(oid, []).append(display_name)
    cover_ok = (
        set(
            db.scalars(
                select(MediaAsset.id).where(
                    MediaAsset.id.in_(covers),
                    MediaAsset.deleted_at.is_(None),
                    MediaAsset.status != "quarantined",
                )
            )
        )
        if covers
        else set()
    )
    out = []
    for e, m_or_role in rows:
        role = m_or_role if isinstance(m_or_role, str) else m_or_role.role
        granted = None if isinstance(m_or_role, str) else m_or_role.permissions
        sees_client = role in WRITE_ROLES or role == "organizer"
        can_face = permissions.has_perm(role, granted, "ai.face_toggle")
        out.append(
            EventOut(
                id=e.id,
                org_id=e.org_id,
                name=e.name,
                event_date=e.event_date,
                state=e.state,
                kind=e.kind,
                face_search_enabled=e.face_search_enabled,
                watermark_text=e.watermark_text,
                created_at=e.created_at,
                asset_count=photos.get(e.id, 0),
                event_type=e.event_type,
                end_date=e.end_date,
                location=e.location,
                description=e.description,
                client_name=e.client_name if sees_client else None,
                client_email=e.client_email if sees_client else None,
                client_phone=e.client_phone if sees_client else None,
                internal_notes=e.internal_notes if sees_client else None,
                cover_asset_id=e.cover_asset_id if e.cover_asset_id in cover_ok else None,
                cover_url=f"/api/assets/{e.cover_asset_id}/thumb"
                if e.cover_asset_id in cover_ok
                else None,
                guest_paused=e.guest_paused_at is not None,
                guest_pause_note=e.guest_pause_note,
                review_new_uploads=e.review_new_uploads,
                pending_review=pending.get(e.id, 0)
                if permissions.has_perm(role, granted, "uploads.review")
                else 0,
                poster_design=e.poster_design if role in WRITE_ROLES else None,
                album_count=albums.get(e.id, 0),
                published=e.state == "active" and e.id in live,
                last_activity_at=active_at.get(e.id) or e.created_at,
                my_role=role,
                can_manage_face_search=can_face,
                owner_names=owners_by_org.get(e.org_id, []) if role in WRITE_ROLES else [],
                access=access_for(role, granted),
            )
        )
    return out


def _out(event: Event, asset_count: int = 0) -> EventOut:
    """Minimal shape (used where the caller is a writer and counts are not needed)."""
    return EventOut(
        id=event.id,
        org_id=event.org_id,
        name=event.name,
        event_date=event.event_date,
        state=event.state,
        kind=event.kind,
        face_search_enabled=event.face_search_enabled,
        watermark_text=event.watermark_text,
        created_at=event.created_at,
        asset_count=asset_count,
    )


def _one(db, user, event: Event) -> EventOut:
    m = event_membership(db, user, event)
    return _enrich(db, [(event, m)], user.id)[0]


def _apply_details(event: Event, changes: dict) -> None:
    for field in (
        "event_type",
        "location",
        "description",
        "client_name",
        "client_email",
        "client_phone",
        "internal_notes",
    ):
        if field in changes:
            value = changes[field]
            setattr(event, field, (value.strip() or None) if isinstance(value, str) else value)
    if "end_date" in changes:
        event.end_date = changes["end_date"]


def _check_assignee(db, org_id: uuid.UUID, user_id: uuid.UUID) -> Membership:
    m = db.scalar(
        select(Membership).where(Membership.org_id == org_id, Membership.user_id == user_id)
    )
    if m is None:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, "That person is not in this workspace."
        )
    if m.role not in permissions.EVENT_ASSIGNABLE_ROLES:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "Owners and admins already have access to every event.",
        )
    return m


@router.post("", response_model=EventOut, status_code=status.HTTP_201_CREATED)
def create_event(
    body: EventIn, user: CurrentUser, db: DbSession, active: ActiveWorkspace
) -> EventOut:
    required = "galleries.create" if body.kind == "gallery" else "events.create"
    if body.org_id or active:
        org_id = body.org_id or active
        load_membership(db, user, org_id, perm=required)
    else:
        rows = db.execute(
            select(Membership)
            .where(Membership.user_id == user.id)
            .order_by(Membership.created_at)
        ).scalars().all()
        if not rows:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Organization not found")
        allowed = next(
            (m for m in rows if permissions.has_perm(m.role, m.permissions, required)), None
        )
        if allowed is None:
            raise HTTPException(
                status.HTTP_403_FORBIDDEN,
                "You do not have permission to create events or galleries here.",
            )
        org_id = allowed.org_id
    assignees = list(dict.fromkeys(body.assign_user_ids))
    for uid in assignees:  # validate first: nothing is created when an assignee is not allowed
        _check_assignee(db, org_id, uid)
    try:  # Phase 22: the plan's live-event limit, and a suspended workspace
        entitlements.check_new_event(db, usage.lock_org(db, org_id))
    except entitlements.PlanLimit as exc:
        db.rollback()
        raise exc.http() from None
    event = Event(
        name=body.name.strip(),
        event_date=body.event_date,
        org_id=org_id,
        created_by=user.id,
        kind=body.kind,
    )
    _apply_details(
        event,
        body.model_dump(
            exclude_unset=True, exclude={"name", "event_date", "org_id", "assign_user_ids", "kind"}
        ),
    )
    db.add(event)
    db.flush()
    audit(
        db,
        "event.create",
        org_id=org_id,
        event_id=event.id,
        actor=user.id,
        object_type="event",
        object_id=event.id,
        kind=event.kind,
    )
    for uid in assignees:
        team_assign(db, event, uid, user.id)
    db.commit()
    return _one(db, user, event)


@router.get("", response_model=list[EventOut])
def list_events(
    user: CurrentUser,
    db: DbSession,
    active: ActiveWorkspace,
    kind: Literal["event", "gallery"] | None = None,
) -> list[EventOut]:
    q = visible_events(user, active)
    if kind is not None:
        q = q.where(Event.kind == kind)
    rows = db.execute(q.order_by(Event.created_at.desc())).all()
    out = _enrich(db, [(e, m) for e, m in rows], user.id)
    return out


@router.get("/{event_id}", response_model=EventOut)
def get_event(event_id: uuid.UUID, user: CurrentUser, db: DbSession) -> EventOut:
    event = load_event(db, user, event_id, need="event.view")
    return _one(db, user, event)


_RESTRICTED = {"state", "watermark_text", "face_search_enabled", "review_new_uploads"}


@router.patch("/{event_id}", response_model=EventOut)
def update_event(
    event_id: uuid.UUID, body: EventPatch, user: CurrentUser, db: DbSession, storage: Storage
) -> EventOut:
    changes = body.model_dump(exclude_unset=True)
    only_face = set(changes.keys()) == {"face_search_enabled"}
    event = load_event(
        db,
        user,
        event_id,
        WRITE_ROLES,
        need="ai.face_toggle" if only_face else "event.edit",
    )
    if "face_search_enabled" in changes:
        require_event_perm(db, user, event, "ai.face_toggle")
    if set(changes.keys()) - {"face_search_enabled"}:
        require_event_perm(db, user, event, "event.edit")
    if "state" in changes or "watermark_text" in changes or "review_new_uploads" in changes:
        caller_m = event_membership(db, user, event)
        if caller_m is not None and caller_m.role in permissions.EVENT_SCOPED_ROLES:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Your role does not allow this.")
    if "name" in changes and changes["name"] is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "The name cannot be empty")
    if changes.get("face_search_enabled") and event.kind == "gallery":
        raise HTTPException(
            status.HTTP_409_CONFLICT, "Galleries do not use face matching. Use an event for that."
        )
    for field in ("name", "event_date"):
        if field in changes and changes[field] is not None:
            setattr(event, field, changes[field].strip() if field == "name" else changes[field])
    if "event_date" in changes and changes["event_date"] is None:
        event.event_date = None
    _apply_details(event, changes)
    if event.end_date and event.event_date and event.end_date < event.event_date:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, "The end date cannot be before the start date"
        )
    if "cover_asset_id" in changes:
        _set_cover(db, event, changes["cover_asset_id"])
    if "watermark_text" in changes:
        _set_watermark(db, event, changes["watermark_text"], user.id)
    if changes.get("review_new_uploads") is not None and (
        changes["review_new_uploads"] != event.review_new_uploads
    ):
        event.review_new_uploads = changes["review_new_uploads"]
        audit(
            db,
            "event.review_setting",
            org_id=event.org_id,
            event_id=event.id,
            actor=user.id,
            object_type="event",
            object_id=event.id,
            on=event.review_new_uploads,
        )
    leftovers: list[uuid.UUID] = []
    if changes.get("state") is not None:
        leftovers = _set_state(db, event, changes["state"], user.id)
    if changes.get("face_search_enabled") is not None:
        _set_face_search(db, event, changes["face_search_enabled"], user.id)
    details = {k for k in changes if k not in _RESTRICTED}
    if details:
        audit(
            db,
            "event.update",
            org_id=event.org_id,
            event_id=event.id,
            actor=user.id,
            object_type="event",
            object_id=event.id,
            fields=sorted(details),  # names of the fields only, never their values
        )
    db.commit()
    tombstones.run_and_commit(db, storage, leftovers)
    return _one(db, user, event)


def _set_cover(db, event: Event, asset_id: uuid.UUID | None) -> None:
    if asset_id is None:
        event.cover_asset_id = None
        return
    asset = db.scalar(
        select(MediaAsset).where(MediaAsset.id == asset_id, MediaAsset.event_id == event.id)
    )
    if asset is None or asset.deleted_at is not None or asset.status in ("quarantined", "failed"):
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, "Choose a photo from this event as the cover."
        )
    event.cover_asset_id = asset.id


def _set_watermark(db, event: Event, raw: str | None, actor: uuid.UUID) -> None:
    text = None
    if raw is not None and raw.strip():
        try:
            text = watermark.validate_text(raw)
        except ValueError as exc:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc
    if text == event.watermark_text:
        return
    event.watermark_text = text
    audit(
        db,
        "event.watermark_set" if text else "event.watermark_cleared",
        org_id=event.org_id,
        event_id=event.id,
        actor=actor,
        object_type="event",
        object_id=event.id,
    )


def _set_state(db, event: Event, new_state: str, actor: uuid.UUID) -> list[uuid.UUID]:
    """Archive or reopen an event. Returns tombstone ids whose files should be removed after commit.

    Archiving closes the event to guests AND deletes its face vectors: nothing biometric is kept
    for an event nobody is using. Reopening re-indexes (if face search is on), so it costs only
    time. Download ZIPs are removed too."""
    if event.state == new_state:
        return []
    if new_state == "active":  # Phase 22: a reopened event is a live event again
        try:
            entitlements.check_new_event(db, usage.lock_org(db, event.org_id), restoring=True)
        except entitlements.PlanLimit as exc:
            db.rollback()
            raise exc.http() from None
    # this UPDATE takes the event row lock first, so an in-flight indexing job finishes before the
    # cleanup below, and any job that starts later sees the new state and stores nothing
    db.execute(update(Event).where(Event.id == event.id).values(state=new_state))
    event.state = new_state
    leftovers: list[uuid.UUID] = []
    if new_state == "archived":
        _purge_face_data(db, event.id)
        alerts.delete_for_event(db, event.id)  # nobody is told about photos of a closed event
        leftovers = exports.expire_for_event(db, event, actor)
        action = "event.archive"
    else:
        if event.face_search_enabled:
            _enqueue_indexing(db, event)
        action = "event.unarchive"
    audit(
        db,
        action,
        org_id=event.org_id,
        event_id=event.id,
        actor=actor,
        object_type="event",
        object_id=event.id,
    )
    return leftovers


def _purge_face_data(db, event_id: uuid.UUID) -> None:
    """Every face vector of the event, what was matched from them, and the pending indexing."""
    db.execute(delete(FaceEmbedding).where(FaceEmbedding.event_id == event_id))
    db.execute(delete(GuestMatch).where(GuestMatch.event_id == event_id))  # derived from it
    db.execute(
        update(MediaAsset)
        .where(MediaAsset.event_id == event_id)
        .values(
            faces_detected=None, faces_indexed=None, face_index_models=None, face_index_gate=None
        )
    )
    db.execute(
        delete(ProcessingJob).where(
            ProcessingJob.event_id == event_id,
            ProcessingJob.kind == jobs.INDEX_FACES,
            ProcessingJob.state == "queued",
        )
    )


def _enqueue_indexing(db, event: Event) -> None:
    ready = db.scalars(
        select(MediaAsset).where(
            MediaAsset.event_id == event.id,
            MediaAsset.status == "ready",
            MediaAsset.deleted_at.is_(None),
            MediaAsset.faces_excluded_at.is_(None),
        )
    )
    # a new generation key (inside enqueue_scans) so older "already done" jobs don't block
    delivery.enqueue_scans(db, ready)


def _set_face_search(db, event: Event, enabled: bool, actor: uuid.UUID) -> None:
    if event.face_search_enabled == enabled:
        return
    # This UPDATE takes the event row lock, so it waits for any in-flight indexing transaction
    # (which holds a shared lock on this row) before the cleanup below runs.
    db.execute(update(Event).where(Event.id == event.id).values(face_search_enabled=enabled))
    event.face_search_enabled = enabled
    if enabled:
        if event.state == "active":  # an archived event is indexed when it is reopened
            _enqueue_indexing(db, event)
        action = "event.face_search_enabled"
    else:
        # Switching off removes every face vector of the event and cancels pending indexing.
        _purge_face_data(db, event.id)
        action = "event.face_search_disabled"
    audit(
        db,
        action,
        org_id=event.org_id,
        event_id=event.id,
        actor=actor,
        object_type="event",
        object_id=event.id,
    )


@router.get("/{event_id}/processing")
def processing_status(event_id: uuid.UUID, user: CurrentUser, db: DbSession) -> dict:
    """Counts for the photographer dashboard: how far along is processing?"""
    event = load_event(db, user, event_id, need="event.view")
    assets = dict(
        db.execute(
            select(MediaAsset.status, func.count())
            .where(MediaAsset.event_id == event.id)
            .group_by(MediaAsset.status)
        ).all()
    )
    job_states = dict(
        db.execute(
            select(ProcessingJob.state, func.count())
            .where(ProcessingJob.event_id == event.id)
            .group_by(ProcessingJob.state)
        ).all()
    )
    faces = (
        db.scalar(
            select(func.count())
            .select_from(FaceEmbedding)
            .where(FaceEmbedding.event_id == event.id)
        )
        or 0
    )
    now = datetime.now(UTC)
    seen = db.scalar(select(func.max(WorkerHeartbeat.seen_at)))
    oldest = db.scalar(
        select(func.min(ProcessingJob.created_at)).where(
            ProcessingJob.event_id == event.id, ProcessingJob.state == "queued"
        )
    )
    failures = db.execute(
        select(
            MediaAsset.id, MediaAsset.original_filename, MediaAsset.failure_code, MediaAsset.status
        )
        .where(
            MediaAsset.event_id == event.id,
            MediaAsset.deleted_at.is_(None),
            MediaAsset.status.in_(("failed", "quarantined")),
        )
        .order_by(MediaAsset.created_at.desc())
        .limit(10)
    ).all()
    return {
        "assets": assets,
        "jobs": job_states,
        "faces_indexed": faces,
        "face_search_enabled": event.face_search_enabled,
        # Phase 10: is anything actually processing? (the worker is a separate program)
        "worker": {
            "alive": bool(seen and (now - seen).total_seconds() < WORKER_ALIVE_SECONDS),
            "last_seen_at": seen,
        },
        "active_uploads": db.scalar(
            select(func.count())
            .select_from(UploadSession)
            .where(
                UploadSession.event_id == event.id,
                UploadSession.state.in_(UPLOAD_ACTIVE_STATES),
            )
        )
        or 0,
        "oldest_queued_seconds": int((now - oldest).total_seconds()) if oldest else None,
        "recent_failures": [
            {
                "id": r.id,
                "filename": r.original_filename,
                "failure_code": r.failure_code,
                "status": r.status,
            }
            for r in failures
        ],
    }


@router.post("/{event_id}/delete", status_code=status.HTTP_204_NO_CONTENT)
def delete_event(
    event_id: uuid.UUID, body: EventDelete, user: CurrentUser, db: DbSession, storage: Storage
) -> None:
    """Delete an event for good: photos, face data, links, guest data, download ZIPs.

    Owner only, only after the event was archived (so it is closed to guests and holds no face
    vectors), and only when the exact event name is typed. A tombstone (ids, counts, who, when -
    no photos, no names) stays behind and its stored files are removed with retries."""
    event = load_event(db, user, event_id, OWNER_ONLY)
    if event.state != "archived":
        raise HTTPException(status.HTTP_409_CONFLICT, "Archive the event before deleting it.")
    if body.confirm_name.strip() != event.name:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, "The name you typed does not match this event."
        )
    keys = [
        tombstones.entry(b, k)
        for b, k in db.execute(
            select(StorageObject.backend, StorageObject.key)
            .join(MediaAsset, MediaAsset.id == StorageObject.asset_id)
            .where(MediaAsset.event_id == event.id)
        )
    ]
    # download ZIPs: the key follows from the export id, so even one still being built is covered
    # (one being built has no recorded provider yet: cover the provider new files go to as well)
    for e in db.scalars(
        select(ExportJob).where(ExportJob.event_id == event.id, ExportJob.state != "expired")
    ):
        zip_key = export_key(e.org_id, e.event_id, e.id)
        keys.append(tombstones.entry(e.storage_backend, zip_key))
        if e.storage_backend is None:
            keys.append(tombstones.entry(storage.name, zip_key))
    # uploads still in flight: their staging objects (and any half-sent multipart upload) go too
    in_flight = db.execute(
        select(
            UploadSession.provider,
            UploadSession.bucket,
            UploadSession.staging_key,
            UploadSession.upload_id,
        ).where(UploadSession.event_id == event.id, UploadSession.state.in_(UPLOAD_ACTIVE_STATES))
    ).all()
    keys += [tombstones.entry(provider, key) for provider, _bucket, key, _uid in in_flight]
    asset_count = _asset_count(db, event.id, include_trashed=True)
    tombstone = tombstones.record(
        db,
        org_id=event.org_id,
        event_id=event.id,
        kind="event",
        subject_id=event.id,
        keys=keys,
        asset_count=asset_count,
        actor=user.id,
    )
    tombstone_id = tombstone.id
    audit(
        db,
        "event.delete",
        org_id=event.org_id,
        event_id=event.id,
        actor=user.id,
        object_type="event",
        object_id=event.id,
        assets=asset_count,
    )
    db.delete(event)  # cascades to albums, assets, links, guest sessions, matches, exports, jobs
    db.commit()
    for provider, bucket, key, upload_id in in_flight:
        if upload_id:  # a half-sent multipart upload is invisible to delete(): abort it explicitly
            try:
                resolve(storage, provider, bucket).abort_multipart(key, upload_id)
            except StorageError:
                log.warning("could not abort an upload of a deleted event; the sweep will")
    tombstones.run_and_commit(db, storage, [tombstone_id])
