"""Direct-to-storage upload sessions (Phase 6.2).

    initiate  -> reservation + private STAGING key + restricted signed URL(s)      (browser -> storage)
    complete  -> server reconciles parts, streams + hashes the staged bytes, validates the image,
                 uploads the VERIFIED bytes to a server-only canonical key, then in ONE database
                 transaction creates the asset, its original row, the quota commit and the
                 processing job.
    cancel / expire -> reservation released exactly once, multipart aborted, staging removed.

Rules that hold throughout:
* the browser only ever gets URLs for a staging key, signed for an exact length and type; it never
  sees a canonical key, a bucket listing, credentials, or an upload id it could widen;
* client state is a hint, the provider (ListParts / stat) and the database are authoritative;
* canonical bytes are the bytes that were hashed here, so a replayed PUT to the staging URL after
  verification cannot change an accepted original (TOCTOU-safe by construction);
* every transition is a compare-and-set on the session row, so complete/cancel/expire races have
  exactly one winner.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import tempfile
import unicodedata
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

from sqlalchemy import func, select, text, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import imagepolicy, jobs, profiling, review, usage
from app.audit import audit
from app.billing import entitlements
from app.config import get_settings
from app.models import (
    MAX_FOLDER_DEPTH,
    UPLOAD_ACTIVE_STATES,
    Album,
    Event,
    Folder,
    MediaAsset,
    StorageObject,
    UploadSession,
    User,
)
from app.storage.base import (
    ObjectNotFound,
    ObjectStore,
    PartInfo,
    StorageError,
    UnsupportedCapability,
    canonical_key,
    staging_key,
)
from app.storage.registry import StorageRegistry, resolve

log = logging.getLogger("afm.uploads")

IDEMPOTENCY_RE = re.compile(r"^[A-Za-z0-9_.:\-]{8,128}$")
_CONTROL = re.compile(r"[\x00-\x1f\x7f]")
MIB = 1024 * 1024
FINALIZE_LEASE_SECONDS = 300  # a `finalizing` session older than this may be taken over


class UploadError(Exception):
    """An expected refusal. `status` is the HTTP status, `code` a stable machine-readable string."""

    def __init__(self, status: int, code: str, message: str | None = None, **extra):
        super().__init__(code)
        self.status, self.code = status, code
        self.message = message or imagepolicy.MESSAGES.get(code, code)
        self.extra = extra

    def detail(self) -> dict:
        return {"code": self.code, "message": self.message, **self.extra}


@dataclass
class NewUpload:
    filename: str
    size: int
    content_type: str
    sha256: str | None = None
    album_id: uuid.UUID | None = None
    folder_id: uuid.UUID | None = None
    relative_path: str | None = None


# ---- input hygiene ------------------------------------------------------------------------------
def clean_display_name(raw: str) -> str:
    """The filename is display-only. NUL/control characters are refused, directories are dropped."""
    if _CONTROL.search(raw or ""):
        raise UploadError(422, "invalid_filename", "The file name contains control characters.")
    name = unicodedata.normalize("NFC", raw.replace("\\", "/").split("/")[-1]).strip()
    if not name or name in (".", ".."):
        raise UploadError(422, "invalid_filename", "The file needs a name.")
    if len(name) > 255:
        raise UploadError(422, "invalid_filename", "The file name is longer than 255 characters.")
    return name


def normalize_relative_path(raw: str | None) -> list[str]:
    """Folder segments from a browser relative path ("Day 1/Stage/IMG_1.jpg" -> ["Day 1", "Stage"]).

    The path is only a HINT for which folders to create under the chosen album. Absolute paths,
    drive prefixes, UNC paths, `..`, control characters and absurd depth are refused."""
    if not raw:
        return []
    if _CONTROL.search(raw):
        raise UploadError(422, "invalid_path", "The folder path contains control characters.")
    text_ = raw.replace("\\", "/")
    if text_.startswith("/") or re.match(r"^[A-Za-z]:", text_):
        raise UploadError(422, "invalid_path", "Absolute folder paths are not accepted.")
    parts = [unicodedata.normalize("NFC", p).strip() for p in text_.split("/")]
    parts = [p for p in parts if p not in ("", ".")]
    if any(p == ".." for p in parts):
        raise UploadError(422, "invalid_path", "Folder paths must not contain '..'.")
    folders = parts[:-1]  # the last segment is the file itself
    if len(folders) > min(8, MAX_FOLDER_DEPTH):
        raise UploadError(422, "invalid_path", "The folder structure is too deep.")
    if any(len(p) > 80 for p in folders):
        raise UploadError(422, "invalid_path", "A folder name is longer than 80 characters.")
    return folders


def request_hash(req: NewUpload, folders: list[str]) -> str:
    payload = json.dumps(
        [
            req.filename,
            req.size,
            req.content_type,
            req.sha256 or "",
            str(req.album_id or ""),
            str(req.folder_id or ""),
            folders,
        ],
        ensure_ascii=False,
    )
    return hashlib.sha256(payload.encode()).hexdigest()


def plan_parts(size: int) -> tuple[str, int | None, int | None]:
    """Single PUT up to the threshold, otherwise multipart with a part size that keeps the part
    count within the provider limit (and never below the 5 MiB minimum for non-final parts)."""
    s = get_settings()
    if size <= s.upload_multipart_threshold_bytes:
        return "single", None, None
    part = max(s.upload_part_bytes, -(-size // s.upload_max_parts))
    part = -(-part // MIB) * MIB
    return "multipart", part, -(-size // part)


def _now() -> datetime:
    return datetime.now(UTC)


def _store(registry: StorageRegistry, session: UploadSession) -> ObjectStore:
    return resolve(registry, session.provider, session.bucket)


# ---- initiate -----------------------------------------------------------------------------------
def initiate(
    db: Session,
    registry: StorageRegistry,
    user: User,
    event: Event,
    req: NewUpload,
    idempotency_key: str,
) -> tuple[UploadSession, bool]:
    """Create (or replay) an upload session. Returns (session, created)."""
    s = get_settings()
    if not IDEMPOTENCY_RE.match(idempotency_key or ""):
        raise UploadError(
            422, "invalid_idempotency_key", "Idempotency-Key must be 8-128 URL-safe characters."
        )
    if event.state != "active":
        raise UploadError(
            409, "event_archived", "This event is archived and no longer accepts photos."
        )

    req.filename = clean_display_name(req.filename)
    try:
        imagepolicy.check_declared(req.content_type, req.filename)
    except imagepolicy.Rejected as exc:
        raise UploadError(415, exc.code) from None
    if req.size <= 0:
        raise UploadError(400, "empty_file")
    if req.size > s.max_upload_bytes:
        raise UploadError(
            413, "too_large", f"The file is larger than {s.max_upload_bytes // MIB} MB."
        )
    if req.sha256 is not None and not re.fullmatch(r"[0-9a-fA-F]{64}", req.sha256):
        raise UploadError(422, "invalid_digest", "sha256 must be 64 hex characters.")
    folders = normalize_relative_path(req.relative_path)
    if req.folder_id and not req.album_id:
        raise UploadError(422, "folder_requires_album", "folder_id requires album_id.")
    if folders and not req.album_id:
        raise UploadError(422, "album_required", "Choose an album to import a folder into.")

    store = registry.default_adapter
    if not (
        store.capabilities.presigned_put
        and (store.capabilities.multipart or req.size <= s.upload_multipart_threshold_bytes)
    ):
        raise UploadError(
            409,
            "direct_upload_unavailable",
            "Direct uploads are not enabled for this deployment; use the standard upload.",
        )

    rhash = request_hash(req, folders)
    existing = db.scalar(
        select(UploadSession).where(
            UploadSession.event_id == event.id,
            UploadSession.created_by == user.id,
            UploadSession.idempotency_key == idempotency_key,
        )
    )
    if existing is not None:
        if existing.request_hash != rhash:
            raise UploadError(
                409,
                "idempotency_conflict",
                "This Idempotency-Key was already used for a different upload.",
            )
        return _lazy_expire(db, registry, existing), False

    # destination must belong to THIS event (never trust ids from the client)
    if req.album_id and not db.scalar(
        select(Album.id).where(Album.id == req.album_id, Album.event_id == event.id)
    ):
        raise UploadError(404, "album_not_found", "Album not found.")
    if req.folder_id and not db.scalar(
        select(Folder.id).where(Folder.id == req.folder_id, Folder.album_id == req.album_id)
    ):
        raise UploadError(404, "folder_not_found", "Folder not found.")

    mode, part_size, part_count = plan_parts(req.size)
    now = _now()
    org = usage.lock_org(db, event.org_id)  # serialises quota decisions for this workspace

    # replay may have raced with us while we waited for the lock
    again = db.scalar(
        select(UploadSession).where(
            UploadSession.event_id == event.id,
            UploadSession.created_by == user.id,
            UploadSession.idempotency_key == idempotency_key,
        )
    )
    if again is not None:
        db.rollback()
        return again, False

    try:  # Phase 22: the plan's Frames, a suspended workspace
        entitlements.check_upload(db, org, event)
    except entitlements.PlanLimit as exc:
        db.rollback()
        raise UploadError(
            423 if exc.code == "workspace_suspended" else 402, exc.code, exc.message, **exc.extra
        ) from None

    active = db.execute(
        select(func.count(), func.coalesce(func.sum(UploadSession.declared_size), 0)).where(
            UploadSession.event_id == event.id, UploadSession.state.in_(UPLOAD_ACTIVE_STATES)
        )
    ).one()
    if (
        active[0] >= s.upload_max_pending_sessions_per_event
        or active[1] + req.size > s.upload_max_pending_bytes_per_event
    ):
        db.rollback()
        raise UploadError(
            429,
            "too_many_pending_uploads",
            "Too many uploads are in progress for this event. Wait for some to finish.",
        )

    session = UploadSession(
        id=uuid.uuid4(),
        org_id=event.org_id,
        event_id=event.id,
        created_by=user.id,
        album_id=req.album_id,
        folder_id=req.folder_id,
        folder_path="/".join(folders) or None,
        idempotency_key=idempotency_key,
        request_hash=rhash,
        display_filename=req.filename,
        declared_size=req.size,
        declared_content_type=req.content_type,
        declared_sha256=req.sha256.lower() if req.sha256 else None,
        mode=mode,
        provider=store.name,
        bucket=store.bucket,
        part_size=part_size,
        part_count=part_count,
        state="created",
        expires_at=now + timedelta(minutes=s.upload_session_ttl_minutes),
        staging_key="",
    )
    session.staging_key = staging_key(event.org_id, event.id, session.id)
    db.add(session)
    try:
        db.flush()
        usage.reserve(db, org, session, req.size)
    except usage.QuotaExceeded as exc:
        db.rollback()
        raise UploadError(
            413,
            "quota_exceeded",
            "Not enough storage left in this workspace for this file.",
            available_bytes=exc.available,
        ) from None
    except IntegrityError:  # lost an idempotency race: the other request wins, we replay it
        db.rollback()
        winner = db.scalar(
            select(UploadSession).where(
                UploadSession.event_id == event.id,
                UploadSession.created_by == user.id,
                UploadSession.idempotency_key == idempotency_key,
            )
        )
        if winner is None:
            raise
        return winner, False
    try:
        if mode == "multipart":
            session.upload_id = store.create_multipart(session.staging_key, req.content_type)
    except StorageError as exc:
        db.rollback()
        raise _storage_failure(exc) from None
    audit(
        db,
        "upload.initiate",
        org_id=event.org_id,
        event_id=event.id,
        actor=user.id,
        object_type="upload_session",
        object_id=session.id,
        bytes=req.size,
        mode=mode,
    )
    db.commit()
    return session, True


def _storage_failure(exc: StorageError) -> UploadError:
    if isinstance(exc, UnsupportedCapability):
        return UploadError(
            409, "direct_upload_unavailable", "Direct uploads are not available here."
        )
    if exc.retryable:
        return UploadError(
            503, "storage_unavailable", "The storage service is busy. Try again in a moment."
        )
    return UploadError(502, "storage_error", "The storage service refused the request.")


# ---- signing ------------------------------------------------------------------------------------
def part_size_of(session: UploadSession, number: int) -> int:
    assert session.part_size and session.part_count
    if number < session.part_count:
        return session.part_size
    return session.declared_size - session.part_size * (session.part_count - 1)


def sign_urls(
    db: Session, registry: StorageRegistry, session: UploadSession, parts: list[int] | None
) -> list[dict]:
    """Fresh signed URLs for a session that is still active (this is also how a URL is renewed)."""
    s = get_settings()
    session = _lazy_expire(db, registry, session)
    if session.state not in ("created", "uploading"):
        raise UploadError(409, f"upload_{session.state}", f"This upload is {session.state}.")
    store = _store(registry, session)
    ttl = s.upload_signed_url_ttl_seconds
    try:
        if session.mode == "single":
            urls = [
                {
                    "number": 1,
                    "size": session.declared_size,
                    "method": "PUT",
                    "url": store.presign_put(
                        session.staging_key,
                        ttl,
                        content_length=session.declared_size,
                        content_type=session.declared_content_type,
                    ),
                    "headers": {"Content-Type": session.declared_content_type},
                }
            ]
        else:
            wanted = sorted(set(parts or []))
            if not wanted:
                raise UploadError(422, "parts_required", "Name the part numbers you need URLs for.")
            if len(wanted) > s.upload_max_part_urls_per_call:
                raise UploadError(
                    422,
                    "too_many_parts",
                    f"At most {s.upload_max_part_urls_per_call} part URLs per request.",
                )
            if wanted[0] < 1 or wanted[-1] > (session.part_count or 0):
                raise UploadError(422, "invalid_part", "Part number out of range.")
            urls = [
                {
                    "number": n,
                    "size": part_size_of(session, n),
                    "method": "PUT",
                    "url": store.presign_part(
                        session.staging_key,
                        session.upload_id or "",
                        n,
                        ttl,
                        content_length=part_size_of(session, n),
                    ),
                    "headers": {},
                }
                for n in wanted
            ]
    except StorageError as exc:
        raise _storage_failure(exc) from None
    if session.state == "created":
        _cas(db, session, {"created"}, "uploading")
        db.commit()
    return urls


def authoritative_parts(registry: StorageRegistry, session: UploadSession) -> list[PartInfo]:
    """What the provider REALLY holds (the browser's own bookkeeping is never trusted)."""
    if session.mode != "multipart" or session.state not in ("created", "uploading", "finalizing"):
        return []
    try:
        return _store(registry, session).list_parts(session.staging_key, session.upload_id or "")
    except ObjectNotFound:
        return []
    except StorageError as exc:
        raise _storage_failure(exc) from None


# ---- state machine ------------------------------------------------------------------------------
def _cas(
    db: Session, session: UploadSession, from_states: set[str], to_state: str, **values
) -> bool:
    """Compare-and-set the session state; exactly one concurrent caller wins."""
    res = db.execute(
        update(UploadSession)
        .where(UploadSession.id == session.id, UploadSession.state.in_(from_states))
        .values(state=to_state, updated_at=text("now()"), **values)
    )
    db.refresh(session)
    return res.rowcount == 1


def _lazy_expire(db: Session, registry: StorageRegistry, session: UploadSession) -> UploadSession:
    if session.state in ("created", "uploading") and session.expires_at <= _now():
        expire(db, registry, session)
    return session


def _cleanup_staging(
    registry: StorageRegistry, session: UploadSession, abort_multipart: bool
) -> None:
    """Best effort: anything left behind is found and removed by the stale-staging sweep."""
    try:
        store = _store(registry, session)
        if abort_multipart and session.mode == "multipart" and session.upload_id:
            store.abort_multipart(session.staging_key, session.upload_id)
        store.delete_all_versions(session.staging_key)
    except Exception as exc:  # noqa: BLE001
        log.warning("staging cleanup deferred for session %s: %s", session.id, type(exc).__name__)


def _settle(
    db: Session, session: UploadSession, to_state: str, reason: str, failure_code: str | None = None
) -> None:
    usage.release(db, session, reason)
    session.state = to_state
    session.failure_code = failure_code
    session.finalized_at = _now()
    session.updated_at = _now()


def cancel(
    db: Session, registry: StorageRegistry, user: User, session: UploadSession
) -> UploadSession:
    if session.state == "canceled":
        return session
    held = session.reserved_bytes
    if not _cas(
        db,
        session,
        {"created", "uploading"},
        "canceled",
        reserved_bytes=0,  # settled sessions hold nothing (a CHECK constraint enforces it)
        finalized_at=text("now()"),
    ):
        raise UploadError(
            409,
            f"upload_{session.state}",
            f"This upload is {session.state} and cannot be canceled.",
        )
    usage.record_release(db, session, held, "canceled")
    audit(
        db,
        "upload.cancel",
        org_id=session.org_id,
        event_id=session.event_id,
        actor=user.id,
        object_type="upload_session",
        object_id=session.id,
    )
    db.commit()
    _cleanup_staging(registry, session, abort_multipart=True)
    return session


def expire(db: Session, registry: StorageRegistry, session: UploadSession) -> bool:
    held = session.reserved_bytes
    if not _cas(
        db,
        session,
        {"created", "uploading"},
        "expired",
        failure_code="expired",
        reserved_bytes=0,
        finalized_at=text("now()"),
    ):
        return False
    usage.record_release(db, session, held, "expired")
    db.commit()
    _cleanup_staging(registry, session, abort_multipart=True)
    return True


def expire_stale(db: Session, registry: StorageRegistry, limit: int = 200) -> int:
    """Expire sessions past their deadline (also frees their reservation). Safe to rerun."""
    rows = db.scalars(
        select(UploadSession)
        .where(
            UploadSession.state.in_(("created", "uploading")), UploadSession.expires_at <= _now()
        )
        .order_by(UploadSession.expires_at)
        .limit(limit)
    ).all()
    return sum(1 for r in rows if expire(db, registry, r))


# ---- finalize -----------------------------------------------------------------------------------
@dataclass
class Finalized:
    session: UploadSession
    asset: MediaAsset | None
    duplicate: bool


def _scratch_file() -> Path:
    fd, name = tempfile.mkstemp(prefix="afm-verify-", suffix=".bin")
    os.close(fd)
    return Path(name)


def _reject(
    db: Session, registry: StorageRegistry, session: UploadSession, code: str
) -> UploadError:
    _settle(db, session, "rejected", "rejected:" + code, failure_code=code)
    audit(
        db,
        "upload.reject",
        org_id=session.org_id,
        event_id=session.event_id,
        actor=session.created_by,
        object_type="upload_session",
        object_id=session.id,
        code=code,
    )
    db.commit()
    _cleanup_staging(registry, session, abort_multipart=True)
    if code in ("unsupported_format", "heic_unsupported", "raw_unsupported", "type_mismatch"):
        status = 415
    elif code in ("duplicate_in_trash", "album_not_found"):
        status = 409
    else:
        status = 422
    return UploadError(status, code)


def finalize(
    db: Session, registry: StorageRegistry, user: User, session: UploadSession
) -> Finalized:
    """Verify the staged bytes and turn them into an asset. Idempotent: a repeat call returns the
    same result, and nothing is charged or created twice."""
    with profiling.record("direct_finalize", mode=session.mode, bytes=session.declared_size):
        return _finalize(db, registry, user, session)


def _finalize(
    db: Session, registry: StorageRegistry, user: User, session: UploadSession
) -> Finalized:
    s = get_settings()
    if session.state == "verified":
        return Finalized(
            session,
            db.get(MediaAsset, session.asset_id) if session.asset_id else None,
            session.duplicate_of is not None,
        )
    session = _lazy_expire(db, registry, session)
    if session.state in ("rejected", "canceled", "expired"):
        raise UploadError(
            409,
            f"upload_{session.state}",
            f"This upload is {session.state}.",
            failure_code=session.failure_code,
        )
    event_state = db.scalar(select(Event.state).where(Event.id == session.event_id))
    if event_state != "active":  # archived while the file was on its way: still resumable later
        raise UploadError(
            409, "event_archived", "This event is archived and no longer accepts photos."
        )
    t_claim = profiling.lap()
    taken = _cas(db, session, {"created", "uploading"}, "finalizing")
    if not taken:  # someone else is finalizing: allow takeover only of a stale lease
        res = db.execute(
            update(UploadSession)
            .where(
                UploadSession.id == session.id,
                UploadSession.state == "finalizing",
                UploadSession.updated_at < _now() - timedelta(seconds=FINALIZE_LEASE_SECONDS),
            )
            .values(updated_at=text("now()"))
        )
        db.refresh(session)
        if res.rowcount != 1:
            if session.state == "verified":
                return Finalized(
                    session,
                    db.get(MediaAsset, session.asset_id) if session.asset_id else None,
                    session.duplicate_of is not None,
                )
            raise UploadError(
                409, "finalizing", "This upload is already being finalized. Try again shortly."
            )
    db.commit()

    store = _store(registry, session)
    scratch: Path | None = None
    revert_to = "uploading"
    lap = profiling.lap_to("claim_session_db", t_claim)
    try:
        # 1. make the staged object whole and look at what the provider really holds ----------
        try:
            if session.mode == "multipart":
                parts = store.list_parts(session.staging_key, session.upload_id or "")
                expected = {
                    n: part_size_of(session, n) for n in range(1, (session.part_count or 0) + 1)
                }
                have = {p.part_number: p.size for p in parts}
                missing = sorted(n for n in expected if have.get(n) != expected[n])
                if missing:
                    raise UploadError(
                        409,
                        "parts_missing",
                        "Some parts have not arrived yet.",
                        missing=missing[:200],
                    )
                if set(have) - set(expected):
                    raise _reject(db, registry, session, "size_mismatch")
                meta = store.complete_multipart(session.staging_key, session.upload_id or "", parts)
            else:
                meta = store.stat(session.staging_key)
        except ObjectNotFound:
            # nothing there yet (or the multipart upload was already completed by an earlier,
            # interrupted finalize): look for the finished object before giving up
            try:
                meta = store.stat(session.staging_key)
            except ObjectNotFound:
                raise UploadError(
                    409, "upload_missing", "The file has not arrived in storage yet."
                ) from None
        if meta.size != session.declared_size:
            raise _reject(db, registry, session, "size_mismatch")
        lap = profiling.lap_to("staging_stat_or_complete", lap)

        # 2. stream the staged bytes once: hash while copying into a private scratch file ----
        scratch = _scratch_file()
        sha, size = hashlib.sha256(), 0
        with scratch.open("wb") as out:
            for chunk in store.iter_chunks(session.staging_key):
                size += len(chunk)
                if size > session.declared_size:
                    raise _reject(db, registry, session, "size_mismatch")
                with profiling.stage("sha256"):
                    sha.update(chunk)
                out.write(chunk)
        if size != session.declared_size:
            raise _reject(db, registry, session, "size_mismatch")
        digest = sha.hexdigest()
        if session.declared_sha256 and session.declared_sha256 != digest:
            raise _reject(db, registry, session, "digest_mismatch")
        profiling.count("scratch_bytes", size)
        lap = profiling.lap_to("staging_read_and_scratch_write_incl_sha256", lap)

        # 3. is it really a photo we accept? ------------------------------------------------
        try:
            facts = imagepolicy.inspect_file(scratch, s.max_decoded_pixels, s.max_image_frames)
        except imagepolicy.Rejected as exc:
            raise _reject(db, registry, session, exc.code) from None
        lap = profiling.lap_to("inspect_headers_exif", lap)

        # 4. exact duplicate inside THIS event: reuse, store nothing, charge nothing ----------
        existing = db.scalar(
            select(MediaAsset).where(
                MediaAsset.event_id == session.event_id, MediaAsset.sha256 == digest
            )
        )
        lap = profiling.lap_to("duplicate_check_db", lap)
        if existing is not None:
            return _finish_duplicate(db, registry, session, existing)

        # 5. promote the VERIFIED bytes to a server-only canonical key ------------------------
        asset_id = uuid.uuid4()
        ckey = canonical_key(session.org_id, session.event_id, asset_id, "original")
        with scratch.open("rb") as fh:
            cmeta = store.put_stream(ckey, fh, size, facts.content_type, sha256_hex=digest)
        if cmeta.size != size:  # the provider must report exactly what we sent
            store.delete_all_versions(ckey)
            raise UploadError(502, "storage_error", "Stored size did not match; try again.")
        lap = profiling.lap_to("canonical_put", lap)

        # 6. ONE transaction: asset + original row + job + quota commit + session verified ----
        try:
            folder_id = _resolve_folder(db, session)
            asset = MediaAsset(
                id=asset_id,
                org_id=session.org_id,
                event_id=session.event_id,
                album_id=session.album_id,
                folder_id=folder_id,
                original_filename=session.display_filename,
                content_type=facts.content_type,
                byte_size=size,
                sha256=digest,
                uploaded_by=session.created_by,
                width=facts.width,
                height=facts.height,
                captured_at=facts.captured_at,
                camera_make=facts.camera_make,
                camera_model=facts.camera_model,
                exif_orientation=facts.exif_orientation,
                image_format=facts.format,
            )
            review.hold_if_needed(db, db.get(Event, session.event_id), asset, session.created_by)
            db.add(asset)
            db.flush()
            db.add(
                StorageObject(
                    org_id=session.org_id,
                    asset_id=asset_id,
                    kind="original",
                    backend=store.name,
                    bucket=store.bucket,
                    key=ckey,
                    content_type=facts.content_type,
                    byte_size=size,
                    sha256=digest,
                    etag=cmeta.etag,
                    version_id=cmeta.version_id,
                    checksum_source="server_stream_sha256",
                )
            )
            jobs.enqueue(db, jobs.PROCESS_ASSET, asset, jobs.process_asset_key(asset_id))
            usage.commit(db, session, "verified")
            session.state, session.asset_id = "verified", asset_id
            session.finalized_at = session.updated_at = _now()
            audit(
                db,
                "upload.verified",
                org_id=session.org_id,
                event_id=session.event_id,
                actor=session.created_by,
                object_type="asset",
                object_id=asset_id,
                bytes=size,
            )
            db.commit()
            lap = profiling.lap_to("db_rows_and_commit", lap)
        except UploadError as exc:  # e.g. the album was deleted while the file was uploading
            db.rollback()
            store.delete_all_versions(ckey)
            raise _reject(db, registry, session, exc.code) from None
        except IntegrityError:
            # lost a race with a concurrent upload of the same bytes: reuse the winner
            db.rollback()
            store.delete_all_versions(ckey)
            winner = db.scalar(
                select(MediaAsset).where(
                    MediaAsset.event_id == session.event_id, MediaAsset.sha256 == digest
                )
            )
            if winner is None:
                raise
            db.refresh(session)
            return _finish_duplicate(db, registry, session, winner)
        except BaseException:
            db.rollback()
            try:
                store.delete_all_versions(ckey)  # nothing references it yet
            except StorageError:
                log.warning("orphan canonical object left for the sweep (session %s)", session.id)
            raise
        _cleanup_staging(registry, session, abort_multipart=False)
        profiling.lap_to("staging_cleanup", lap)
        return Finalized(session, asset, False)
    except UploadError as exc:
        _revert(db, session, revert_to, exc)
        raise
    except StorageError as exc:
        _revert(db, session, revert_to, None)
        raise _storage_failure(exc) from None
    finally:
        if scratch is not None:
            scratch.unlink(missing_ok=True)


def _revert(db: Session, session: UploadSession, to_state: str, exc: UploadError | None) -> None:
    """A recoverable problem (parts still missing, provider busy): the client may call complete again."""
    db.rollback()
    db.refresh(session)
    if session.state == "finalizing" and (
        exc is None
        or exc.code in ("parts_missing", "upload_missing", "storage_unavailable", "storage_error")
    ):
        _cas(db, session, {"finalizing"}, to_state)
        db.commit()


def _finish_duplicate(
    db: Session, registry: StorageRegistry, session: UploadSession, existing: MediaAsset
) -> Finalized:
    if existing.deleted_at is not None:
        raise _reject(db, registry, session, "duplicate_in_trash")
    usage.release(db, session, "duplicate")
    session.state, session.asset_id, session.duplicate_of = "verified", existing.id, existing.id
    session.finalized_at = session.updated_at = _now()
    audit(
        db,
        "upload.duplicate",
        org_id=session.org_id,
        event_id=session.event_id,
        actor=session.created_by,
        object_type="asset",
        object_id=existing.id,
    )
    db.commit()
    _cleanup_staging(registry, session, abort_multipart=False)
    return Finalized(session, existing, True)


def _resolve_folder(db: Session, session: UploadSession) -> uuid.UUID | None:
    """Check the destination still exists and create (once) the folders a browser folder import
    asked for, under the chosen album."""
    if session.album_id is None:
        return None
    album = db.execute(
        select(Album).where(Album.id == session.album_id).with_for_update()
    ).scalar_one_or_none()
    if album is None or album.event_id != session.event_id:
        raise UploadError(404, "album_not_found", "Album not found.")
    if not session.folder_path:
        if session.folder_id and not db.scalar(
            select(Folder.id).where(Folder.id == session.folder_id, Folder.album_id == album.id)
        ):
            raise UploadError(404, "album_not_found", "Folder not found.")
        return session.folder_id
    return ensure_folders(db, album, session.folder_id, session.folder_path.split("/"))


def ensure_folders(
    db: Session, album: Album, parent_id: uuid.UUID | None, names: list[str]
) -> uuid.UUID | None:
    """Find or create (once) a chain of folders under `parent_id` in `album`; returns the last one.
    The caller holds the album row lock so two uploads cannot both create the same folder."""
    parent: Folder | None = db.get(Folder, parent_id) if parent_id else None
    for name in names:
        found = db.scalar(
            select(Folder).where(
                Folder.album_id == album.id,
                func.lower(Folder.name) == name.lower(),
                Folder.parent_id.is_(None) if parent is None else Folder.parent_id == parent.id,
            )
        )
        if found is None:
            depth = 1 if parent is None else parent.depth + 1
            if depth > MAX_FOLDER_DEPTH:
                raise UploadError(422, "invalid_path", "The folder structure is too deep.")
            found = Folder(
                album_id=album.id,
                event_id=album.event_id,
                parent_id=None if parent is None else parent.id,
                name=name,
                depth=depth,
            )
            db.add(found)
            db.flush()
        parent = found
    return parent.id if parent else None
