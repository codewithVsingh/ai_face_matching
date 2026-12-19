"""Guest-facing API: enter through a link, browse, favourite, find my photos, withdraw.

Guests have no account. A link (access grant) buys a short-lived, revocable, event-bound session
carried in its own cookie (`afm_guest`, scoped to /api/guest). Everything a guest can reach is
derived from `visible_asset_filter`; face search only RANKS inside that set.

Privacy properties enforced here (and covered by tests/test_guest_*.py):
  * the selfie is read into memory, never written to disk/storage/DB/logs/audit, and dropped when
    the request ends (the request body is read directly, not through a multipart temp file);
  * only photos of the guest's own event are searched; results are re-checked against the same
    visibility rule before being returned;
  * no similarity scores, embeddings, bounding boxes or other people's data leave the server;
  * the only thing remembered is the ordered list of matched photo ids (`guest_match`), deleted on
    withdrawal, exit, revocation, session expiry, hiding of the photo, or switching face search off.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, Field
from sqlalchemy import and_, delete, func, or_, select, update
from sqlalchemy.dialects.postgresql import aggregate_order_by, array_agg, insert

from app import collections as collection_sets
from app import consent as consent_notice
from app import (
    exports,
    gallery_access,
    guest_otp,
    guest_view,
    jobs,
    leads,
    mailer,
    overlay,
    register,
    tally,
    tombstones,
    watermark,
)
from app import proofing as proofing_rules
from app.api.assets import bytes_response, file_response
from app.audit import audit
from app.billing import entitlements, keepsake
from app.closed import workspace_closed
from app.config import get_settings
from app.deps import DbSession
from app.faces import service as face_service
from app.faces.embedder import DEFAULT_MATCH_THRESHOLD
from app.faces.engine import FaceEngine, SelfieRejected
from app.faces.imaging import ImageRejected, load_bgr
from app.guest_deps import (
    GUEST_COOKIE,
    GUEST_COOKIE_PATH,
    Guest,
    GuestContext,
    ensure_gate_open,
    ensure_not_paused,
    load_visible_asset,
    scope_filter,
    upload_allowed,
    visible_asset_filter,
)
from app.mediastrip import StripError, strip_metadata
from app.messaging import push
from app.models import (
    AccessGrant,
    ConsentRecord,
    Event,
    FaceEmbedding,
    Favorite,
    Folder,
    GuestMatch,
    GuestSession,
    MediaAsset,
    Organization,
    ProcessingJob,
    StorageObject,
)
from app.ratelimit import (
    RateLimited,
    client_ip,
    enforce,
    grant_password_limiter,
    guest_entry_limiter,
    search_limiter,
)
from app.security import new_token, token_hash, verify_password
from app.storage import get_storage
from app.storage.base import EXT_FOR_TYPE, StorageAdapter
from app.storage.registry import resolve_obj

router = APIRouter(prefix="/api/guest", tags=["guest"])
Storage = Annotated[StorageAdapter, Depends(get_storage)]
EngineProvider = Annotated[Callable[[], FaceEngine], Depends(face_service.engine_provider)]

SELFIE_TYPES = {"image/jpeg", "image/png", "image/webp"}


# ---- schemas ----------------------------------------------------------------------------------
class EnterIn(BaseModel):
    token: str = Field(min_length=8, max_length=256)
    password: str | None = Field(default=None, max_length=128)
    contact: str | None = Field(default=None, max_length=254)
    otp_code: str | None = Field(default=None, max_length=16)
    challenge_token: str | None = Field(default=None, max_length=1024)
    # Phase 18: where this visit came from, for the host's aggregate numbers. Only "qr" (the link was
    # opened from a QR code made by QR Studio) is ever sent; anything else is refused, not stored.
    src: Literal["qr"] | None = None
    # Phase 25: the gallery's PIN, when the studio set one (4 to 8 digits)
    pin: str | None = Field(default=None, max_length=16)


class OtpRequestIn(BaseModel):
    token: str = Field(min_length=8, max_length=256)
    contact: str = Field(min_length=3, max_length=254)


class OtpRequestOut(BaseModel):
    channel: Literal["email", "sms", "whatsapp", "screen"] = "email"
    contact: str
    challenge_token: str
    expires_in_seconds: int
    test_otp: str | None = None


class GuestEventOut(BaseModel):
    id: uuid.UUID
    name: str
    event_date: date | None = None
    location: str | None = None
    description: str | None = None
    cover_url: str | None = None  # only ever a photo this guest may see


class GuestAccessOut(BaseModel):
    """How this visit was granted, in words a guest may know (never the link or its password)."""

    kind: str  # "link" | "password"
    album_scoped: bool
    photo_scoped: bool = False  # Phase 26.1: a quick-share link that opens one photo
    preview: bool = False  # a photographer previewing: not a real guest visit
    collection_scoped: bool = False
    collection_title: str | None = None  # the collection this link was made for
    design_draft: bool = False  # a photographer's preview that shows the unpublished design


class FaceSearchState(BaseModel):
    available: bool
    consent_given: bool
    searches_remaining: int
    # photos in this guest's gallery that face search has not looked at yet (still being
    # prepared or scanned): a search now may miss them, a search later will not
    photos_pending: int = 0


class ProofingBrief(BaseModel):
    """This link belongs to a client of a proofing (Phase 16): the portal opens the selection page."""

    id: uuid.UUID
    title: str
    state: str  # open | submitted | approved


class GuestSessionOut(BaseModel):
    event: GuestEventOut
    album_id: uuid.UUID | None
    can_download: bool
    download_quality: str
    # Phase 25: downloads are on but wait for the download PIN / the studio switched downloads off
    download_pin_required: bool = False
    view_only: bool = False
    gallery_expires_at: datetime | None = None
    expires_at: datetime
    face_search: FaceSearchState
    studio: guest_view.StudioOut
    access: GuestAccessOut
    albums_count: int = 0
    highlights_count: int = 0
    collections_count: int = 0
    design: guest_view.GuestDesignOut
    # Phase 14: "tell me when more photos are added" needs an SMTP server; a preview can not send
    alerts_available: bool = False
    push_key: str | None = None  # 22.3: the public key a browser needs to ask for alerts
    removal_available: bool = True
    proofing: ProofingBrief | None = None
    platform_badge: bool = True  # 22.5: a plan can show the gallery without the EventLens name
    lead_gate: bool = False  # Phase 27: the studio asks for name and e-mail before the gallery opens
    upload_allowed: bool = False  # Phase 27.1: this link lets guests add photos (held for approval)


class GuestAssetOut(BaseModel):
    """What a guest may know about a photo: nothing but the image itself."""

    id: uuid.UUID
    album_id: uuid.UUID | None
    width: int | None
    height: int | None
    captured_at: datetime | None
    thumb_url: str
    preview_url: str
    download_url: str | None
    favorite: bool


class GuestAssetPage(BaseModel):
    total: int
    items: list[GuestAssetOut]


class GuestAlbumOut(BaseModel):
    id: uuid.UUID
    title: str
    photo_count: int
    cover_url: str | None = None


class SearchOut(BaseModel):
    count: int
    matches: list[GuestAssetOut]


# ---- helpers ----------------------------------------------------------------------------------
def _client_ip(request: Request) -> str:
    return client_ip(request)


def _asset_out(a: MediaAsset, ctx: GuestContext, favorites: set[uuid.UUID]) -> GuestAssetOut:
    return GuestAssetOut(
        id=a.id,
        album_id=a.album_id,
        width=a.width,
        height=a.height,
        captured_at=a.captured_at,
        thumb_url=f"/api/guest/assets/{a.id}/thumb",
        preview_url=f"/api/guest/assets/{a.id}/preview",
        download_url=f"/api/guest/assets/{a.id}/download"
        if gallery_access.can_download(ctx.grant, ctx.event)
        else None,
        favorite=a.id in favorites,
    )


def _favorites_of(db, ctx: GuestContext, ids: list[uuid.UUID]) -> set[uuid.UUID]:
    if not ids:
        return set()
    return set(
        db.scalars(
            select(Favorite.asset_id).where(
                Favorite.guest_session_id == ctx.session.id, Favorite.asset_id.in_(ids)
            )
        )
    )


def _outs(db, ctx: GuestContext, assets: list[MediaAsset]) -> list[GuestAssetOut]:
    favs = _favorites_of(db, ctx, [a.id for a in assets])
    return [_asset_out(a, ctx, favs) for a in assets]


def _active_consent(db, ctx: GuestContext) -> ConsentRecord | None:
    return db.scalar(
        select(ConsentRecord)
        .where(
            ConsentRecord.guest_session_id == ctx.session.id,
            ConsentRecord.purpose == consent_notice.PURPOSE_SELFIE_SEARCH,
            ConsentRecord.withdrawn_at.is_(None),
            ConsentRecord.notice_version == consent_notice.NOTICE_VERSION,
        )
        .limit(1)
    )


def _searches_remaining(ctx: GuestContext) -> int:
    return max(0, get_settings().guest_max_searches_per_session - ctx.session.search_count)


def _session_out(db, ctx: GuestContext) -> GuestSessionOut:
    grant = ctx.grant
    kind = grant.preview_of_kind if grant.preview and grant.preview_of_kind else grant.kind
    sets = guest_view.guest_collections(db, ctx)
    design, design_cover = guest_view.design_for(db, ctx, {c.id for c in sets})
    found = proofing_rules.client_for_grant(db, grant)
    mine = (found[0].id, found[0].title, found[1].state) if found else None
    gated = leads.gate_pending(db, ctx.session, ctx.grant, ctx.event)
    return GuestSessionOut(
        event=GuestEventOut(
            id=ctx.event.id,
            name=ctx.event.name,
            event_date=ctx.event.event_date,
            location=ctx.event.location or None,
            description=ctx.event.description or None,
            cover_url=None if gated else guest_view.preview(guest_view.event_cover_id(db, ctx, design_cover)),
        ),
        studio=guest_view.studio(db, ctx.event.org_id),
        access=GuestAccessOut(
            kind="password" if kind == "password" else "link",
            album_scoped=grant.album_id is not None,
            photo_scoped=grant.asset_id is not None,
            preview=bool(grant.preview),
            collection_scoped=grant.collection_id is not None,
            collection_title=sets[0].title if grant.collection_id is not None and sets else None,
            design_draft=bool(grant.preview and grant.preview_draft),
        ),
        albums_count=guest_view.album_count(db, ctx),
        highlights_count=guest_view.highlight_count(db, ctx),
        collections_count=len(sets),
        design=design,
        alerts_available=mailer.configured() and not grant.preview,
        push_key=None if grant.preview else push.public_key(),
        removal_available=not grant.preview,
        platform_badge="no_badge" not in entitlements.effective(db, db.get(Organization, ctx.event.org_id)).features,
        proofing=ProofingBrief(id=mine[0], title=mine[1], state=mine[2]) if mine else None,
        album_id=ctx.grant.album_id,
        lead_gate=gated,
        upload_allowed=upload_allowed(db, ctx),
        can_download=gallery_access.can_download(ctx.grant, ctx.event),
        download_quality=ctx.grant.download_quality,
        download_pin_required=gallery_access.can_download(ctx.grant, ctx.event)
        and gallery_access.download_locked(ctx.event, ctx.session),
        view_only=ctx.event.view_only,
        gallery_expires_at=ctx.event.gallery_expires_at,
        expires_at=ctx.session.expires_at,
        face_search=FaceSearchState(
            available=ctx.event.face_search_enabled,
            consent_given=_active_consent(db, ctx) is not None,
            searches_remaining=_searches_remaining(ctx),
            photos_pending=_photos_pending(db, ctx) if ctx.event.face_search_enabled else 0,
        ),
    )


def _photos_pending(db, ctx: GuestContext) -> int:
    """Photos this guest can (or soon will) see that face search has not covered yet."""
    scope = scope_filter(
        ctx.event.id, ctx.grant.album_id, ctx.grant.collection_id, ctx.grant.asset_id
    )
    being_scanned = MediaAsset.id.in_(
        select(ProcessingJob.asset_id).where(
            ProcessingJob.event_id == ctx.event.id,
            ProcessingJob.kind == jobs.INDEX_FACES,
            ProcessingJob.state.in_(("queued", "leased")),
        )
    )
    return (
        db.scalar(
            select(func.count())
            .select_from(MediaAsset)
            .where(
                *scope,
                or_(
                    MediaAsset.status.in_(("uploaded", "processing")),
                    and_(
                        MediaAsset.status == "ready",
                        MediaAsset.faces_excluded_at.is_(None),
                        being_scanned,
                    ),
                ),
            )
        )
        or 0
    )


def _end_session_data(db, session_ids) -> list[uuid.UUID]:
    """Delete everything derived from / belonging to these guest sessions. Returns tombstone ids
    for their download ZIPs: run them (`tombstones.run_and_commit`) after committing."""
    for sess in db.execute(
        select(GuestSession.id, GuestSession.org_id, GuestSession.event_id).where(
            GuestSession.id.in_(session_ids)
        )
    ):
        register.note(
            db,
            "guest_session_ended",
            str(sess.id),
            org_id=sess.org_id,
            event_id=sess.event_id,
            best_effort=True,
        )
    db.execute(delete(GuestMatch).where(GuestMatch.guest_session_id.in_(session_ids)))
    db.execute(delete(Favorite).where(Favorite.guest_session_id.in_(session_ids)))
    db.execute(
        update(ConsentRecord)
        .where(
            ConsentRecord.guest_session_id.in_(session_ids), ConsentRecord.withdrawn_at.is_(None)
        )
        .values(withdrawn_at=datetime.now(UTC))
    )
    return exports.expire_for_sessions(db, session_ids)


def _set_cookie(response: Response, token: str, max_age: int) -> None:
    response.set_cookie(
        GUEST_COOKIE,
        token,
        max_age=max_age,
        httponly=True,
        samesite="lax",
        secure=get_settings().cookie_secure,
        path=GUEST_COOKIE_PATH,
    )


# ---- entry / session --------------------------------------------------------------------------
@router.get("/consent-notice")
def get_consent_notice() -> dict[str, str]:
    """The exact text a guest agrees to before a selfie search (versioned)."""
    return consent_notice.notice()


@router.post("/otp/request", response_model=OtpRequestOut)
def request_otp(body: OtpRequestIn, request: Request, db: DbSession) -> OtpRequestOut:
    ensure_gate_open(db)
    ip_key = f"ip:{_client_ip(request)}"
    if guest_entry_limiter.blocked(db, ip_key):
        raise RateLimited(guest_entry_limiter.retry_after(), "Too many attempts. Try again later.")
    enforce(db, "guest.enter", ip_key)
    row = db.execute(
        select(AccessGrant, Event)
        .join(Event, (Event.id == AccessGrant.event_id) & (Event.org_id == AccessGrant.org_id))
        .where(AccessGrant.token_hash == token_hash(body.token))
    ).first()
    grant, event = (row[0], row[1]) if row else (None, None)
    now = datetime.now(UTC)
    if (
        grant is None
        or grant.revoked_at is not None
        or (grant.expires_at is not None and grant.expires_at <= now)
        or event is None
        or event.state != "active"
        or workspace_closed(db, event.org_id)
    ):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "This link is not valid any more")
    ensure_not_paused(event, grant)
    keepsake.ensure_open(db, event, preview=grant.preview)
    if not guest_otp.available():
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            {"code": "otp_unavailable", "message": guest_otp.UNAVAILABLE},
        )
    try:
        contact, code, challenge = guest_otp.issue_challenge(grant.id, body.contact)
        enforce(db, "message.code", f"addr:{contact}")
        enforce(db, "message.code_ip", ip_key)
        studio = db.scalar(select(Organization.name).where(Organization.id == event.org_id)) or "the gallery"
        channel = guest_otp.deliver(db, contact, code, who=studio, org_id=event.org_id, event_id=event.id)
    except ValueError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from None
    db.commit()
    return OtpRequestOut(
        channel=channel or "screen",
        contact=contact,
        challenge_token=challenge,
        expires_in_seconds=guest_otp.OTP_TTL_SECONDS,
        test_otp=code if channel is None else None,
    )


@router.post("/enter", response_model=GuestSessionOut)
def enter(
    body: EnterIn, request: Request, response: Response, db: DbSession, storage: Storage
) -> GuestSessionOut:
    ensure_gate_open(db)
    ip_key = f"ip:{_client_ip(request)}"
    if guest_entry_limiter.blocked(db, ip_key):
        raise RateLimited(guest_entry_limiter.retry_after(), "Too many attempts. Try again later.")
    enforce(db, "guest.enter", ip_key)

    row = db.execute(
        select(AccessGrant, Event)
        .join(Event, (Event.id == AccessGrant.event_id) & (Event.org_id == AccessGrant.org_id))
        .where(AccessGrant.token_hash == token_hash(body.token))
    ).first()
    grant, event = (row[0], row[1]) if row else (None, None)
    return admit(
        db,
        request,
        response,
        storage,
        grant,
        event,
        body.password,
        ip_key,
        src=body.src,
        contact=body.contact,
        otp_code=body.otp_code,
        challenge_token=body.challenge_token,
        pin=body.pin,
    )


def admit(
    db,
    request: Request,
    response: Response,
    storage,
    grant: AccessGrant | None,
    event: Event | None,
    password: str | None,
    ip_key: str,
    *,
    via: str | None = None,
    src: str | None = None,
    contact: str | None = None,
    otp_code: str | None = None,
    challenge_token: str | None = None,
    pin: str | None = None,
) -> GuestSessionOut:
    """The one way into a gallery: checks the link (unknown / revoked / expired / event archived all
    answer alike), the password for password links, ends this browser's previous guest session and
    opens a new one. Used by the link itself and by the return link in alert e-mails (same rules)."""
    now = datetime.now(UTC)
    reason = None
    if grant is None:
        reason = "unknown"
    elif grant.revoked_at is not None:
        reason = "revoked"
    elif grant.expires_at is not None and grant.expires_at <= now:
        reason = "expired"
    elif event.state != "active":
        reason = "event_not_active"
    elif workspace_closed(db, grant.org_id):
        reason = "workspace_closed"
    if reason is not None:
        guest_entry_limiter.record_failure(db, ip_key)
        if grant is not None:  # the photographer's audit trail learns why; the guest does not
            audit(
                db,
                "guest.enter",
                org_id=grant.org_id,
                event_id=grant.event_id,
                object_type="grant",
                object_id=grant.id,
                decision="deny",
                reason=reason,
            )
            db.commit()
        # identical answer for unknown / revoked / expired: nothing to learn from probing
        raise HTTPException(status.HTTP_404_NOT_FOUND, "This link is not valid any more")
    ensure_not_paused(event, grant)
    keepsake.ensure_open(db, event, preview=grant.preview)
    gallery_access.ensure_not_expired(event, preview=grant.preview)

    if grant.kind == "password":
        gkey = f"grant:{grant.id}"
        grant_password_limiter.raise_if_blocked(db, gkey)
        if not password:
            raise HTTPException(
                status.HTTP_401_UNAUTHORIZED,
                {"code": "password_required", "message": "This gallery needs a password"},
            )
        if not verify_password(password, grant.password_hash):
            grant_password_limiter.record_failure(db, gkey)
            guest_entry_limiter.record_failure(db, ip_key)
            audit(
                db,
                "guest.enter",
                org_id=grant.org_id,
                event_id=grant.event_id,
                object_type="grant",
                object_id=grant.id,
                decision="deny",
                reason="wrong_password",
            )
            db.commit()
            raise HTTPException(
                status.HTTP_401_UNAUTHORIZED,
                {"code": "wrong_password", "message": "Wrong password"},
            )
        grant_password_limiter.clear(db, gkey)

    # Phase 25: the gallery PIN, a second step on top of the link (and its password, if any)
    if event.view_pin_enc is not None and not grant.preview:
        if not pin:
            raise HTTPException(
                status.HTTP_401_UNAUTHORIZED,
                {"code": "pin_required", "message": "Enter the gallery PIN to open this gallery."},
            )
        try:
            gallery_access.check_pin(db, event, "view", pin, ip_key)
        except HTTPException as exc:
            if exc.status_code == status.HTTP_401_UNAUTHORIZED:
                guest_entry_limiter.record_failure(db, ip_key)
                db.commit()
            raise

    code_checked = False
    # A link from an alert e-mail already proves the address: it was sent there, after a double opt-in.
    if grant.require_otp and not grant.preview and via != "alert_email":
        if not contact or not otp_code or not challenge_token:
            raise HTTPException(
                status.HTTP_401_UNAUTHORIZED,
                {
                    "code": "otp_required",
                    "message": "Enter your e-mail address to open this gallery.",
                    # ask for a mobile number only where a code can reach one
                    "by_phone": guest_otp.phone_channel() is not None or guest_otp.shows_on_screen(),
                },
            )
        code_checked = guest_otp.use(
            db, challenge_token, lambda: guest_otp.verify_challenge(grant.id, contact, otp_code, challenge_token)
        )
        if not code_checked:
            guest_entry_limiter.record_failure(db, ip_key)
            audit(
                db,
                "guest.enter",
                org_id=grant.org_id,
                event_id=grant.event_id,
                object_type="grant",
                object_id=grant.id,
                decision="deny",
                reason="wrong_otp",
            )
            db.commit()
            raise HTTPException(
                status.HTTP_401_UNAUTHORIZED,
                {"code": "wrong_otp", "message": "That code is wrong or has expired. Please try again."},
            )

    # one guest session per browser: a previous one (maybe for another event) ends here
    leftovers: list[uuid.UUID] = []
    old = request.cookies.get(GUEST_COOKIE)
    returning = False  # Phase 18: this browser still held a valid session - the only "returning" signal
    if old:
        old_rows = db.execute(
            select(GuestSession.id, GuestSession.expires_at).where(
                GuestSession.token_hash == token_hash(old), GuestSession.revoked_at.is_(None)
            )
        ).all()
        old_ids = [r[0] for r in old_rows]
        returning = any(r[1] > now for r in old_rows)
        if old_ids:
            db.execute(
                update(GuestSession).where(GuestSession.id.in_(old_ids)).values(revoked_at=now)
            )
            leftovers = _end_session_data(db, old_ids)

    settings = get_settings()
    expires = now + timedelta(hours=settings.guest_session_hours)
    if grant.expires_at is not None:
        expires = min(expires, grant.expires_at)
    token = new_token()
    session = GuestSession(
        org_id=grant.org_id,
        event_id=grant.event_id,
        grant_id=grant.id,
        token_hash=token_hash(token),
        expires_at=expires,
        # the address itself is not kept: nothing uses it
        contact_channel="email" if code_checked else None,
        otp_verified_at=now if code_checked else None,
    )
    db.add(session)
    db.flush()
    audit(
        db,
        "guest.enter",
        org_id=grant.org_id,
        event_id=grant.event_id,
        object_type="guest_session",
        object_id=session.id,
        grant=str(grant.id),  # which link (a label the host chose), never the secret
        returning=returning,
        src=src or ("alert_email" if via == "alert_email" else "link"),
        **({"via": via} if via else {}),
    )
    db.commit()
    tombstones.run_and_commit(db, storage, leftovers)
    _set_cookie(response, token, int((expires - now).total_seconds()))
    return _session_out(db, GuestContext(session=session, grant=grant, event=event))


class DownloadPinIn(BaseModel):
    pin: str = Field(max_length=16)


@router.post("/download-pin", response_model=GuestSessionOut)
def unlock_downloads(
    body: DownloadPinIn, request: Request, ctx: Guest, db: DbSession
) -> GuestSessionOut:
    """Phase 25: type the download PIN once; this browser's guest session then may download."""
    if not gallery_access.can_download(ctx.grant, ctx.event) or ctx.event.download_pin_enc is None:
        raise HTTPException(status.HTTP_409_CONFLICT, "No download PIN is needed here.")
    gallery_access.check_pin(db, ctx.event, "download", body.pin, f"ip:{_client_ip(request)}")
    ctx.session.downloads_unlocked_at = datetime.now(UTC)
    db.commit()
    return _session_out(db, ctx)


@router.get("/session", response_model=GuestSessionOut)
def get_session(ctx: Guest, db: DbSession) -> GuestSessionOut:
    return _session_out(db, ctx)


@router.post("/exit", status_code=status.HTTP_204_NO_CONTENT)
def exit_session(ctx: Guest, response: Response, db: DbSession, storage: Storage) -> None:
    """Leave: the session ends and its match list, favourites and consent are removed."""
    db.execute(
        update(GuestSession)
        .where(GuestSession.id == ctx.session.id)
        .values(revoked_at=datetime.now(UTC))
    )
    leftovers = _end_session_data(db, [ctx.session.id])
    audit(
        db,
        "guest.exit",
        org_id=ctx.event.org_id,
        event_id=ctx.event.id,
        object_type="guest_session",
        object_id=ctx.session.id,
    )
    db.commit()
    tombstones.run_and_commit(db, storage, leftovers)
    response.delete_cookie(GUEST_COOKIE, path=GUEST_COOKIE_PATH)


# ---- gallery ----------------------------------------------------------------------------------
@router.get("/albums", response_model=list[GuestAlbumOut])
def list_albums(ctx: Guest, db: DbSession) -> list[GuestAlbumOut]:
    """Albums that hold at least one photo this guest may see (an album that is entirely hidden is
    not listed, so its title is not revealed either)."""
    return [
        GuestAlbumOut(id=a.id, title=a.title, photo_count=a.photo_count, cover_url=a.cover_url)
        for a in guest_view.tree(db, ctx).albums
    ]


@router.get("/tree", response_model=guest_view.GuestTreeOut)
def get_tree(ctx: Guest, db: DbSession) -> guest_view.GuestTreeOut:
    """Albums and nested folders with visible-only counts and covers."""
    return guest_view.tree(db, ctx)


@router.get("/collections", response_model=list[guest_view.GuestCollectionItemOut])
def list_collections(ctx: Guest, db: DbSession) -> list[guest_view.GuestCollectionItemOut]:
    return guest_view.guest_collections(db, ctx)


@router.get("/highlights", response_model=GuestAssetPage)
def list_highlights(ctx: Guest, db: DbSession) -> GuestAssetPage:
    """The photographer's chosen highlights, in their order, limited to what this guest may see."""
    rows = guest_view.highlight_rows(db, ctx)
    return GuestAssetPage(total=len(rows), items=_outs(db, ctx, rows))


@router.get("/logo")
def get_logo(ctx: Guest, db: DbSession) -> Response:
    """The studio's logo (brand image the studio chose to show), only inside a guest session."""
    from app.models import Organization

    org = db.get(Organization, ctx.event.org_id)
    if org is None or not org.logo_data:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No logo")
    return Response(
        org.logo_data,
        media_type=org.logo_content_type or "image/png",
        headers={"Cache-Control": "private, max-age=3600", "X-Content-Type-Options": "nosniff"},
    )


def _folder_subtree(db, event_id: uuid.UUID, folder_id: uuid.UUID) -> list[uuid.UUID]:
    rows = db.execute(
        select(Folder.id, Folder.parent_id).where(Folder.event_id == event_id)
    ).all()
    kids: dict[uuid.UUID | None, list[uuid.UUID]] = {}
    known = set()
    for fid, parent in rows:
        kids.setdefault(parent, []).append(fid)
        known.add(fid)
    if folder_id not in known:
        return []
    out, stack = [], [folder_id]
    while stack:
        cur = stack.pop()
        out.append(cur)
        stack.extend(kids.get(cur, []))
    return out


@router.get("/assets", response_model=GuestAssetPage)
def list_assets(
    ctx: Guest,
    db: DbSession,
    album_id: uuid.UUID | None = None,
    folder_id: uuid.UUID | None = None,
    collection_id: uuid.UUID | None = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 60,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> GuestAssetPage:
    where = visible_asset_filter(ctx)
    if album_id is not None:
        where.append(MediaAsset.album_id == album_id)
    if collection_id is not None:
        # only a collection this guest can open: anything else is "not found" (a private collection
        # never reveals that it exists to a link that is not made for it)
        if collection_id not in {c.id for c in guest_view.guest_collections(db, ctx)}:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Collection not found")
        where.append(collection_sets.member_of(collection_id))
    if folder_id is not None:
        # that folder and everything below it, inside the event this guest is in
        ids = _folder_subtree(db, ctx.event.id, folder_id)
        if not ids:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Folder not found")
        where.append(MediaAsset.folder_id.in_(ids))
    total = db.scalar(select(func.count()).select_from(MediaAsset).where(*where)) or 0
    rows = db.scalars(
        select(MediaAsset)
        .where(*where)
        .order_by(MediaAsset.captured_at.asc().nulls_last(), MediaAsset.created_at, MediaAsset.id)
        .limit(limit)
        .offset(offset)
    ).all()
    return GuestAssetPage(total=total, items=_outs(db, ctx, list(rows)))


@router.get("/assets/{asset_id}/{kind}")
def get_file(
    asset_id: uuid.UUID,
    kind: Literal["thumb", "preview", "download"],
    ctx: Guest,
    db: DbSession,
    storage: Storage,
) -> Response:
    """Thumb/preview inline; `download` as an attachment.

    What a guest gets is decided by the link: `web` = the preview-size photo, `original` = the
    full-resolution file with every metadata block cut out (no GPS, no camera serial, no
    re-encoding). The event's watermark, if set, is stamped over everything shown or downloaded at
    web size - never over an original, and never on the photographer's own views."""
    asset = load_visible_asset(db, ctx, asset_id)
    if kind == "download":
        gallery_access.require_download(ctx)
    enforce(db, "guest.download" if kind == "download" else "guest.file", str(ctx.session.id))
    original = kind == "download" and ctx.grant.download_quality == "original"
    stored = "original" if original else ("preview" if kind == "download" else kind)
    obj = db.scalar(
        select(StorageObject).where(
            StorageObject.asset_id == asset.id, StorageObject.kind == stored
        )
    )
    store = resolve_obj(storage, obj) if obj is not None else None
    if obj is None or not store.exists(obj.key):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Photo not found")
    extra = {}
    if kind == "download":
        ext = EXT_FOR_TYPE.get(obj.content_type, "jpg")
        extra["Content-Disposition"] = f'attachment; filename="photo-{str(asset.id)[:8]}.{ext}"'
    if original:
        try:
            data = strip_metadata(store.read_bytes(obj.key))
        except StripError:
            # fail closed: a file whose metadata cannot be removed with certainty is not handed out
            raise HTTPException(
                status.HTTP_503_SERVICE_UNAVAILABLE,
                "This photo can't be prepared for download right now.",
            ) from None
        _audit_download(db, ctx, "original", asset.id)
        return bytes_response(data, obj.content_type, extra)
    stamp = overlay.resolve(db, ctx.event)  # text and/or logo; never on originals
    if kind == "download":
        _audit_download(db, ctx, "web", asset.id)
    if stamp is not None:
        data = watermark.watermarked(obj.sha256, lambda: store.read_bytes(obj.key), stamp)
        return bytes_response(data, "image/jpeg", extra)
    return file_response(storage, obj, extra)


def _audit_download(db, ctx: GuestContext, quality: str, asset_id: uuid.UUID) -> None:
    """One audit row per single-photo download (Phase 18 counts them). It names the session only so
    the host's numbers can ask "did anyone download?" - the photo and the guest never appear in them."""
    audit(
        db,
        "guest.download",
        org_id=ctx.event.org_id,
        event_id=ctx.event.id,
        object_type="guest_session",
        object_id=ctx.session.id,
        grant=str(ctx.grant.id),
        quality=quality,
        **({"preview": True} if ctx.grant.preview else {}),
    )
    if not ctx.grant.preview:  # Phase 27: an anonymous per-photo count
        tally.bump(db, ctx.event.id, [asset_id], downloads=1)
    db.commit()


# ---- favourites -------------------------------------------------------------------------------
@router.put("/favorites/{asset_id}", status_code=status.HTTP_204_NO_CONTENT)
def add_favorite(asset_id: uuid.UUID, ctx: Guest, db: DbSession) -> None:
    asset = load_visible_asset(db, ctx, asset_id)
    added = db.execute(
        insert(Favorite)
        .values(guest_session_id=ctx.session.id, asset_id=asset.id, event_id=asset.event_id)
        .on_conflict_do_nothing()
        .returning(Favorite.asset_id)
    ).first()
    if added is not None and not ctx.grant.preview:  # Phase 27: an anonymous count for the studio
        tally.bump(db, asset.event_id, [asset.id], hearts=1)
    db.commit()


@router.delete("/favorites/{asset_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_favorite(asset_id: uuid.UUID, ctx: Guest, db: DbSession) -> None:
    removed = db.execute(
        delete(Favorite)
        .where(Favorite.guest_session_id == ctx.session.id, Favorite.asset_id == asset_id)
        .returning(Favorite.asset_id)
    ).first()
    if removed is not None and not ctx.grant.preview:
        tally.bump(db, ctx.event.id, [asset_id], hearts=-1)
    db.commit()


@router.get("/favorites", response_model=GuestAssetPage)
def list_favorites(ctx: Guest, db: DbSession) -> GuestAssetPage:
    rows = db.scalars(
        select(MediaAsset)
        .join(
            Favorite,
            (Favorite.asset_id == MediaAsset.id) & (Favorite.guest_session_id == ctx.session.id),
        )
        .where(*visible_asset_filter(ctx))
        .order_by(Favorite.created_at, MediaAsset.id)
    ).all()
    return GuestAssetPage(total=len(rows), items=_outs(db, ctx, list(rows)))


# ---- find my photos ---------------------------------------------------------------------------
@router.get("/matches", response_model=SearchOut)
def my_matches(ctx: Guest, db: DbSession) -> SearchOut:
    """The list produced by the guest's last search, still limited to what they may see."""
    rows = db.scalars(
        select(MediaAsset)
        .join(
            GuestMatch,
            (GuestMatch.asset_id == MediaAsset.id)
            & (GuestMatch.guest_session_id == ctx.session.id),
        )
        .where(*visible_asset_filter(ctx))
        .order_by(GuestMatch.rank)
    ).all()
    return SearchOut(count=len(rows), matches=_outs(db, ctx, list(rows)))


@router.post("/search", response_model=SearchOut)
async def search(
    request: Request,
    ctx: Guest,
    db: DbSession,
    get_engine: EngineProvider,
    consent: bool = False,
    notice_version: str | None = None,
) -> SearchOut:
    """Find my photos. The request body IS the selfie (Content-Type: image/jpeg|png|webp) and is
    read straight into memory; query params carry the consent flag and the notice version shown.
    """
    settings = get_settings()
    if ctx.grant.preview:
        # a photographer previewing the guest pages must not create consent or face-search records
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            {
                "code": "preview_only",
                "message": "This is a preview: face search is not run, and nothing is recorded.",
            },
        )
    ctype = (request.headers.get("content-type") or "").split(";")[0].strip().lower()
    if ctype not in SELFIE_TYPES:
        raise HTTPException(
            status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            "Send the selfie as the request body with Content-Type image/jpeg, image/png or image/webp",
        )
    declared = request.headers.get("content-length")
    if declared and declared.isdigit() and int(declared) > settings.max_selfie_bytes:
        raise HTTPException(status.HTTP_413_CONTENT_TOO_LARGE, "Selfie is too large")
    buf = bytearray()
    async for chunk in request.stream():
        buf += chunk
        if len(buf) > settings.max_selfie_bytes:
            raise HTTPException(status.HTTP_413_CONTENT_TOO_LARGE, "Selfie is too large")
    selfie = bytes(buf)
    del buf
    try:
        return await run_in_threadpool(
            _search, db, ctx, get_engine, selfie, _client_ip(request), consent, notice_version
        )
    finally:
        del selfie  # nothing else ever held it: it was never written anywhere


def _search(
    db,
    ctx: GuestContext,
    get_engine: Callable[[], FaceEngine],
    selfie: bytes,
    ip: str,
    consent: bool,
    notice_version: str | None,
) -> SearchOut:
    settings = get_settings()
    if not ctx.event.face_search_enabled:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            {
                "code": "face_search_disabled",
                "message": "Face search is not enabled for this event. You can still browse.",
            },
        )
    if not selfie:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Empty selfie")

    # 1. consent: explicit, for THIS notice text, recorded before any biometric processing
    if _active_consent(db, ctx) is None:
        if not consent:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT,
                {
                    "code": "consent_required",
                    "message": "Face matching needs your consent",
                    "notice_version": consent_notice.NOTICE_VERSION,
                },
            )
        if notice_version != consent_notice.NOTICE_VERSION:
            raise HTTPException(
                status.HTTP_409_CONFLICT,
                {
                    "code": "notice_changed",
                    "message": "The consent notice changed; please read and accept it again",
                    "notice_version": consent_notice.NOTICE_VERSION,
                },
            )
        db.add(
            ConsentRecord(
                org_id=ctx.event.org_id,
                event_id=ctx.event.id,
                guest_session_id=ctx.session.id,
                purpose=consent_notice.PURPOSE_SELFIE_SEARCH,
                notice_version=consent_notice.NOTICE_VERSION,
            )
        )
        audit(
            db,
            "guest.consent_granted",
            org_id=ctx.event.org_id,
            event_id=ctx.event.id,
            object_type="guest_session",
            object_id=ctx.session.id,
            notice_version=consent_notice.NOTICE_VERSION,
            grant=str(ctx.grant.id),
            **({"preview": True} if ctx.grant.preview else {}),
        )
        db.commit()

    # 2. abuse limits: each attempt counts, successful or not (a link must not become an oracle
    #    for "is this person in the event?" at scale)
    ip_key = f"ip:{ip}"
    if search_limiter.blocked(db, ip_key):
        raise RateLimited(search_limiter.retry_after(), "Too many searches. Try again later.")
    search_limiter.record_failure(db, ip_key)
    per_grant = (
        db.scalar(
            select(func.coalesce(func.sum(GuestSession.search_count), 0)).where(
                GuestSession.grant_id == ctx.grant.id
            )
        )
        or 0
    )
    if per_grant >= settings.guest_max_searches_per_grant:
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS, "This link has reached its search limit"
        )
    bumped = db.execute(
        update(GuestSession)
        .where(
            GuestSession.id == ctx.session.id,
            GuestSession.search_count < settings.guest_max_searches_per_session,
        )
        .values(search_count=GuestSession.search_count + 1)
        .returning(GuestSession.search_count)
    ).scalar()
    db.commit()
    if bumped is None:
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS, "You have used all searches for this session"
        )

    # 3. selfie -> embedding, in memory only
    engine = get_engine()
    try:
        image = load_bgr(selfie)
    except ImageRejected:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            {
                "code": "selfie_rejected",
                "reason": "bad_image",
                "message": "That file is not a usable image",
            },
        ) from None
    try:
        query = face_service.embed_selfie(engine, image)
    except SelfieRejected as exc:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            {"code": "selfie_rejected", "reason": exc.reason, "message": str(exc)},
        ) from None
    del image

    # 4. exact cosine search over THIS event's visible photos, produced by the same embedder
    threshold = (
        settings.match_threshold
        if settings.match_threshold is not None
        else DEFAULT_MATCH_THRESHOLD
    )
    distance = FaceEmbedding.embedding.cosine_distance(query)
    dist = func.min(distance)
    best_face = array_agg(aggregate_order_by(FaceEmbedding.id, distance.asc()))[1]
    ranked = db.execute(
        select(FaceEmbedding.asset_id, dist, best_face)
        .join(
            MediaAsset,
            (MediaAsset.id == FaceEmbedding.asset_id)
            & (MediaAsset.event_id == FaceEmbedding.event_id),
        )
        .where(
            FaceEmbedding.event_id == ctx.event.id,
            FaceEmbedding.embedder_key == engine.model_keys["embedder"],
            *visible_asset_filter(ctx),
        )
        .group_by(FaceEmbedding.asset_id)
        .having(dist <= 1.0 - threshold)  # cosine distance = 1 - similarity; weaker = not shown
        .order_by(dist)
        .limit(settings.search_max_results)
    ).all()
    del query

    # 5. authorisation re-check on every result, then remember only the ordered ids
    order = {asset_id: i for i, (asset_id, _, _) in enumerate(ranked)}
    faces = {asset_id: face_id for asset_id, _, face_id in ranked}
    allowed = (
        db.scalars(
            select(MediaAsset).where(MediaAsset.id.in_(list(order)), *visible_asset_filter(ctx))
        ).all()
        if order
        else []
    )
    assets = sorted(allowed, key=lambda a: order[a.id])
    db.execute(delete(GuestMatch).where(GuestMatch.guest_session_id == ctx.session.id))
    for rank, a in enumerate(assets):
        db.add(
            GuestMatch(
                guest_session_id=ctx.session.id, asset_id=a.id, event_id=a.event_id, rank=rank,
                face_id=faces[a.id],
            )
        )
    audit(
        db,
        "guest.search",
        org_id=ctx.event.org_id,
        event_id=ctx.event.id,
        object_type="guest_session",
        object_id=ctx.session.id,
        result_count=len(assets),
        grant=str(ctx.grant.id),
        **({"preview": True} if ctx.grant.preview else {}),
    )
    db.commit()
    return SearchOut(count=len(assets), matches=_outs(db, ctx, assets))


@router.post("/consent/withdraw", status_code=status.HTTP_204_NO_CONTENT)
def withdraw_consent(ctx: Guest, db: DbSession) -> None:
    """Stop face matching for this guest and delete what it produced (their match list)."""
    now = datetime.now(UTC)
    for cid in db.scalars(
        select(ConsentRecord.id).where(
            ConsentRecord.guest_session_id == ctx.session.id, ConsentRecord.withdrawn_at.is_(None)
        )
    ).all():
        register.note(
            db,
            "consent_withdrawn",
            str(cid),
            org_id=ctx.event.org_id,
            event_id=ctx.event.id,
            data={"session": str(ctx.session.id)},
            best_effort=True,
        )
    db.execute(
        update(ConsentRecord)
        .where(
            ConsentRecord.guest_session_id == ctx.session.id, ConsentRecord.withdrawn_at.is_(None)
        )
        .values(withdrawn_at=now)
    )
    db.execute(delete(GuestMatch).where(GuestMatch.guest_session_id == ctx.session.id))
    audit(
        db,
        "guest.consent_withdrawn",
        org_id=ctx.event.org_id,
        event_id=ctx.event.id,
        object_type="guest_session",
        object_id=ctx.session.id,
    )
    db.commit()
