"""Storage quota, reservations and the usage ledger.

Policy (documented in docs/architecture/STORAGE_ARCHITECTURE.md):

* A workspace's quota counts ORIGINAL bytes only, plus the bytes RESERVED by uploads that are still
  in flight. Derivatives (thumbnails, previews), temporary ZIP exports and staging objects are
  measured and shown separately but are not charged: they are regenerable or short-lived. This is
  an engineering default, not a plan promise; pricing/plans are an owner decision.
* The live numbers are always computed from real rows (storage_object, upload_session), so they
  cannot drift. The append-only usage_ledger records every reserve / commit / release exactly once
  (unique per session and entry) and `reconcile` proves the two agree.
* Reservations are serialised per workspace by locking the organization row, so two simultaneous
  uploads can never both squeeze into the last free bytes. A CHECK constraint on upload_session
  guarantees a settled session holds no reservation.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field

from sqlalchemy import func, select, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import (
    UPLOAD_ACTIVE_STATES,
    ExportJob,
    MediaAsset,
    Organization,
    StorageObject,
    UploadSession,
    UsageLedger,
)


class QuotaExceeded(Exception):
    def __init__(self, available: int, requested: int):
        super().__init__("workspace storage quota exceeded")
        self.available = max(available, 0)
        self.requested = requested


def lock_org(db: Session, org_id: uuid.UUID) -> Organization:
    """Serialise quota decisions for one workspace (released at commit/rollback)."""
    org = db.execute(
        select(Organization).where(Organization.id == org_id).with_for_update()
    ).scalar_one()
    return org


def quota_for(org: Organization) -> int | None:
    if org.storage_quota_bytes is not None:
        return org.storage_quota_bytes
    default = get_settings().default_org_quota_bytes
    return default if default else None


def committed_original_bytes(db: Session, org_id: uuid.UUID) -> int:
    return int(
        db.scalar(
            select(func.coalesce(func.sum(StorageObject.byte_size), 0)).where(
                StorageObject.org_id == org_id, StorageObject.kind == "original"
            )
        )
        or 0
    )


def reserved_bytes(db: Session, org_id: uuid.UUID) -> int:
    return int(
        db.scalar(
            select(func.coalesce(func.sum(UploadSession.reserved_bytes), 0)).where(
                UploadSession.org_id == org_id, UploadSession.state.in_(UPLOAD_ACTIVE_STATES)
            )
        )
        or 0
    )


def _ledger(
    db: Session, org_id: uuid.UUID, event_id, session_id, entry: str, size: int, reason: str
) -> bool:
    """Insert one ledger entry; False if this (session, entry) was already recorded."""
    stmt = (
        insert(UsageLedger)
        .values(
            org_id=org_id,
            event_id=event_id,
            session_id=session_id,
            entry=entry,
            bytes=size,
            reason=reason,
        )
        .on_conflict_do_nothing(constraint="uq_usage_ledger_session_entry")
        .returning(UsageLedger.id)
    )
    return db.execute(stmt).scalar() is not None


def reserve(db: Session, org: Organization, session: UploadSession, size: int) -> None:
    """Hold `size` bytes for `session`. The caller must hold the org lock (see `lock_org`)."""
    quota = quota_for(org)
    if quota is not None:
        used = committed_original_bytes(db, org.id) + reserved_bytes(db, org.id)
        if used + size > quota:
            raise QuotaExceeded(quota - used, size)
    session.reserved_bytes = size
    _ledger(db, org.id, session.event_id, session.id, "reserve", size, "upload_initiated")


def release(db: Session, session: UploadSession, reason: str) -> int:
    """Give a session's reservation back exactly once. Returns the bytes released."""
    held = session.reserved_bytes
    if held:
        if _ledger(db, session.org_id, session.event_id, session.id, "release", held, reason):
            session.reserved_bytes = 0
        else:  # already released by an earlier (retried) call
            session.reserved_bytes = 0
            held = 0
    return held


def record_release(db: Session, session: UploadSession, held: int, reason: str) -> None:
    """Ledger entry for a reservation that the CALLER already zeroed in the same UPDATE that
    settled the session (the database refuses a settled session that still holds bytes)."""
    if held:
        _ledger(db, session.org_id, session.event_id, session.id, "release", held, reason)


def commit(db: Session, session: UploadSession, reason: str = "verified") -> int:
    """Turn a reservation into committed usage (the asset's original row is what really counts)."""
    held = session.reserved_bytes
    _ledger(db, session.org_id, session.event_id, session.id, "commit", held, reason)
    session.reserved_bytes = 0
    return held


# ---- reporting ----------------------------------------------------------------------------------
@dataclass
class UsageSummary:
    org_id: uuid.UUID
    quota_bytes: int | None
    original_bytes: int
    preview_bytes: int
    thumbnail_bytes: int
    export_bytes: int
    reserved_bytes: int
    staging_bytes_declared: int
    pending_uploads: int
    charged_bytes: int  # what counts against the quota
    available_bytes: int | None
    notes: list[str] = field(default_factory=list)


def summary(db: Session, org: Organization) -> UsageSummary:
    by_kind = {
        kind: int(total or 0)
        for kind, total in db.execute(
            select(StorageObject.kind, func.sum(StorageObject.byte_size))
            .where(StorageObject.org_id == org.id)
            .group_by(StorageObject.kind)
        )
    }
    export = int(
        db.scalar(
            select(func.coalesce(func.sum(ExportJob.byte_size), 0)).where(
                ExportJob.org_id == org.id, ExportJob.storage_key.is_not(None)
            )
        )
        or 0
    )
    active = db.execute(
        select(func.count(), func.coalesce(func.sum(UploadSession.declared_size), 0)).where(
            UploadSession.org_id == org.id, UploadSession.state.in_(UPLOAD_ACTIVE_STATES)
        )
    ).one()
    reserved = reserved_bytes(db, org.id)
    quota = quota_for(org)
    charged = by_kind.get("original", 0) + reserved
    return UsageSummary(
        org_id=org.id,
        quota_bytes=quota,
        original_bytes=by_kind.get("original", 0),
        preview_bytes=by_kind.get("preview", 0),
        thumbnail_bytes=by_kind.get("thumb", 0),
        export_bytes=export,
        reserved_bytes=reserved,
        staging_bytes_declared=int(active[1]),
        pending_uploads=int(active[0]),
        charged_bytes=charged,
        available_bytes=None if quota is None else max(quota - charged, 0),
        notes=[
            "Quota counts original bytes plus bytes reserved by uploads in flight.",
            "Derivatives, exports and staging are measured but not charged.",
            (
                "These are application numbers, not a provider invoice (requests, egress, "
                "versions, provider rounding are not measured)."
            ),
        ],
    )


def physical(db: Session, org_id: uuid.UUID | None = None) -> dict:
    """What the application believes it HOLDS in storage, by category (Phase 6.5). Deliberately separate
    from the customer's quota: the quota charges originals plus in-flight reservations only, while this
    lists every byte the application knows it stores: originals, previews and thumbnails split into live
    and trashed photos, temporary download ZIPs, and the declared size of unfinished uploads (the staged
    bytes). Objects the database does not know about (orphans) are reported by `storage cleanup`, not here.
    Numbers are the application's own records, never a provider invoice."""
    q = (
        select(
            StorageObject.backend,
            StorageObject.kind,
            MediaAsset.deleted_at.is_not(None).label("trashed"),
            func.count(),
            func.coalesce(func.sum(StorageObject.byte_size), 0),
        )
        .join(MediaAsset, MediaAsset.id == StorageObject.asset_id)
        .group_by(StorageObject.backend, StorageObject.kind, MediaAsset.deleted_at.is_not(None))
    )
    if org_id:
        q = q.where(StorageObject.org_id == org_id)
    rows: dict[str, dict[str, dict[str, int]]] = {}
    for backend, kind, trashed, n, total in db.execute(q):
        bucket = rows.setdefault(backend, {}).setdefault(kind, {})
        bucket["trashed" if trashed else "live"] = int(total)
        bucket["trashed_objects" if trashed else "live_objects"] = int(n)
    eq = select(func.count(), func.coalesce(func.sum(ExportJob.byte_size), 0)).where(
        ExportJob.storage_key.is_not(None)
    )
    uq = select(func.count(), func.coalesce(func.sum(UploadSession.declared_size), 0)).where(
        UploadSession.state.in_(UPLOAD_ACTIVE_STATES)
    )
    if org_id:
        eq = eq.where(ExportJob.org_id == org_id)
        uq = uq.where(UploadSession.org_id == org_id)
    exports = db.execute(eq).one()
    staging = db.execute(uq).one()
    totals = {"live": 0, "trashed": 0}
    for kinds in rows.values():
        for parts in kinds.values():
            totals["live"] += parts.get("live", 0)
            totals["trashed"] += parts.get("trashed", 0)
    return {
        "scope": str(org_id) if org_id else "all workspaces",
        "by_provider": rows,
        "temporary_exports": {"objects": int(exports[0]), "bytes": int(exports[1])},
        "staging_declared": {"unfinished_uploads": int(staging[0]), "bytes": int(staging[1])},
        "photo_files_live_bytes": totals["live"],
        "photo_files_trashed_bytes": totals["trashed"],
        "note": (
            "Quota charges originals + reservations only; this report lists everything the application "
            "stores. It is not a provider invoice and does not see orphans."
        ),
    }


def reconcile(db: Session, org_id: uuid.UUID | None = None) -> list[dict]:
    """Safe-to-rerun consistency report. Returns a list of findings (empty = consistent); never
    changes data."""
    findings: list[dict] = []
    where = "" if org_id is None else "AND s.org_id = :org"
    params = {"org": org_id} if org_id else {}
    q = text(
        f"""
        SELECT s.id, s.state, s.reserved_bytes, s.org_id,
               bool_or(l.entry = 'reserve') AS has_reserve,
               bool_or(l.entry = 'release') AS has_release,
               bool_or(l.entry = 'commit')  AS has_commit,
               s.duplicate_of IS NOT NULL AS is_duplicate,
               coalesce(sum(l.bytes) FILTER (WHERE l.entry = 'reserve'), 0) AS ledger_reserved
          FROM upload_session s LEFT JOIN usage_ledger l ON l.session_id = s.id
         WHERE true {where}
         GROUP BY s.id
        """
    )
    for (
        sid,
        state,
        held,
        _org,
        has_reserve,
        has_release,
        has_commit,
        is_duplicate,
        ledger_reserved,
    ) in db.execute(q, params):
        if state in UPLOAD_ACTIVE_STATES:
            if not has_reserve or has_release or has_commit:
                findings.append(
                    {"session": str(sid), "issue": "active session has inconsistent ledger"}
                )
            elif held != ledger_reserved:
                findings.append(
                    {"session": str(sid), "issue": "reserved bytes differ from the ledger"}
                )
        elif state == "verified" and is_duplicate:
            # a duplicate stores nothing: its reservation is released, never committed
            if has_commit or not has_release:
                findings.append(
                    {"session": str(sid), "issue": "duplicate session has an inconsistent ledger"}
                )
        elif state == "verified":
            if has_release:
                findings.append(
                    {"session": str(sid), "issue": "verified session was released, not committed"}
                )
            if not has_commit:
                findings.append(
                    {"session": str(sid), "issue": "verified session has no commit entry"}
                )
        elif state in ("canceled", "expired", "rejected"):
            if has_commit:
                findings.append(
                    {"session": str(sid), "issue": "settled session has a commit entry"}
                )
            if has_reserve and not has_release:
                findings.append(
                    {"session": str(sid), "issue": "settled session never released its reservation"}
                )
        if state not in UPLOAD_ACTIVE_STATES and held:
            findings.append({"session": str(sid), "issue": "settled session still holds bytes"})
    return findings
