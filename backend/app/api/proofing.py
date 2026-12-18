"""Phase 16: the studio's side of client proofing.

Create a proofing, invite clients (each gets their own private link), watch progress, review what a
client chose, approve or reopen a submitted selection, and export the result. A collaborator may
look and export (`proofing.view`) but not change anything (`proofing.manage`)."""

from __future__ import annotations

import re
import uuid
from datetime import UTC, datetime
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Query, Response, status
from pydantic import (
    BaseModel,
    ConfigDict,
    EmailStr,
    Field,
    StringConstraints,
    field_validator,
    model_validator,
)
from sqlalchemy import and_, func, not_, select, update

from app import proofing as rules
from app import proofing_export as exporter
from app import proofing_messages, tombstones
from app.api.assets import Storage
from app.api.grants import _revoke, build_grant
from app.audit import audit
from app.billing import entitlements
from app.config import get_settings
from app.deps import CurrentUser, DbSession, load_event
from app.messaging import addresses
from app.models import (
    AccessGrant,
    Album,
    Collection,
    Folder,
    MediaAsset,
    Organization,
    ProofClient,
    Proofing,
    ProofSelection,
    ProofSubmission,
)
from app.ratelimit import enforce

router = APIRouter(prefix="/api", tags=["proofing"])

Title = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
Instructions = Annotated[
    str, StringConstraints(strip_whitespace=True, max_length=rules.MAX_INSTRUCTIONS)
]
ClientName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]
ReopenNote = Annotated[str, StringConstraints(strip_whitespace=True, max_length=rules.MAX_REOPEN_NOTE)]


def _aware(v: datetime | None) -> datetime | None:
    if v is not None and v.tzinfo is None:
        raise ValueError("Give the time with a time zone (for example ...Z)")
    return v


class ProofingIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: Title
    instructions: Instructions | None = None
    album_id: uuid.UUID | None = None  # the photos the clients choose from: one album ...
    collection_id: uuid.UUID | None = None  # ... or one collection ... (neither = the whole event)
    min_select: int | None = Field(default=None, ge=1, le=100_000)
    max_select: int | None = Field(default=None, ge=1, le=100_000)
    deadline_at: datetime | None = None
    can_download: bool = False
    download_quality: Literal["web", "original"] = "web"
    link_expires_at: datetime | None = None
    auto_remind: bool = False  # 22.3: message clients 48 hours before the deadline

    _tz = field_validator("deadline_at", "link_expires_at")(_aware)

    @model_validator(mode="after")
    def _check(self):
        if self.album_id is not None and self.collection_id is not None:
            raise ValueError("Choose an album or a collection, not both")
        if self.min_select and self.max_select and self.min_select > self.max_select:
            raise ValueError("The minimum cannot be more than the maximum")
        return self


class ProofingPatch(BaseModel):
    """Only what is sent changes. The photos a proofing covers cannot be changed afterwards."""

    model_config = ConfigDict(extra="forbid")
    title: Title | None = None
    instructions: Instructions | None = None
    min_select: int | None = Field(default=None, ge=1, le=100_000)
    max_select: int | None = Field(default=None, ge=1, le=100_000)
    deadline_at: datetime | None = None  # a time in the past closes selection now
    can_download: bool | None = None
    download_quality: Literal["web", "original"] | None = None
    link_expires_at: datetime | None = None
    auto_remind: bool | None = None

    _tz = field_validator("deadline_at", "link_expires_at")(_aware)


class ClientIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: ClientName
    email: EmailStr | None = None  # used only when the studio sends the link (or asked for reminders)
    phone: str | None = Field(default=None, max_length=24)
    kind: Literal["invite", "password"] = "invite"
    password: str | None = Field(default=None, max_length=128)
    # 22.7: a second person on this client's selection (a couple, a family): their own link, the same marks
    joint_with: uuid.UUID | None = None


class ContactIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    email: EmailStr | None = None
    phone: str | None = Field(default=None, max_length=24)


class SendIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    channel: Literal["email", "sms", "whatsapp"]
    kind: Literal["invite", "reminder"] = "invite"


class SendOut(BaseModel):
    result: str  # queued | not_configured | invalid_address | too_soon | suppressed | over_allowance | …
    message: str


class ReopenIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    note: ReopenNote | None = None


class CountsOut(BaseModel):
    selected: int = 0
    maybe: int = 0
    rejected: int = 0
    favorites: int = 0
    noted: int = 0


class ClientOut(BaseModel):
    id: uuid.UUID
    proofing_id: uuid.UUID
    name: str
    joint_with: uuid.UUID | None = None  # shares this client's selection
    joint_with_name: str | None = None
    email: str | None
    phone: str | None
    reminded_at: datetime | None
    state: str  # open | submitted | approved
    display_state: str  # not_opened | in_progress | reopened | submitted | approved
    round: int
    lock_reason: str | None  # submitted | approved | deadline_passed | None
    grant_id: uuid.UUID | None
    link: str  # active | ended | expired | none
    counts: CountsOut
    needed: int | None  # more photos needed before they may submit
    percent: int | None  # progress towards the minimum
    opened_at: datetime | None
    last_activity_at: datetime | None
    submitted_at: datetime | None
    approved_at: datetime | None
    reopened_at: datetime | None
    reopen_note: str | None
    client_note: str | None


class ClientCreated(ClientOut):
    # The secret appears here and NOWHERE else: only its hash is stored. Lose it => replace the link.
    token: str
    path: str
    url: str


class ProofingOut(BaseModel):
    id: uuid.UUID
    event_id: uuid.UUID
    title: str
    instructions: str | None
    album_id: uuid.UUID | None
    album_title: str | None
    collection_id: uuid.UUID | None
    collection_title: str | None
    min_select: int | None
    max_select: int | None
    deadline_at: datetime | None
    deadline_passed: bool
    can_download: bool
    download_quality: str
    link_expires_at: datetime | None
    auto_remind: bool
    created_at: datetime
    total_photos: int  # the photos the clients can choose from
    clients: list[ClientOut]
    completion_percent: int | None  # clients who submitted or were approved, of those invited


# ---- loading and building ---------------------------------------------------------------------
def _not_found() -> HTTPException:
    return HTTPException(status.HTTP_404_NOT_FOUND, "Proofing not found")


def _load(db, user, proofing_id: uuid.UUID, need: str) -> tuple[Proofing, object]:
    """The proofing and its event, authorised like the event (404 for anyone who may not see it)."""
    p = db.get(Proofing, proofing_id)
    if p is None:
        raise _not_found()
    event = load_event(db, user, p.event_id, need=need)
    return p, event


def _plan(db, event) -> None:
    """22.5: making and changing proofing needs the plan to include it; reading and stopping do not."""
    entitlements.require_feature(db, db.get(Organization, event.org_id), "proofing")


def _load_client(db, p: Proofing, client_id: uuid.UUID) -> ProofClient:
    c = db.get(ProofClient, client_id)
    if c is None or c.proofing_id != p.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Client not found")
    return c


def _link_state(g: AccessGrant | None, now: datetime) -> str:
    if g is None:
        return "none"
    if g.revoked_at is not None:
        return "ended"
    if g.expires_at is not None and g.expires_at <= now:
        return "expired"
    return "active"


def _client_outs(db, p: Proofing, clients: list[ProofClient]) -> list[ClientOut]:
    now = datetime.now(UTC)
    grants = {
        g.id: g
        for g in db.scalars(
            select(AccessGrant).where(AccessGrant.id.in_([c.grant_id for c in clients if c.grant_id]))
        )
    }
    primaries = {c.id: c for c in clients if not c.joint_with}
    for c in clients:
        if c.joint_with and c.joint_with not in primaries:
            primaries[c.joint_with] = db.get(ProofClient, c.joint_with)  # type: ignore[assignment]
    counts = rules.counts_for(db, p, [pid for pid in primaries])
    out = []
    for mine in clients:
        c = primaries.get(mine.joint_with, mine) if mine.joint_with else mine  # a second person shows the shared selection
        k = counts.get(c.id, rules.Counts())
        marks = k.selected + k.maybe + k.rejected + k.favorites + k.noted
        out.append(
            ClientOut(
                id=mine.id,
                proofing_id=c.proofing_id,
                name=mine.name,
                joint_with=mine.joint_with,
                joint_with_name=c.name if mine.joint_with else None,
                email=mine.email,
                phone=mine.phone,
                reminded_at=mine.reminded_at,
                state=c.state,
                display_state=rules.display_state(c, marks),
                round=c.round,
                lock_reason=rules.lock_reason(p, c, now),
                grant_id=mine.grant_id,
                link=_link_state(grants.get(mine.grant_id), now),
                counts=CountsOut(
                    selected=k.selected,
                    maybe=k.maybe,
                    rejected=k.rejected,
                    favorites=k.favorites,
                    noted=k.noted,
                ),
                needed=rules.needed(p, k.selected),
                percent=rules.percent(p, k.selected),
                opened_at=c.opened_at,
                last_activity_at=c.last_activity_at,
                submitted_at=c.submitted_at,
                approved_at=c.approved_at,
                reopened_at=c.reopened_at,
                reopen_note=c.reopen_note,
                client_note=c.client_note,
            )
        )
    return out


def _clients_of(db, p: Proofing, *, people: bool = False) -> list[ProofClient]:
    """Every client of the proofing. `people=True`: only those who own a selection (the review and the
    exports count a couple once)."""
    q = select(ProofClient).where(ProofClient.proofing_id == p.id)
    if people:
        q = q.where(ProofClient.joint_with.is_(None))
    return list(db.scalars(q.order_by(ProofClient.created_at, ProofClient.id)))


def _out(db, p: Proofing) -> ProofingOut:
    clients = _client_outs(db, p, _clients_of(db, p))
    people = [c for c in clients if not c.joint_with]  # a second person on a selection is not another decision
    done = sum(1 for c in people if c.state in ("submitted", "approved"))
    return ProofingOut(
        id=p.id,
        event_id=p.event_id,
        title=p.title,
        instructions=p.instructions,
        album_id=p.album_id,
        album_title=db.scalar(select(Album.title).where(Album.id == p.album_id))
        if p.album_id
        else None,
        collection_id=p.collection_id,
        collection_title=db.scalar(select(Collection.title).where(Collection.id == p.collection_id))
        if p.collection_id
        else None,
        min_select=p.min_select,
        max_select=p.max_select,
        deadline_at=p.deadline_at,
        deadline_passed=rules.deadline_passed(p),
        can_download=p.can_download,
        download_quality=p.download_quality,
        link_expires_at=p.link_expires_at,
        auto_remind=p.auto_remind,
        created_at=p.created_at,
        total_photos=rules.total_photos(db, p),
        clients=clients,
        completion_percent=round(done * 100 / len(people)) if people else None,
    )


def _audit(db, p: Proofing, user, action: str, **meta) -> None:
    # what happened and to which proofing: never titles, names, notes or file names
    audit(
        db,
        action,
        org_id=p.org_id,
        event_id=p.event_id,
        actor=user.id,
        object_type="proofing",
        object_id=p.id,
        **meta,
    )


# ---- proofings --------------------------------------------------------------------------------
@router.get("/events/{event_id}/proofings", response_model=list[ProofingOut])
def list_proofings(event_id: uuid.UUID, user: CurrentUser, db: DbSession) -> list[ProofingOut]:
    event = load_event(db, user, event_id, need="proofing.view")
    rows = db.scalars(
        select(Proofing).where(Proofing.event_id == event.id).order_by(Proofing.created_at.desc())
    )
    return [_out(db, p) for p in rows]


@router.post(
    "/events/{event_id}/proofings", response_model=ProofingOut, status_code=status.HTTP_201_CREATED
)
def create_proofing(
    event_id: uuid.UUID, body: ProofingIn, user: CurrentUser, db: DbSession
) -> ProofingOut:
    event = load_event(db, user, event_id, need="proofing.manage")
    _plan(db, event)
    if event.state != "active":
        raise HTTPException(status.HTTP_409_CONFLICT, "Event is archived")
    now = datetime.now(UTC)
    if body.deadline_at is not None and body.deadline_at <= now:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "The deadline is in the past")
    if body.link_expires_at is not None and body.link_expires_at <= now:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "The link expiry is in the past")
    if body.album_id and not db.scalar(
        select(Album.id).where(Album.id == body.album_id, Album.event_id == event.id)
    ):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Album not found")
    if body.collection_id and not db.scalar(
        select(Collection.id).where(
            Collection.id == body.collection_id, Collection.event_id == event.id
        )
    ):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Collection not found")
    existing = db.scalar(select(func.count()).select_from(Proofing).where(Proofing.event_id == event.id))
    if (existing or 0) >= rules.MAX_PROOFINGS_PER_EVENT:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            f"At most {rules.MAX_PROOFINGS_PER_EVENT} proofings per event",
        )
    p = Proofing(
        org_id=event.org_id,
        event_id=event.id,
        title=body.title,
        instructions=body.instructions or None,
        album_id=body.album_id,
        collection_id=body.collection_id,
        min_select=body.min_select,
        max_select=body.max_select,
        deadline_at=body.deadline_at,
        can_download=body.can_download,
        download_quality=body.download_quality,
        link_expires_at=body.link_expires_at,
        auto_remind=body.auto_remind,
        created_by=user.id,
    )
    db.add(p)
    db.flush()
    _audit(db, p, user, "proofing.create")
    db.commit()
    return _out(db, p)


@router.get("/proofings/{proofing_id}", response_model=ProofingOut)
def get_proofing(proofing_id: uuid.UUID, user: CurrentUser, db: DbSession) -> ProofingOut:
    p, _ = _load(db, user, proofing_id, "proofing.view")
    return _out(db, p)


@router.patch("/proofings/{proofing_id}", response_model=ProofingOut)
def update_proofing(
    proofing_id: uuid.UUID, body: ProofingPatch, user: CurrentUser, db: DbSession
) -> ProofingOut:
    p, event = _load(db, user, proofing_id, "proofing.manage")
    # closing a selection early is stopping something, which is always allowed
    stopping = body.model_fields_set == {"deadline_at"} and body.deadline_at is not None and body.deadline_at <= datetime.now(UTC)
    if not stopping:
        _plan(db, event)
    data = body.model_dump(exclude_unset=True)
    if data.get("title", "x") is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "A proofing needs a title")
    for flag in ("can_download", "download_quality", "auto_remind"):
        if flag in data and data[flag] is None:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, f"{flag} cannot be empty")
    now = datetime.now(UTC)
    if data.get("link_expires_at") is not None and data["link_expires_at"] <= now:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "The link expiry is in the past")
    lo = data.get("min_select", p.min_select)
    hi = data.get("max_select", p.max_select)
    if lo and hi and lo > hi:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, "The minimum cannot be more than the maximum"
        )
    if "instructions" in data:
        data["instructions"] = data["instructions"] or None
    for k, v in data.items():
        setattr(p, k, v)
    # the links already handed out follow the proofing's download and expiry rules
    grant_ids = select(ProofClient.grant_id).where(
        ProofClient.proofing_id == p.id, ProofClient.grant_id.is_not(None)
    )
    follow = {k: data[k] for k in ("can_download", "download_quality") if k in data}
    if "link_expires_at" in data:
        follow["expires_at"] = data["link_expires_at"]
    if follow:
        db.execute(
            update(AccessGrant)
            .where(AccessGrant.id.in_(grant_ids), AccessGrant.revoked_at.is_(None))
            .values(**follow)
        )
    _audit(db, p, user, "proofing.update", fields=sorted(data))
    db.commit()
    return _out(db, p)


@router.delete("/proofings/{proofing_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_proofing(
    proofing_id: uuid.UUID, user: CurrentUser, db: DbSession, storage: Storage
) -> None:
    """Remove the proofing and every client's selection. The links made for its clients end first,
    recorded like any revoked link."""
    p, _ = _load(db, user, proofing_id, "proofing.manage")
    leftovers: list = []
    for c in _clients_of(db, p):
        g = db.get(AccessGrant, c.grant_id) if c.grant_id else None
        if g is not None:
            leftovers += _revoke(db, g, user, audit_action="grant.revoke", reason="proofing_deleted")
    _audit(db, p, user, "proofing.delete")
    db.flush()
    db.delete(p)
    db.commit()
    tombstones.run_and_commit(db, storage, leftovers)


# ---- clients ----------------------------------------------------------------------------------
@router.post(
    "/proofings/{proofing_id}/clients",
    response_model=ClientCreated,
    status_code=status.HTTP_201_CREATED,
)
def add_client(
    proofing_id: uuid.UUID, body: ClientIn, user: CurrentUser, db: DbSession
) -> ClientCreated:
    """Invite one client: a private link of their own (shown once) and an empty selection."""
    p, event = _load(db, user, proofing_id, "proofing.manage")
    if event.state != "active":
        raise HTTPException(status.HTTP_409_CONFLICT, "Event is archived")
    count = db.scalar(select(func.count()).select_from(ProofClient).where(ProofClient.proofing_id == p.id))
    if (count or 0) >= rules.MAX_CLIENTS_PER_PROOFING:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            f"At most {rules.MAX_CLIENTS_PER_PROOFING} clients per proofing",
        )
    if p.link_expires_at is not None and p.link_expires_at <= datetime.now(UTC):
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "The proofing's link expiry has passed: set a new one first",
        )
    first = None
    if body.joint_with is not None:
        first = db.get(ProofClient, body.joint_with)
        if first is None or first.proofing_id != p.id:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Client not found")
        if first.joint_with is not None:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Add them to the first person, who owns the selection")
        sharing = db.scalar(select(func.count()).select_from(ProofClient).where(ProofClient.joint_with == first.id)) or 0
        if sharing >= rules.MAX_SHARING_PER_SELECTION:
            raise HTTPException(
                status.HTTP_409_CONFLICT, f"At most {rules.MAX_SHARING_PER_SELECTION + 1} people can share one selection"
            )
    grant, token = build_grant(
        db,
        event,
        user,
        kind=body.kind,
        label=f"Proofing: {p.title} - {body.name}"[:100],
        album_id=p.album_id,
        collection_id=p.collection_id,
        can_download=p.can_download,
        download_quality=p.download_quality,
        expires_at=p.link_expires_at,
        password=body.password,
    )
    c = ProofClient(
        org_id=p.org_id,
        event_id=p.event_id,
        proofing_id=p.id,
        name=body.name,
        joint_with=first.id if first else None,
        email=str(body.email).lower() if body.email else None,
        phone=_phone(body.phone),
        grant_id=grant.id,
    )
    if first is not None:
        c.state, c.round = first.state, first.round
    db.add(c)
    db.flush()
    _audit(db, p, user, "proofing.client_add", client_id=str(c.id), kind=body.kind, shared=first is not None)
    db.commit()
    path = f"/g/{token}"
    return ClientCreated(
        **_client_outs(db, p, [c])[0].model_dump(),
        token=token,
        path=path,
        url=get_settings().public_url.rstrip("/") + path,
    )


def _phone(raw: str | None) -> str | None:
    if not (raw or "").strip():
        return None
    phone = addresses.normalize_phone(raw)
    if phone is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "That mobile number is not valid")
    return phone


@router.patch("/proofings/{proofing_id}/clients/{client_id}", response_model=ClientOut)
def edit_client_contact(
    proofing_id: uuid.UUID, client_id: uuid.UUID, body: ContactIn, user: CurrentUser, db: DbSession
) -> ClientOut:
    p, event = _load(db, user, proofing_id, "proofing.manage")
    _plan(db, event)
    c = _load_client(db, p, client_id)
    data = body.model_dump(exclude_unset=True)
    if "email" in data:
        c.email = str(data["email"]).lower() if data["email"] else None
    if "phone" in data:
        c.phone = _phone(data["phone"])
    _audit(db, p, user, "proofing.client_contact", client_id=str(c.id))
    db.commit()
    return _client_outs(db, p, [c])[0]


RESULTS = {
    "queued": "Sent for delivery.",
    "not_configured": "That way of sending is not set up on this server. Copy the link and send it yourself.",
    "invalid_address": "That address or number is not valid.",
    "too_soon": "The same message was sent a few minutes ago.",
    "suppressed": "This address asked us to stop, or could not be reached before.",
    "over_allowance": "This month's SMS and WhatsApp messages on your plan are used up.",
}


@router.post("/proofings/{proofing_id}/clients/{client_id}/send", response_model=SendOut)
def send_to_client(
    proofing_id: uuid.UUID, client_id: uuid.UUID, body: SendIn, user: CurrentUser, db: DbSession
) -> SendOut:
    """The studio asks us to send this client their own link (P16-1)."""
    p, event = _load(db, user, proofing_id, "proofing.manage")
    _plan(db, event)
    if event.state != "active":
        raise HTTPException(status.HTTP_409_CONFLICT, "Event is archived")
    c = _load_client(db, p, client_id)
    enforce(db, "message.send", f"user:{user.id}")
    try:
        result = proofing_messages.send(db, p, c, body.channel, reminder=body.kind == "reminder")
    except proofing_messages.CannotSend as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, {"code": exc.code, "message": exc.message}) from None
    if result == "queued":
        _audit(db, p, user, "proofing.client_message", client_id=str(c.id), channel=body.channel)
    db.commit()
    return SendOut(result=result, message=RESULTS.get(result, "The message was not sent."))


@router.delete("/proofings/{proofing_id}/clients/{client_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_client(
    proofing_id: uuid.UUID,
    client_id: uuid.UUID,
    user: CurrentUser,
    db: DbSession,
    storage: Storage,
) -> None:
    """Remove a client and their selection; their link ends at once."""
    p, _ = _load(db, user, proofing_id, "proofing.manage")
    c = _load_client(db, p, client_id)
    leftovers: list = []
    for gone in [c, *db.scalars(select(ProofClient).where(ProofClient.joint_with == c.id))]:  # their partners' links end too
        g = db.get(AccessGrant, gone.grant_id) if gone.grant_id else None
        if g is not None:
            leftovers += _revoke(db, g, user, audit_action="grant.revoke", reason="proofing_client_removed")
    _audit(db, p, user, "proofing.client_remove", client_id=str(c.id))
    db.flush()
    db.delete(c)
    db.commit()
    tombstones.run_and_commit(db, storage, leftovers)


@router.post("/proofings/{proofing_id}/clients/{client_id}/approve", response_model=ClientOut)
def approve_client(
    proofing_id: uuid.UUID, client_id: uuid.UUID, user: CurrentUser, db: DbSession
) -> ClientOut:
    p, _ = _load(db, user, proofing_id, "proofing.manage")
    c = rules.primary_of(db, _load_client(db, p, client_id))
    rules.approve(db, c, user.id)
    _audit(db, p, user, "proofing.approve", client_id=str(c.id), round=c.round)
    db.commit()
    return _client_outs(db, p, [c])[0]


@router.post("/proofings/{proofing_id}/clients/{client_id}/reopen", response_model=ClientOut)
def reopen_client(
    proofing_id: uuid.UUID,
    client_id: uuid.UUID,
    user: CurrentUser,
    db: DbSession,
    body: ReopenIn | None = None,
) -> ClientOut:
    p, event = _load(db, user, proofing_id, "proofing.manage")
    _plan(db, event)
    c = rules.primary_of(db, _load_client(db, p, client_id))
    rules.reopen(db, c, user.id, (body.note if body else None) or None)
    _audit(db, p, user, "proofing.reopen", client_id=str(c.id), round=c.round)
    db.commit()
    return _client_outs(db, p, [c])[0]


class RoundPhoto(BaseModel):
    asset_id: uuid.UUID
    filename: str  # the name it had when it was submitted
    current_filename: str | None  # None = the photo is gone
    available: bool  # false = hidden, deleted or moved out of the proofing since
    renamed_since_submission: bool
    note: str | None
    thumb_url: str | None


class RoundOut(BaseModel):
    round: int
    submitted_at: datetime
    selected_count: int
    client_note: str | None
    resolution: str | None  # approved | reopened | None (still waiting for the studio)
    resolved_at: datetime | None
    photos: list[RoundPhoto]


@router.get("/proofings/{proofing_id}/clients/{client_id}/rounds", response_model=list[RoundOut])
def earlier_rounds(proofing_id: uuid.UUID, client_id: uuid.UUID, user: CurrentUser, db: DbSession) -> list[RoundOut]:
    """Every selection this client submitted, newest first, exactly as it was then (P16-8)."""
    p, _ = _load(db, user, proofing_id, "proofing.view")
    c = rules.primary_of(db, _load_client(db, p, client_id))
    subs = list(
        db.scalars(select(ProofSubmission).where(ProofSubmission.client_id == c.id).order_by(ProofSubmission.round.desc()))
    )
    ids = {uuid.UUID(s["asset_id"]) for sub in subs for s in sub.snapshot}
    live = {a.id: a for a in db.scalars(select(MediaAsset).where(MediaAsset.id.in_(ids)))} if ids else {}
    available = set(db.scalars(select(MediaAsset.id).where(MediaAsset.id.in_(ids), *rules.scope_clauses(p)))) if ids else set()
    out = []
    for sub in subs:
        photos = []
        for s in sub.snapshot:
            aid = uuid.UUID(s["asset_id"])
            a = live.get(aid)
            photos.append(
                RoundPhoto(
                    asset_id=aid,
                    filename=s["filename"],
                    current_filename=a.original_filename if a else None,
                    available=aid in available,
                    renamed_since_submission=bool(a) and a.original_filename != s["filename"],
                    note=s.get("note"),
                    thumb_url=f"/api/assets/{aid}/thumb" if aid in available else None,
                )
            )
        out.append(
            RoundOut(
                round=sub.round, submitted_at=sub.submitted_at, selected_count=sub.selected_count,
                client_note=sub.client_note, resolution=sub.resolution, resolved_at=sub.resolved_at, photos=photos,
            )
        )
    return out


# ---- review -----------------------------------------------------------------------------------
class ReviewMark(BaseModel):
    client_id: uuid.UUID
    client_name: str
    choice: str | None
    favorite: bool
    note: str | None


class ReviewItem(BaseModel):
    asset_id: uuid.UUID
    filename: str
    thumb_url: str
    available: bool  # false = hidden, deleted or moved out of the proofing since it was chosen
    renamed_since_submission: bool
    album: str | None
    marks: list[ReviewMark]


class ReviewPage(BaseModel):
    total: int
    items: list[ReviewItem]
    clients: list[dict]


Choice = Literal[
    "selected", "maybe", "rejected", "favorite", "noted", "all", "selected_all", "unavailable"
]


def _client_scope(db, p: Proofing, client: str) -> list[ProofClient]:
    clients = _clients_of(db, p, people=True)
    if client == "all":
        return clients
    try:
        wanted = uuid.UUID(client)
    except ValueError:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Client not found") from None
    picked = [c for c in clients if c.id == wanted]
    if not picked:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Client not found")
    return picked


def _like(text: str) -> str:
    return "%" + re.sub(r"([\\%_])", r"\\\1", text) + "%"


@router.get("/proofings/{proofing_id}/review", response_model=ReviewPage)
def review(
    proofing_id: uuid.UUID,
    user: CurrentUser,
    db: DbSession,
    client: str = "all",
    choice: Choice = "selected",
    q: Annotated[str | None, Query(max_length=100)] = None,
    limit: int = 60,
    offset: int = 0,
) -> ReviewPage:
    """What the chosen client (or all of them) marked, photo by photo."""
    p, _ = _load(db, user, proofing_id, "proofing.view")
    limit = max(1, min(limit, 200))
    offset = max(0, offset)
    clients = _client_scope(db, p, client)
    ids = [c.id for c in clients]
    sel = ProofSelection
    where = [sel.client_id.in_(ids)]
    if choice in ("selected", "maybe", "rejected"):
        where.append(sel.choice == choice)
    elif choice == "selected_all":
        where.append(sel.choice == "selected")
    elif choice == "favorite":
        where.append(sel.favorite.is_(True))
    elif choice == "noted":
        where.append(sel.note.is_not(None))
    elif choice == "unavailable":
        where.append(not_(and_(*rules.scope_clauses(p))))
    if q:
        where.append(MediaAsset.original_filename.ilike(_like(q), escape="\\"))
    base = select(MediaAsset.id).join(sel, sel.asset_id == MediaAsset.id).where(*where).group_by(MediaAsset.id)
    if choice == "selected_all":
        base = base.having(func.count() == len(ids))
    total = db.scalar(select(func.count()).select_from(base.subquery())) or 0
    page = list(
        db.scalars(
            base.order_by(func.min(MediaAsset.original_filename), MediaAsset.id)
            .limit(limit)
            .offset(offset)
        )
    )
    items: list[ReviewItem] = []
    if page:
        assets = {
            a.id: (a, album)
            for a, album in db.execute(
                select(MediaAsset, Album.title)
                .outerjoin(Album, Album.id == MediaAsset.album_id)
                .where(MediaAsset.id.in_(page))
            )
        }
        available = set(
            db.scalars(select(MediaAsset.id).where(MediaAsset.id.in_(page), *rules.scope_clauses(p)))
        )
        names = {c.id: c.name for c in clients}
        marks: dict[uuid.UUID, list[ReviewMark]] = {}
        for m in db.scalars(
            select(sel).where(sel.client_id.in_(ids), sel.asset_id.in_(page)).order_by(sel.client_id)
        ):
            marks.setdefault(m.asset_id, []).append(
                ReviewMark(
                    client_id=m.client_id,
                    client_name=names[m.client_id],
                    choice=m.choice,
                    favorite=m.favorite,
                    note=m.note,
                )
            )
        frozen: dict[str, str] = {}
        if len(clients) == 1 and clients[0].state in ("submitted", "approved"):
            sub = rules.latest_submission(db, clients[0].id)
            frozen = {s["asset_id"]: s["filename"] for s in (sub.snapshot if sub else [])}
        for aid in page:
            a, album = assets[aid]
            items.append(
                ReviewItem(
                    asset_id=aid,
                    filename=a.original_filename,
                    thumb_url=f"/api/assets/{aid}/thumb",
                    available=aid in available,
                    renamed_since_submission=str(aid) in frozen
                    and frozen[str(aid)] != a.original_filename,
                    album=album,
                    marks=marks.get(aid, []),
                )
            )
    return ReviewPage(
        total=total, items=items, clients=[{"id": c.id, "name": c.name} for c in clients]
    )


# ---- export -----------------------------------------------------------------------------------
Include = Literal["selected", "maybe", "rejected", "favorites", "noted", "all"]
Format = Literal["csv", "filenames", "lightroom"]


def _export_rows(db, p: Proofing, client: str, include: str) -> list[dict]:
    clients = _client_scope(db, p, client)
    if not clients:
        return []
    sel = ProofSelection
    where = [sel.client_id.in_([c.id for c in clients])]
    if include in ("selected", "maybe", "rejected"):
        where.append(sel.choice == include)
    elif include == "favorites":
        where.append(sel.favorite.is_(True))
    elif include == "noted":
        where.append(sel.note.is_not(None))
    rows = db.execute(
        select(
            sel,
            ProofClient.name,
            ProofClient.state,
            MediaAsset.original_filename,
            MediaAsset.captured_at,
            Album.title,
            Folder.name,
        )
        .join(ProofClient, ProofClient.id == sel.client_id)
        .join(MediaAsset, MediaAsset.id == sel.asset_id)
        .outerjoin(Album, Album.id == MediaAsset.album_id)
        .outerjoin(Folder, Folder.id == MediaAsset.folder_id)
        .where(*where)
        .order_by(MediaAsset.original_filename, MediaAsset.id, ProofClient.name)
    ).all()
    # still available = still inside what the proofing's links can show (not hidden, trashed, moved out)
    chosen = {r[0].asset_id for r in rows}
    ok_ids = (
        set(
            db.scalars(
                select(MediaAsset.id).where(MediaAsset.id.in_(chosen), *rules.scope_clauses(p))
            )
        )
        if chosen
        else set()
    )
    return [
        {
            "client_name": cname,
            "state": state,
            "choice": s.choice,
            "favorite": s.favorite,
            "note": s.note,
            "asset_id": s.asset_id,
            "filename": fname,
            "captured_at": captured,
            "updated_at": s.updated_at,
            "album": album,
            "folder": folder,
            "available": s.asset_id in ok_ids,
        }
        for s, cname, state, fname, captured, album, folder in rows
    ]


def _ext_default(fmt: str, ext: bool | None) -> bool:
    return ext if ext is not None else fmt == "filenames"


@router.get("/proofings/{proofing_id}/export/check")
def export_check(
    proofing_id: uuid.UUID,
    user: CurrentUser,
    db: DbSession,
    format: Format = "lightroom",
    client: str = "all",
    include: Include = "selected",
    ext: bool | None = None,
) -> dict:
    """What to know before downloading a list: duplicates, spaces, commas, photos no longer available."""
    p, _ = _load(db, user, proofing_id, "proofing.view")
    rows = _export_rows(db, p, client, include)
    return exporter.check(rows, ext=_ext_default(format, ext))


@router.get("/proofings/{proofing_id}/export")
def export(
    proofing_id: uuid.UUID,
    user: CurrentUser,
    db: DbSession,
    format: Format = "csv",
    client: str = "all",
    include: Include = "selected",
    ext: bool | None = None,
) -> Response:
    """The selection as a file, built now and never stored."""
    p, _ = _load(db, user, proofing_id, "proofing.view")
    rows = _export_rows(db, p, client, include)
    use_ext = _ext_default(format, ext)
    if format == "csv":
        body, media, suffix = exporter.csv_bytes(rows), "text/csv; charset=utf-8", "csv"
    else:
        names = exporter.listed_names(rows, ext=use_ext)
        body = exporter.lines(names) if format == "filenames" else exporter.lightroom_line(names)
        media, suffix = "text/plain; charset=utf-8", "txt"
    slug = re.sub(r"[^a-z0-9]+", "-", p.title.lower()).strip("-")[:40] or "proofing"
    _audit(
        db,
        p,
        user,
        "proofing.export",
        format=format,
        include=include,
        scope="all" if client == "all" else "one",
        rows=len(rows),
    )
    db.commit()
    return Response(
        content=body,
        media_type=media,
        headers={
            "Content-Disposition": f'attachment; filename="{slug}-{format}.{suffix}"',
            "Cache-Control": "no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )
