"""Apply the deletion / revocation register to the application database and the object store.

Safe to run any number of times, from any number of processes, at any moment, including right
after restoring an OLDER database or OLDER object-store backup (see app.register for the design):

* each record is applied in its own transaction and the database marks it applied ONLY after its
  effects (rows gone, objects gone) have succeeded - a crash or a storage outage in the middle just
  leaves the record pending, and guests stay locked out until nothing is pending;
* every effect is idempotent (deleting what is gone, revoking what is revoked, withdrawing what is
  withdrawn).
"""

from __future__ import annotations

import logging
import uuid
from datetime import UTC, datetime

from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from app import account, alerts, invitations, leads, register, tombstones, workspace_lifecycle
from app.models import (
    AccessGrant,
    ConsentRecord,
    DeletionTombstone,
    Event,
    ExportJob,
    Favorite,
    GuestMatch,
    GuestSession,
    MediaAsset,
    Organization,
    RegisterApplied,
    RsvpResponse,
    User,
    UserSession,
)
from app.register import Record
from app.storage.registry import resolve

log = logging.getLogger("afm.reconcile")


def _delete_prefix(adapter, prefix: str) -> int:
    n, token = 0, None
    while True:
        page = adapter.list_objects(prefix, limit=1000, token=token)
        for meta in page.keys:
            adapter.delete(meta.key)
            n += 1
        token = page.next_token
        if not token:
            return n


def _adapters(storage, items: list[str]) -> list:
    """Every provider this record's objects could be on: the ones its manifest names plus the
    default one (an object-store restore can bring files back anywhere new files are written)."""
    backends = {tombstones.parse(i)[0] for i in items} | {getattr(storage, "name", None) or "local"}
    if hasattr(storage, "default_backend"):  # registry
        backends.add(storage.default_backend)
    return [resolve(storage, b) for b in sorted(backends)]


def _remove_objects(storage, items: list[str], prefixes: list[str]) -> None:
    for item in items:
        backend, key = tombstones.parse(item)
        resolve(storage, backend).delete(key)
    for adapter in _adapters(storage, items):
        for prefix in prefixes:
            _delete_prefix(adapter, prefix)


def _expire_exports(db: Session, storage, org_id: str, event_id: str) -> None:
    """Download ZIPs of the event may hold a deleted photo (and may have come back with an object
    backup): remove every ZIP file of the event and expire its rows. Guests can ask again."""
    prefixes = [f"{org_id}/{event_id}/exports/", f"v1/{org_id}/{event_id}/exports/"]
    for adapter in _adapters(storage, []):
        for prefix in prefixes:
            _delete_prefix(adapter, prefix)
    db.execute(
        update(ExportJob)
        .where(ExportJob.event_id == uuid.UUID(event_id), ExportJob.state != "expired")
        .values(state="expired", storage_key=None)
    )


def _apply(db: Session, storage, rec: Record) -> None:
    now = datetime.now(UTC)
    items: list[str] = list(rec.data.get("keys", []))
    if rec.kind == "asset_deleted":
        org, ev, asset_id = rec.org_id, rec.event_id, uuid.UUID(rec.subject)
        _remove_objects(storage, items, [f"v1/{org}/{ev}/{asset_id}/", f"{org}/{ev}/{asset_id}/"])
        db.execute(delete(Favorite).where(Favorite.asset_id == asset_id))
        db.execute(delete(GuestMatch).where(GuestMatch.asset_id == asset_id))
        db.execute(delete(MediaAsset).where(MediaAsset.id == asset_id))  # cascades the rest
        _expire_exports(db, storage, org, ev)
    elif rec.kind == "event_deleted":
        org, ev = rec.org_id, rec.subject
        _remove_objects(
            storage, items, [f"v1/{org}/{ev}/", f"{org}/{ev}/", f"v1/staging/{org}/{ev}/"]
        )
        db.execute(delete(Event).where(Event.id == uuid.UUID(ev)))  # cascades to everything
    elif rec.kind == "grant_revoked":
        gid = uuid.UUID(rec.subject)
        db.execute(
            update(AccessGrant)
            .where(AccessGrant.id == gid, AccessGrant.revoked_at.is_(None))
            .values(revoked_at=now)
        )
        sessions = select(GuestSession.id).where(GuestSession.grant_id == gid)
        db.execute(
            update(GuestSession)
            .where(GuestSession.grant_id == gid, GuestSession.revoked_at.is_(None))
            .values(revoked_at=now)
        )
        db.execute(delete(GuestMatch).where(GuestMatch.guest_session_id.in_(sessions)))
        db.execute(
            update(ConsentRecord)
            .where(
                ConsentRecord.guest_session_id.in_(sessions), ConsentRecord.withdrawn_at.is_(None)
            )
            .values(withdrawn_at=now)
        )
    elif rec.kind == "consent_withdrawn":
        db.execute(
            update(ConsentRecord)
            .where(ConsentRecord.id == uuid.UUID(rec.subject), ConsentRecord.withdrawn_at.is_(None))
            .values(withdrawn_at=now)
        )
        sid = rec.data.get("session")
        if sid:
            db.execute(delete(GuestMatch).where(GuestMatch.guest_session_id == uuid.UUID(sid)))
    elif rec.kind == "guest_session_ended":
        sid = uuid.UUID(rec.subject)
        db.execute(
            update(GuestSession)
            .where(GuestSession.id == sid, GuestSession.revoked_at.is_(None))
            .values(revoked_at=now)
        )
        db.execute(delete(GuestMatch).where(GuestMatch.guest_session_id == sid))
        db.execute(delete(Favorite).where(Favorite.guest_session_id == sid))
        db.execute(
            update(ConsentRecord)
            .where(ConsentRecord.guest_session_id == sid, ConsentRecord.withdrawn_at.is_(None))
            .values(withdrawn_at=now)
        )
    elif rec.kind == "user_session_revoked":
        db.execute(
            update(UserSession)
            .where(
                UserSession.id == uuid.UUID(rec.subject),
                UserSession.revoked_at.is_(None),
            )
            .values(revoked_at=now)
        )
    elif rec.kind == "user_sessions_revoked":
        before = datetime.fromisoformat(rec.data["before"])
        conds = [
            UserSession.user_id == uuid.UUID(rec.data["user"]),
            UserSession.created_at <= before,
            UserSession.revoked_at.is_(None),
        ]
        if rec.data.get("keep"):  # the session that made the change was never revoked by it
            conds.append(UserSession.id != uuid.UUID(rec.data["keep"]))
        db.execute(update(UserSession).where(*conds).values(revoked_at=now))
    elif rec.kind == "account_deleted":
        person = db.get(User, uuid.UUID(rec.subject))
        if person is not None and person.deleted_at is None:
            account.anonymise(db, person)
    elif rec.kind == "workspace_deleted":
        org = db.get(Organization, uuid.UUID(rec.subject))
        if org is not None:  # its events have their own `event_deleted` records
            for event in db.scalars(select(Event).where(Event.org_id == org.id)).all():
                db.delete(event)
            db.flush()
            workspace_lifecycle.strip(db, org)
    elif rec.kind == "guest_unsubscribed":
        which, target = rec.data["what"], uuid.UUID(rec.data["id"])
        if which == "alert":
            alerts.unsubscribe(db, target)
        elif which == "lead":
            leads.withdraw(db, target)
        elif (reply := db.get(RsvpResponse, target)) is not None:
            invitations.drop_email(db, reply)
    else:  # a MAC-valid record of a kind this build does not know: refuse to guess
        raise register.RegisterError(f"unknown record kind {rec.kind!r}")


def reconcile(db: Session, storage, *, limit: int | None = None) -> dict:
    """Apply every pending record. Returns counts; never raises for one bad record (it stays
    pending and the guest gate stays closed)."""
    result = {"applied": 0, "failed": 0, "already_applied": 0, "invalid": 0}
    valid, invalid = register.load()
    result["invalid"] = len(invalid)
    done = register.applied_ids(db)
    for rec in valid:
        if rec.id in done:
            result["already_applied"] += 1
            continue
        if limit is not None and result["applied"] >= limit:
            break
        try:
            _apply(db, storage, rec)
            db.add(RegisterApplied(record_id=rec.id))
            db.commit()
            result["applied"] += 1
        except Exception:
            db.rollback()
            result["failed"] += 1
            log.exception("could not apply register record %s; it stays pending", rec.id)
    register._invalidate()
    return result


def acknowledge_missing(db: Session) -> list[str]:
    """Operator action: the register legitimately lost records this database had applied (it was
    restored from its own backup, say). Forget them so the gate can open. Returns the ids."""
    state = register.gate_state(db, fresh=True)
    for rid in state.missing:
        db.execute(delete(RegisterApplied).where(RegisterApplied.record_id == rid))
    db.commit()
    register._invalidate()
    return state.missing


def backfill(db: Session) -> int:
    """Record revocations/withdrawals that exist in the database but not in the register (written
    while it was unavailable, or before Phase 7). The database already reflects them, so they are
    marked applied too. Idempotent. Returns how many register records were created."""
    before = len(register.load()[0])
    for g in db.scalars(select(AccessGrant).where(AccessGrant.revoked_at.is_not(None))):
        register.note(db, "grant_revoked", str(g.id), org_id=g.org_id, event_id=g.event_id)
    for c in db.scalars(select(ConsentRecord).where(ConsentRecord.withdrawn_at.is_not(None))):
        register.note(
            db,
            "consent_withdrawn",
            str(c.id),
            org_id=c.org_id,
            event_id=c.event_id,
            data={"session": str(c.guest_session_id) if c.guest_session_id else None},
        )
    for s_ in db.scalars(select(GuestSession).where(GuestSession.revoked_at.is_not(None))):
        register.note(db, "guest_session_ended", str(s_.id), org_id=s_.org_id, event_id=s_.event_id)
    for t in db.scalars(
        select(DeletionTombstone).where(DeletionTombstone.kind.in_(("asset", "event")))
    ):  # deletions made before Phase 7 (or while the register was unavailable)
        register.note(
            db,
            f"{t.kind}_deleted",
            str(t.subject_id),
            org_id=t.org_id,
            event_id=t.event_id,
            data={"keys": sorted(set(t.storage_keys or []))},
        )
    db.commit()
    register._invalidate()
    return len(register.load()[0]) - before
