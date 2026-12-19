"""Photographer-side management of guest access links ("grants")."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field, StringConstraints, field_validator
from sqlalchemy import delete, func, select, update

from app import alerts, analytics, exports, guest_otp, register, tombstones
from app import collections as collection_sets
from app.audit import audit
from app.billing import entitlements
from app.config import get_settings
from app.deps import (
    WRITE_ROLES,
    CurrentUser,
    DbSession,
    load_event,
    load_membership,
    load_scoped,
    require_event_perm,
)
from app.guest_otp import OTP_TTL_SECONDS, issue_staff_challenge, verify_staff_challenge
from app.mailtokens import grant_token, recoverable_grant_token
from app.models import (
    AccessGrant,
    Album,
    Collection,
    ConsentRecord,
    GuestMatch,
    GuestSession,
    MediaAsset,
    Organization,
    ProofClient,
    Proofing,
    User,
)
from app.ratelimit import enforce
from app.security import hash_password, token_hash
from app.storage import get_storage
from app.storage.base import StorageAdapter

router = APIRouter(prefix="/api", tags=["guest-access"])
Storage = Annotated[StorageAdapter, Depends(get_storage)]

Label = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]


class GrantIn(BaseModel):
    kind: Literal["invite", "password"] = "invite"
    label: Label | None = None
    album_id: uuid.UUID | None = None  # None = the whole event
    collection_id: uuid.UUID | None = None  # a link for ONE collection (not together with an album)
    can_download: bool = False
    can_upload: bool = False  # Phase 27.1: guests may add photos (held for approval)
    # what a download gives the guest: the web-size photo (with the event's watermark, if any) or
    # the full-resolution original with its metadata (GPS, camera serial...) cut out
    download_quality: Literal["web", "original"] = "web"
    expires_at: datetime | None = None
    password: str | None = Field(default=None, max_length=128)  # required for kind=password
    require_otp: bool = False


class GrantPatch(BaseModel):
    can_download: bool | None = None
    can_upload: bool | None = None
    download_quality: Literal["web", "original"] | None = None
    require_otp: bool | None = None


class GrantOut(BaseModel):
    id: uuid.UUID
    event_id: uuid.UUID
    kind: str
    label: str | None
    album_id: uuid.UUID | None
    collection_id: uuid.UUID | None = None
    asset_id: uuid.UUID | None = None  # a quick-share link for ONE photo
    can_download: bool
    can_upload: bool = False
    download_quality: str
    require_otp: bool = False
    can_reopen: bool = False
    expires_at: datetime | None
    revoked_at: datetime | None
    created_by_name: str | None = None
    revoked_by_name: str | None = None
    revoke_reason: str | None = None
    replaced_by_id: uuid.UUID | None = None
    created_at: datetime
    active_sessions: int = 0
    # Phase 13: usage of this link, counts only (a preview is not a visit; no guest is identified)
    visits: int = 0
    searches: int = 0
    last_visit_at: datetime | None = None
    # Phase 16: this link belongs to a proofing client (manage it on the Proofing tab)
    proofing_title: str | None = None
    proof_client: str | None = None


class GrantCreated(GrantOut):
    token: str
    path: str
    url: str


def _out(
    g: AccessGrant,
    active_sessions: int = 0,
    visits: int = 0,
    searches: int = 0,
    last_visit_at: datetime | None = None,
    *,
    users: dict[uuid.UUID, tuple[str, str]] | None = None,
) -> GrantOut:
    creator = users.get(g.created_by) if users and g.created_by else None
    revoker = users.get(g.revoked_by) if users and g.revoked_by else None
    return GrantOut(
        id=g.id,
        event_id=g.event_id,
        kind=g.kind,
        label=g.label,
        album_id=g.album_id,
        collection_id=g.collection_id,
        asset_id=g.asset_id,
        can_download=g.can_download,
        can_upload=g.can_upload,
        download_quality=g.download_quality,
        require_otp=g.require_otp,
        can_reopen=not g.preview and recoverable_grant_token(g.id, g.token_hash) is not None,
        expires_at=g.expires_at,
        revoked_at=g.revoked_at,
        created_by_name=creator[0] if creator else None,
        revoked_by_name=revoker[0] if revoker else None,
        revoke_reason=g.revoke_reason,
        replaced_by_id=g.replaced_by_id,
        created_at=g.created_at,
        active_sessions=active_sessions,
        visits=visits,
        searches=searches,
        last_visit_at=last_visit_at,
    )


def build_grant(
    db,
    event,
    user,
    *,
    kind: str,
    label: str | None,
    album_id: uuid.UUID | None,
    collection_id: uuid.UUID | None,
    can_download: bool,
    download_quality: str,
    expires_at: datetime | None,
    password: str | None,
    require_otp: bool = False,
    asset_id: uuid.UUID | None = None,
    can_upload: bool = False,
) -> tuple[AccessGrant, str]:
    """Make one secret link (kind rules and password rules in one place). Returns the grant and its
    secret, which exists only here: only its hash is stored. Does not commit."""
    password_hash = None
    if kind == "password":
        minimum = get_settings().min_grant_password_length
        if not password or len(password) < minimum:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT,
                f"A password link needs a password of at least {minimum} characters",
            )
        password_hash = hash_password(password)
    elif password:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, "password is only for kind=password"
        )
    grant_id = uuid.uuid4()
    token = grant_token(grant_id)
    grant = AccessGrant(
        id=grant_id,
        org_id=event.org_id,
        event_id=event.id,
        album_id=album_id,
        collection_id=collection_id,
        asset_id=asset_id,
        kind=kind,
        label=label,
        token_hash=token_hash(token),
        password_hash=password_hash,
        can_download=can_download,
        can_upload=can_upload,
        download_quality=download_quality,
        require_otp=require_otp,
        expires_at=expires_at,
        created_by=user.id,
    )
    db.add(grant)
    db.flush()
    return grant, token


def _not_suspended(db, org_id: uuid.UUID) -> None:
    org = db.get(Organization, org_id)
    if org is not None:
        try:
            entitlements.require_not_suspended(org)
        except entitlements.PlanLimit as exc:
            raise exc.http() from None


@router.post(
    "/events/{event_id}/grants", response_model=GrantCreated, status_code=status.HTTP_201_CREATED
)
def create_grant(
    event_id: uuid.UUID, body: GrantIn, user: CurrentUser, db: DbSession
) -> GrantCreated:
    event = load_event(db, user, event_id, need="links.create")
    if body.can_download:
        require_event_perm(db, user, event, "links.download_toggle")
    if body.require_otp:
        require_event_perm(db, user, event, "links.otp_toggle")
        _need_codes()
    settings = get_settings()
    if event.state != "active":
        raise HTTPException(status.HTTP_409_CONFLICT, "Event is archived")
    _not_suspended(db, event.org_id)  # Phase 22: a suspended workspace makes no new links
    if body.expires_at is not None:
        if body.expires_at.tzinfo is None:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT, "expires_at needs a time zone (e.g. ...Z)"
            )
        if body.expires_at <= datetime.now(UTC):
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "expires_at is in the past")
    if body.album_id and not db.scalar(
        select(Album.id).where(Album.id == body.album_id, Album.event_id == event.id)
    ):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Album not found")
    if body.album_id is not None and body.collection_id is not None:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, "Choose an album or a collection, not both"
        )
    if body.collection_id and not db.scalar(
        select(Collection.id).where(
            Collection.id == body.collection_id, Collection.event_id == event.id
        )
    ):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Collection not found")
    grant, token = build_grant(
        db,
        event,
        user,
        kind=body.kind,
        label=body.label,
        album_id=body.album_id,
        collection_id=body.collection_id,
        can_download=body.can_download,
        download_quality=body.download_quality,
        expires_at=body.expires_at,
        password=body.password,
        require_otp=body.require_otp,
        can_upload=body.can_upload,
    )
    audit(
        db,
        "grant.create",
        org_id=event.org_id,
        event_id=event.id,
        actor=user.id,
        object_type="grant",
        object_id=grant.id,
        kind=body.kind,
        scoped_to_album=body.album_id is not None,
        scoped_to_collection=body.collection_id is not None,
        can_download=body.can_download,
        can_upload=body.can_upload,
        download_quality=body.download_quality if body.can_download else None,
    )
    db.commit()
    path = f"/g/{token}"
    return GrantCreated(
        **_out(grant).model_dump(),
        token=token,
        path=path,
        url=settings.public_url.rstrip("/") + path,
    )


@router.get("/events/{event_id}/grants", response_model=list[GrantOut])
def list_grants(event_id: uuid.UUID, user: CurrentUser, db: DbSession) -> list[GrantOut]:
    event = load_event(db, user, event_id, need="sharing.manage")
    now = datetime.now(UTC)
    sessions = dict(
        db.execute(
            select(GuestSession.grant_id, func.count())
            .where(
                GuestSession.event_id == event.id,
                GuestSession.revoked_at.is_(None),
                GuestSession.expires_at > now,
            )
            .group_by(GuestSession.grant_id)
        ).all()
    )
    usage = {
        gid: (n, int(found), last)
        for gid, n, found, last in db.execute(
            select(
                GuestSession.grant_id,
                func.count(),
                func.coalesce(func.sum(GuestSession.search_count), 0),
                func.max(GuestSession.created_at),
            )
            .where(GuestSession.event_id == event.id)
            .group_by(GuestSession.grant_id)
        ).all()
    }
    # Phase 18: guest sessions are deleted about a week after they expire, which used to make these
    # numbers shrink. The audit log is never pruned, so the larger of the two is the true count (they
    # count the same visits and searches).
    for gid, (visits, searches, last) in analytics.link_usage(db, event.id).items():
        key = uuid.UUID(gid)
        n0, s0, l0 = usage.get(key, (0, 0, None))
        usage[key] = (max(n0, visits), max(s0, searches), max(filter(None, (l0, last)), default=None))
    grants = list(
        db.scalars(
            select(AccessGrant)
            .where(AccessGrant.event_id == event.id, AccessGrant.preview.is_(False))
            .order_by(AccessGrant.created_at.desc())
        )
    )
    user_ids = {uid for g in grants for uid in (g.created_by, g.revoked_by) if uid is not None}
    users = (
        {
            uid: (name, email)
            for uid, name, email in db.execute(
                select(User.id, User.display_name, User.email).where(User.id.in_(user_ids))
            ).all()
        }
        if user_ids
        else {}
    )
    proof = {
        gid: (title, name)
        for gid, title, name in db.execute(
            select(ProofClient.grant_id, Proofing.title, ProofClient.name)
            .join(Proofing, Proofing.id == ProofClient.proofing_id)
            .where(ProofClient.event_id == event.id, ProofClient.grant_id.is_not(None))
        ).all()
    }
    out = []
    for g in grants:
        o = _out(g, sessions.get(g.id, 0), *usage.get(g.id, (0, 0, None)), users=users)
        if g.id in proof:
            o.proofing_title, o.proof_client = proof[g.id]
        out.append(o)
    return out


def _load_grant(db, user, grant_id: uuid.UUID, need: str = "sharing.manage") -> AccessGrant:
    return load_scoped(db, user, AccessGrant, grant_id, "Link", WRITE_ROLES, need)


def _need_codes() -> None:
    if not guest_otp.available():
        raise HTTPException(status.HTTP_409_CONFLICT, guest_otp.UNAVAILABLE)


@router.patch("/grants/{grant_id}", response_model=GrantOut)
def update_grant(
    grant_id: uuid.UUID,
    body: GrantPatch,
    user: CurrentUser,
    db: DbSession,
) -> GrantOut:
    grant = _load_grant(db, user, grant_id, need="sharing.manage")
    if grant.preview:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Link not found")
    changes = body.model_dump(exclude_unset=True, exclude_none=True)
    if "can_download" in changes or "download_quality" in changes:
        load_membership(db, user, grant.org_id, perm="links.download_toggle")
    if changes.get("can_upload") and grant.asset_id is not None:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, "A one-photo link cannot take uploads"
        )
    if "require_otp" in changes:
        load_membership(db, user, grant.org_id, perm="links.otp_toggle")
    if changes.get("require_otp"):
        _need_codes()
    for k, v in changes.items():
        setattr(grant, k, v)
    if changes:
        audit(
            db,
            "grant.update",
            org_id=grant.org_id,
            event_id=grant.event_id,
            actor=user.id,
            object_type="grant",
            object_id=grant.id,
            fields=sorted(changes),
        )
    db.commit()
    return _out(grant)


class QuickShareIn(BaseModel):
    can_download: bool = False
    download_quality: Literal["web", "original"] = "web"


@router.post("/events/{event_id}/assets/{asset_id}/quick-share", response_model=GrantCreated)
def quick_share(
    event_id: uuid.UUID, asset_id: uuid.UUID, body: QuickShareIn, user: CurrentUser, db: DbSession
) -> GrantCreated:
    """Phase 26.1: a link that opens ONE photo. The event's own access rules (PIN, closing date,
    view only) still apply to it. Asking again for the same photo and the same download choice
    returns the link already made, so repeated taps never pile up links."""
    event = load_event(db, user, event_id, need="links.create")
    if body.can_download:
        require_event_perm(db, user, event, "links.download_toggle")
    if event.state != "active":
        raise HTTPException(status.HTTP_409_CONFLICT, "Event is archived")
    _not_suspended(db, event.org_id)
    asset = db.scalar(
        select(MediaAsset).where(
            MediaAsset.id == asset_id,
            MediaAsset.event_id == event.id,
            MediaAsset.deleted_at.is_(None),
        )
    )
    if asset is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Photo not found")
    if asset.status != "ready" or asset.hidden_at is not None:
        raise HTTPException(
            status.HTTP_409_CONFLICT, "Only a processed photo that is not hidden can be shared"
        )
    if db.scalar(
        select(MediaAsset.id).where(MediaAsset.id == asset.id, collection_sets.in_private(event.id))
    ):
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "This photo is in a private set. Share that set with its own link instead.",
        )
    now = datetime.now(UTC)
    existing = db.scalars(
        select(AccessGrant)
        .where(
            AccessGrant.event_id == event.id,
            AccessGrant.asset_id == asset.id,
            AccessGrant.preview.is_(False),
            AccessGrant.revoked_at.is_(None),
            AccessGrant.can_download.is_(body.can_download),
            AccessGrant.download_quality == body.download_quality,
        )
        .order_by(AccessGrant.created_at.desc())
    ).all()
    for g in existing:
        if g.expires_at is not None and g.expires_at <= now:
            continue
        token = recoverable_grant_token(g.id, g.token_hash)
        if token is not None:
            path = f"/g/{token}"
            return GrantCreated(
                **_out(g).model_dump(),
                token=token,
                path=path,
                url=get_settings().public_url.rstrip("/") + path,
            )
    grant, token = build_grant(
        db,
        event,
        user,
        kind="invite",
        label=f"Photo: {asset.original_filename}"[:100],
        album_id=None,
        collection_id=None,
        asset_id=asset.id,
        can_download=body.can_download,
        download_quality=body.download_quality,
        expires_at=None,
        password=None,
    )
    audit(
        db,
        "grant.create",
        org_id=event.org_id,
        event_id=event.id,
        actor=user.id,
        object_type="grant",
        object_id=grant.id,
        kind="invite",
        scoped_to_photo=True,
        can_download=body.can_download,
        download_quality=body.download_quality if body.can_download else None,
    )
    db.commit()
    path = f"/g/{token}"
    return GrantCreated(
        **_out(grant).model_dump(),
        token=token,
        path=path,
        url=get_settings().public_url.rstrip("/") + path,
    )


@router.get("/grants/{grant_id}/share", response_model=GrantCreated)
def reveal_grant_share(grant_id: uuid.UUID, user: CurrentUser, db: DbSession) -> GrantCreated:
    """Re-open an active link's URL and QR code without replacing it or disconnecting guests."""
    grant = _load_grant(db, user, grant_id, need="links.qr")
    if grant.preview:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Link not found")
    if grant.revoked_at is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, "This link has been revoked.")
    if grant.expires_at is not None and grant.expires_at <= datetime.now(UTC):
        raise HTTPException(status.HTTP_409_CONFLICT, "This link has expired.")
    token = recoverable_grant_token(grant.id, grant.token_hash)
    if token is None:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            {
                "code": "legacy_unrecoverable",
                "message": "This older link cannot be viewed again. Use Replace & QR once to upgrade it.",
            },
        )
    audit(
        db,
        "grant.reveal",
        org_id=grant.org_id,
        event_id=grant.event_id,
        actor=user.id,
        object_type="grant",
        object_id=grant.id,
    )
    db.commit()
    path = f"/g/{token}"
    return GrantCreated(
        **_out(grant).model_dump(),
        token=token,
        path=path,
        url=get_settings().public_url.rstrip("/") + path,
    )


def _revoke(
    db,
    grant: AccessGrant,
    user,
    audit_action: str = "grant.revoke",
    revoke_reason: str | None = None,
    replaced_by_id: uuid.UUID | None = None,
    **audit_meta,
):
    """End a link: every guest session that entered through it stops working at once, the match
    lists those guests had are deleted and their ZIPs expire. Does NOT commit: returns the ZIP
    leftovers for `tombstones.run_and_commit` so the caller can do it in one transaction."""
    now = datetime.now(UTC)
    # D8: written first and durably, outside the database, so a restored older backup cannot make
    # this link valid again (a register outage never blocks a revocation: see append_best_effort)
    register.note(
        db,
        "grant_revoked",
        str(grant.id),
        org_id=grant.org_id,
        event_id=grant.event_id,
        best_effort=True,
    )
    if grant.revoked_at is None:
        grant.revoked_at = now
        grant.revoked_by = getattr(user, "id", None)
        reason_text = revoke_reason or (str(audit_meta["reason"]) if audit_meta.get("reason") else None)
        if reason_text:
            grant.revoke_reason = reason_text[:250]
        if replaced_by_id is not None:
            grant.replaced_by_id = replaced_by_id
    session_ids = select(GuestSession.id).where(GuestSession.grant_id == grant.id)
    active_ended = db.scalar(
        select(func.count())
        .select_from(GuestSession)
        .where(
            GuestSession.grant_id == grant.id,
            GuestSession.revoked_at.is_(None),
            GuestSession.expires_at > now,
        )
    )
    db.execute(
        update(GuestSession)
        .where(GuestSession.grant_id == grant.id, GuestSession.revoked_at.is_(None))
        .values(revoked_at=now)
    )
    db.execute(delete(GuestMatch).where(GuestMatch.guest_session_id.in_(session_ids)))
    leftovers = exports.expire_for_sessions(db, db.scalars(session_ids).all())  # their ZIPs go too
    db.execute(
        update(ConsentRecord)
        .where(
            ConsentRecord.guest_session_id.in_(session_ids), ConsentRecord.withdrawn_at.is_(None)
        )
        .values(withdrawn_at=now)
    )
    alerts.delete_for_grants(db, [grant.id])  # e-mail alert sign-ups made through this link go too
    # ids, codes and counts only: the label and any typed reason live on the link, not in the audit log
    meta = {**audit_meta, "sessions_ended": int(active_ended or 0)}
    audit(
        db,
        audit_action,
        org_id=grant.org_id,
        event_id=grant.event_id,
        actor=getattr(user, "id", None),
        object_type="grant",
        object_id=grant.id,
        **meta,
    )
    return leftovers


class CriticalGrantActionIn(BaseModel):
    confirm_text: str | None = Field(default=None, max_length=120)
    otp_code: str | None = Field(default=None, max_length=12)
    challenge_token: str | None = Field(default=None, max_length=1024)
    reason: str | None = Field(default=None, max_length=250)

    @field_validator("reason")
    @classmethod
    def _clean_reason(cls, v: str | None) -> str | None:
        s = (v or "").strip()
        return s or None


class StaffActionOtpIn(BaseModel):
    action: Literal["revoke", "replace"]


class StaffActionOtpOut(BaseModel):
    channel: Literal["email", "screen"] = "email"
    contact: str
    challenge_token: str
    expires_in: int = OTP_TTL_SECONDS
    test_otp: str | None = None


def _verify_critical_action(
    db, user, grant: AccessGrant, expected_word: Literal["REVOKE", "REPLACE"], body: CriticalGrantActionIn | None
) -> str:
    if body is not None:
        typed = " ".join((body.confirm_text or "").split()).strip().upper()
        if typed == expected_word:
            return "typed_text"
        if body.otp_code and body.challenge_token:
            action: Literal["revoke", "replace"] = "revoke" if expected_word == "REVOKE" else "replace"
            if guest_otp.use(
                db, body.challenge_token,
                lambda: verify_staff_challenge(
                    user.id, grant.id, action, user.email, body.otp_code, body.challenge_token
                ),
            ):
                return "otp"
            raise HTTPException(
                status.HTTP_401_UNAUTHORIZED,
                {"code": "wrong_otp", "message": "That code is wrong or has expired. Please try again."},
            )
    raise HTTPException(
        status.HTTP_422_UNPROCESSABLE_CONTENT,
        {
            "code": "confirmation_required",
            "message": f"Type {expected_word} or verify your account OTP before performing this action.",
        },
    )


@router.post("/grants/{grant_id}/action-otp", response_model=StaffActionOtpOut)
def request_grant_action_otp(
    grant_id: uuid.UUID, body: StaffActionOtpIn, user: CurrentUser, db: DbSession
) -> StaffActionOtpOut:
    """A one-time code instead of typing the word: e-mailed when mail is set up, else shown in test mode."""
    need = "links.replace" if body.action == "replace" else "links.revoke"
    grant = _load_grant(db, user, grant_id, need=need)
    if grant.preview:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Link not found")
    _need_codes()
    enforce(db, "message.code", f"staff:{user.id}")
    code, challenge = issue_staff_challenge(user.id, grant.id, body.action, user.email)
    try:
        sent = guest_otp.deliver(db, user.email, code, who="EventLens")
    except ValueError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from None
    db.commit()
    return StaffActionOtpOut(
        contact=user.email, challenge_token=challenge, channel="email" if sent else "screen",
        test_otp=None if sent else code,
    )


@router.post("/grants/{grant_id}/revoke", status_code=status.HTTP_204_NO_CONTENT)
def revoke_grant_verified(
    grant_id: uuid.UUID,
    body: CriticalGrantActionIn,
    user: CurrentUser,
    db: DbSession,
    storage: Storage,
) -> None:
    """Safeguarded revoke requiring critical confirmation phrase or account OTP, with attribution."""
    grant = _load_grant(db, user, grant_id, need="links.revoke")
    if grant.preview:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Link not found")
    verified_by = _verify_critical_action(db, user, grant, "REVOKE", body)
    leftovers = _revoke(
        db,
        grant,
        user,
        revoke_reason=body.reason,
        verified_by=verified_by,
    )
    db.commit()
    tombstones.run_and_commit(db, storage, leftovers)


class ReplaceIn(CriticalGrantActionIn):
    # only needed when the old link has already expired: a replacement never silently lives longer
    expires_at: datetime | None = None


@router.post(
    "/grants/{grant_id}/replace", response_model=GrantCreated, status_code=status.HTTP_201_CREATED
)
def replace_grant(
    grant_id: uuid.UUID,
    user: CurrentUser,
    db: DbSession,
    storage: Storage,
    body: ReplaceIn | None = None,
) -> GrantCreated:
    """Make a fresh link with the same settings and end the old one, in one step. A password link
    keeps its password. Guests who used the old link are signed out."""
    old = _load_grant(db, user, grant_id, need="links.replace")
    if old.preview:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Link not found")
    event = load_event(db, user, old.event_id, need="links.replace")
    if event.state != "active":
        raise HTTPException(status.HTTP_409_CONFLICT, "Event is archived")
    _not_suspended(db, event.org_id)
    verified_by = _verify_critical_action(db, user, old, "REPLACE", body)
    now = datetime.now(UTC)
    expires = old.expires_at
    given = body.expires_at if body else None
    if given is not None:
        if given.tzinfo is None:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT, "expires_at needs a time zone (e.g. ...Z)"
            )
        expires = given
    if expires is not None and expires <= now:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "The old link has expired: choose a new expiry time for the replacement",
        )
    new_id = uuid.uuid4()
    token = grant_token(new_id)
    new = AccessGrant(
        id=new_id,
        org_id=old.org_id,
        event_id=old.event_id,
        album_id=old.album_id,
        collection_id=old.collection_id,
        asset_id=old.asset_id,
        kind=old.kind,
        label=old.label,
        token_hash=token_hash(token),
        password_hash=old.password_hash,
        can_download=old.can_download,
        can_upload=old.can_upload,
        download_quality=old.download_quality,
        require_otp=old.require_otp,
        expires_at=expires,
        created_by=user.id,
    )
    db.add(new)
    db.flush()
    # a proofing client keeps their selection: they simply get the new link (Phase 16)
    db.execute(update(ProofClient).where(ProofClient.grant_id == old.id).values(grant_id=new.id))
    leftovers = _revoke(
        db,
        old,
        user,
        audit_action="grant.replace",
        revoke_reason=body.reason if body else None,
        replaced_by_id=new.id,
        replaced_by=str(new.id),
        verified_by=verified_by,
    )
    db.commit()
    tombstones.run_and_commit(db, storage, leftovers)
    path = f"/g/{token}"
    out = _out(new)
    belongs = db.execute(
        select(Proofing.title, ProofClient.name)
        .join(ProofClient, ProofClient.proofing_id == Proofing.id)
        .where(ProofClient.grant_id == new.id)
    ).first()
    if belongs is not None:
        out.proofing_title, out.proof_client = belongs
    return GrantCreated(
        **out.model_dump(),
        token=token,
        path=path,
        url=get_settings().public_url.rstrip("/") + path,
    )


@router.get("/events/{event_id}/guest-activity")
def guest_activity(event_id: uuid.UUID, user: CurrentUser, db: DbSession) -> dict:
    """Anonymous counters for the photographer: how the guest side is being used."""
    event = load_event(db, user, event_id, need="sharing.manage")
    now = datetime.now(UTC)
    real = GuestSession.grant_id.in_(
        select(AccessGrant.id).where(
            AccessGrant.event_id == event.id, AccessGrant.preview.is_(False)
        )
    )  # a photographer's own preview is not guest engagement
    sessions_total, searches = db.execute(
        select(func.count(), func.coalesce(func.sum(GuestSession.search_count), 0)).where(
            GuestSession.event_id == event.id, real
        )
    ).one()
    active_sessions = db.scalar(
        select(func.count())
        .select_from(GuestSession)
        .where(
            GuestSession.event_id == event.id,
            real,
            GuestSession.revoked_at.is_(None),
            GuestSession.expires_at > now,
        )
    )
    consents = ConsentRecord.event_id == event.id
    active = db.scalar(
        select(func.count())
        .select_from(ConsentRecord)
        .where(consents, ConsentRecord.withdrawn_at.is_(None))
    )
    withdrawn = db.scalar(
        select(func.count())
        .select_from(ConsentRecord)
        .where(consents, ConsentRecord.withdrawn_at.is_not(None))
    )
    return {
        "guest_sessions": sessions_total,
        "active_guest_sessions": active_sessions or 0,
        "searches": int(searches),
        "consents_active": active or 0,
        "consents_withdrawn": withdrawn or 0,
    }
