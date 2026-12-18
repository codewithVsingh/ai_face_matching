"""ZIP downloads: built in the background, kept for a day, removed when the person's access ends.

Why a queue and not a streaming response: a few hundred full-size photos take minutes to read,
strip and pack. Doing that inside a web request ties up a server worker and dies with the
connection. Here a request only records WHAT was asked for; the worker builds the ZIP later.

What makes this safe:
  * The photo list is fixed when the export is requested (from the same visibility rule the gallery
    uses) AND checked again when the ZIP is built, so a photo hidden in between is left out.
  * A guest's ZIP exists only while that guest's session and link are alive. Exit, revocation,
    archiving, expiry or deleting the event all remove it (`expire*`), with a tombstone so the
    stored file is removed even if storage is down at that moment.
  * Guests get opaque file names (`photo-0001.jpg`), originals with all metadata cut out
    (`mediastrip`), web-quality files stamped with the event's watermark.
  * Photographers get their own filenames and byte-exact originals: they are the owners.
"""

from __future__ import annotations

import logging
import os
import re
import shutil
import tempfile
import time
import uuid
import zipfile
from collections.abc import Iterable
from datetime import UTC, datetime, timedelta
from pathlib import Path

from sqlalchemy import and_, delete, or_, select, text, update
from sqlalchemy.orm import Session, sessionmaker

from app import overlay, permissions, tombstones, watermark
from app.config import get_settings
from app.guest_deps import GuestContext, visible_asset_filter
from app.mediastrip import StripError, strip_metadata
from app.models import (
    AccessGrant,
    Event,
    EventAssignment,
    ExportJob,
    GuestSession,
    MediaAsset,
    Membership,
    StorageObject,
)
from app.storage.base import EXT_FOR_TYPE, StorageAdapter, export_key
from app.storage.registry import resolve_obj

log = logging.getLogger("afm.exports")

_ZIP_TIME = (1980, 1, 1, 0, 0, 0)  # a fixed timestamp: a ZIP must not reveal when photos were taken
_CHUNK = 1024 * 1024
_UNSAFE_NAME = re.compile(r'[\x00-\x1f\x7f/\\:*?"<>|]')
_KEEP_EXPIRED_ROWS = timedelta(days=7)
_MAX_ATTEMPTS = 3

MSG_FAILED = "The download could not be prepared. Please try again."
MSG_TOO_BIG = "These photos are too large for one download. Choose fewer photos."


# ---- expiry -----------------------------------------------------------------------------------
def expire(
    db: Session, rows: Iterable[ExportJob], actor: uuid.UUID | None = None
) -> list[uuid.UUID]:
    """End these exports and queue their files for removal. Returns tombstone ids to run after
    the caller commits (`tombstones.run_and_commit`).

    The file's key is derived from the export id, so a ZIP that a worker is writing right now (and
    that is not recorded on the row yet) is covered too."""
    ids: list[uuid.UUID] = []
    for e in rows:
        if e.state == "expired":
            continue
        tombstone = tombstones.record(
            db,
            org_id=e.org_id,
            event_id=e.event_id,
            kind="export",
            subject_id=e.id,
            # a ZIP is deleted from the provider it was written to (NULL = written before Phase 6)
            keys=[tombstones.entry(e.storage_backend, export_key(e.org_id, e.event_id, e.id))],
            actor=actor,
        )
        ids.append(tombstone.id)
        e.state = "expired"
        e.storage_key = None
        e.lease_expires_at = None
    return ids


def expire_for_event(db: Session, event: Event, actor: uuid.UUID | None = None) -> list[uuid.UUID]:
    rows = db.scalars(
        select(ExportJob).where(ExportJob.event_id == event.id, ExportJob.state != "expired")
    ).all()
    return expire(db, rows, actor)


def expire_for_sessions(db: Session, session_ids: Iterable[uuid.UUID]) -> list[uuid.UUID]:
    ids = list(session_ids)
    if not ids:
        return []
    rows = db.scalars(
        select(ExportJob).where(ExportJob.guest_session_id.in_(ids), ExportJob.state != "expired")
    ).all()
    return expire(db, rows)


def sweep(db: Session, storage: StorageAdapter, limit: int = 200) -> dict[str, int]:
    """Expire what is due: past its time, or whose guest session / link has ended."""
    now = datetime.now(UTC)
    rows = db.scalars(
        select(ExportJob)
        .outerjoin(GuestSession, GuestSession.id == ExportJob.guest_session_id)
        .outerjoin(AccessGrant, AccessGrant.id == GuestSession.grant_id)
        .where(
            ExportJob.state != "expired",
            or_(
                ExportJob.expires_at <= now,
                GuestSession.revoked_at.is_not(None),
                GuestSession.expires_at <= now,
                AccessGrant.revoked_at.is_not(None),
                and_(AccessGrant.expires_at.is_not(None), AccessGrant.expires_at <= now),
            ),
        )
        .limit(limit)
        .with_for_update(of=ExportJob, skip_locked=True)
    ).all()
    tombstone_ids = expire(db, rows)
    old = now - _KEEP_EXPIRED_ROWS
    pruned = db.execute(
        delete(ExportJob).where(ExportJob.state == "expired", ExportJob.expires_at <= old)
    ).rowcount
    # routine ZIP expiry is not an event worth keeping proof of for long (the file is gone)
    db.execute(
        text(
            "DELETE FROM deletion_tombstone WHERE kind = 'export' AND completed_at IS NOT NULL "
            "AND completed_at < now() - interval '7 days'"
        )
    )
    db.commit()
    tombstones.run_and_commit(db, storage, tombstone_ids)
    return {"exports_expired": len(tombstone_ids), "export_rows_pruned": pruned}


# ---- building ---------------------------------------------------------------------------------
_CLAIM_SQL = text(
    """
    UPDATE export_job SET state = 'running', attempts = attempts + 1,
           lease_expires_at = now() + make_interval(secs => :lease)
    WHERE id = (
        SELECT id FROM export_job
        WHERE expires_at > now()
          AND (state = 'queued' OR (state = 'running' AND lease_expires_at < now()))
        ORDER BY created_at
        LIMIT 1
        FOR UPDATE SKIP LOCKED
    )
    RETURNING id, attempts
    """
)


class _Gone(Exception):
    """The export was ended (or its requester lost access) while it was being built."""


def run_one(session_factory: sessionmaker, storage: StorageAdapter) -> bool:
    """Build at most one ZIP. False when nothing was waiting."""
    with session_factory() as db:
        claimed = db.execute(_CLAIM_SQL, {"lease": get_settings().job_lease_seconds}).first()
        db.commit()
        if claimed is None:
            return False
        export_id, attempts = claimed
        try:
            _build(db, storage, export_id)
        except _Gone:
            db.rollback()
            log.info("export %s ended while building", export_id)
        except Exception:
            db.rollback()
            log.exception("export %s failed (attempt %s)", export_id, attempts)
            _after_failure(db, storage, export_id, attempts)
        return True


def _after_failure(
    db: Session, storage: StorageAdapter, export_id: uuid.UUID, attempts: int
) -> None:
    export = db.get(ExportJob, export_id, populate_existing=True)
    if export is None or export.state != "running":
        return
    _discard_blob(storage, export)
    if attempts >= _MAX_ATTEMPTS:
        export.state, export.error, export.lease_expires_at = "failed", MSG_FAILED, None
        export.finished_at = datetime.now(UTC)
    else:
        export.state, export.lease_expires_at = "queued", None
    db.commit()


def _discard_blob(storage: StorageAdapter, export: ExportJob) -> None:
    try:
        storage.delete(export_key(export.org_id, export.event_id, export.id))
    except Exception:
        log.warning("could not remove a partial export file", exc_info=True)


def _finish_failed(db: Session, export: ExportJob, message: str) -> None:
    export.state, export.error, export.lease_expires_at = "failed", message, None
    export.finished_at = datetime.now(UTC)
    db.commit()


def _plan(db: Session, export: ExportJob) -> tuple[str, list[MediaAsset], Event] | None:
    """Re-check, now, that the requester still has access, and list the photos they may get.
    None means access is gone (the export is ended)."""
    now = datetime.now(UTC)
    event = db.get(Event, export.event_id)
    if event is None or event.state != "active":
        return None
    order = (MediaAsset.captured_at.asc().nulls_last(), MediaAsset.created_at, MediaAsset.id)
    ids = [uuid.UUID(i) for i in export.asset_ids]
    if export.guest_session_id is not None:
        row = db.execute(
            select(GuestSession, AccessGrant)
            .join(AccessGrant, AccessGrant.id == GuestSession.grant_id)
            .where(
                GuestSession.id == export.guest_session_id,
                GuestSession.revoked_at.is_(None),
                GuestSession.expires_at > now,
                AccessGrant.revoked_at.is_(None),
                or_(AccessGrant.expires_at.is_(None), AccessGrant.expires_at > now),
                AccessGrant.can_download.is_(True),
            )
        ).first()
        if row is None:
            return None
        ctx = GuestContext(session=row[0], grant=row[1], event=event)
        # a link that was switched to web quality since the request must not hand out originals
        quality = export.quality if row[1].download_quality == export.quality else "web"
        assets = db.scalars(
            select(MediaAsset)
            .where(MediaAsset.id.in_(ids), *visible_asset_filter(ctx))
            .order_by(*order)
        ).all()
        return quality, list(assets), event
    member = db.scalar(
        select(Membership).where(
            Membership.user_id == export.user_id,
            Membership.org_id == event.org_id,
        )
    )
    if member is None or not permissions.has_perm(member.role, member.permissions, "exports"):
        return None
    if (
        member.role in permissions.EVENT_SCOPED_ROLES
        and db.scalar(
            select(EventAssignment.id).where(
                EventAssignment.event_id == event.id,
                EventAssignment.user_id == export.user_id,
                or_(EventAssignment.expires_at.is_(None), EventAssignment.expires_at > datetime.now(UTC)),
            )
        )
        is None
    ):
        return None
    assets = db.scalars(
        select(MediaAsset)
        .where(
            MediaAsset.id.in_(ids), MediaAsset.event_id == event.id, MediaAsset.status == "ready"
        )
        .order_by(*order)
    ).all()
    return export.quality, list(assets), event


def safe_filename(name: str, fallback: str) -> str:
    cleaned = _UNSAFE_NAME.sub("_", Path(name.replace("\\", "/")).name).strip(" .")
    return cleaned[:150] or fallback


def _unique(name: str, used: set[str]) -> str:
    base, dot, ext = name.rpartition(".")
    if not dot:
        base, ext = name, ""
    candidate, n = name, 1
    while candidate.lower() in used:
        n += 1
        candidate = f"{base} ({n}){'.' + ext if ext else ''}"
    used.add(candidate.lower())
    return candidate


def _zip_info(name: str) -> zipfile.ZipInfo:
    info = zipfile.ZipInfo(name, date_time=_ZIP_TIME)
    info.compress_type = zipfile.ZIP_STORED  # photos are already compressed; stored is fast
    info.external_attr = 0o600 << 16
    return info


def _heartbeat(db: Session, export_id: uuid.UUID) -> None:
    """Extend the lease; raise _Gone when the export was ended meanwhile."""
    res = db.execute(
        update(ExportJob)
        .where(ExportJob.id == export_id, ExportJob.state == "running")
        .values(
            lease_expires_at=datetime.now(UTC) + timedelta(seconds=get_settings().job_lease_seconds)
        )
    )
    db.commit()
    if res.rowcount == 0:
        raise _Gone


def _build(db: Session, storage: StorageAdapter, export_id: uuid.UUID) -> None:
    export = db.get(ExportJob, export_id, populate_existing=True)
    if export is None or export.state != "running":
        return
    settings = get_settings()
    plan = _plan(db, export)
    if plan is None:
        tombstone_ids = expire(db, [export])
        db.commit()
        tombstones.run_and_commit(db, storage, tombstone_ids)
        return
    quality, assets, event = plan
    if not assets:
        _finish_failed(db, export, "None of these photos are available any more.")
        return

    staff = export.user_id is not None
    cap = settings.export_max_bytes_staff if staff else settings.export_max_bytes
    objects = {
        (o.asset_id, o.kind): o
        for o in db.scalars(
            select(StorageObject).where(StorageObject.asset_id.in_([a.id for a in assets]))
        )
    }
    want = "original" if quality == "original" else "preview"
    stamp = None if staff else overlay.resolve(db, event)  # guests only; originals are never stamped
    org_id, event_id = export.org_id, export.event_id

    fd, tmp_name = tempfile.mkstemp(prefix="afm-export-", suffix=".zip")
    os.close(fd)
    tmp = Path(tmp_name)
    skipped = 0
    included = 0
    used: set[str] = set()
    try:
        with zipfile.ZipFile(tmp, "w", allowZip64=True) as zf:
            last_beat = time.monotonic()
            for n, asset in enumerate(assets, start=1):
                if time.monotonic() - last_beat > 10:
                    _heartbeat(db, export_id)
                    last_beat = time.monotonic()
                obj = objects.get((asset.id, want))
                store = resolve_obj(storage, obj) if obj is not None else None
                if obj is None or not store.exists(obj.key):
                    skipped += 1
                    continue
                ext = EXT_FOR_TYPE.get(obj.content_type, "jpg")
                if staff:
                    name = _unique(
                        safe_filename(
                            asset.original_filename
                            if quality == "original"
                            else f"{Path(asset.original_filename).stem}.jpg",
                            f"photo-{str(asset.id)[:8]}.{ext}",
                        ),
                        used,
                    )
                else:
                    name = f"photo-{n:04d}.{ext}"
                    used.add(name)
                try:
                    if staff and quality == "original":
                        with (
                            zf.open(_zip_info(name), "w", force_zip64=True) as dst,
                            store.open(obj.key) as src,
                        ):
                            shutil.copyfileobj(src, dst, _CHUNK)
                    else:
                        data = store.read_bytes(obj.key)
                        if quality == "original":
                            data = strip_metadata(data)
                        elif stamp:
                            data = watermark.watermarked(
                                obj.sha256, lambda k=obj.key, st=store: st.read_bytes(k), stamp
                            )
                        zf.writestr(_zip_info(name), data)
                except StripError:
                    skipped += (
                        1  # fail closed: a file whose metadata cannot be removed is not given
                    )
                    used.discard(name.lower())
                    continue
                included += 1
                if tmp.stat().st_size > cap:
                    _finish_failed(db, export, MSG_TOO_BIG)
                    return
        if included == 0:
            _finish_failed(db, export, MSG_FAILED)
            return
        size = tmp.stat().st_size
        _heartbeat(db, export_id)
        key = export_key(org_id, event_id, export_id)
        storage.put_file(key, tmp)  # moves the file into storage
        now = datetime.now(UTC)
        res = db.execute(
            update(ExportJob)
            .where(ExportJob.id == export_id, ExportJob.state == "running")
            .values(
                state="ready",
                storage_key=key,
                storage_backend=storage.name,  # the provider the ZIP was just written to
                byte_size=size,
                file_count=included,
                finished_at=now,
                expires_at=now + timedelta(hours=settings.export_ttl_hours),
                lease_expires_at=None,
                error=(
                    f"{skipped} photo(s) could not be prepared and were left out."
                    if skipped
                    else None
                ),
            )
        )
        db.commit()
        if res.rowcount == 0:  # ended while we were finishing: do not leave the file behind
            storage.delete(key)
            raise _Gone
    finally:
        tmp.unlink(missing_ok=True)
