"""The external deletion / revocation register (Phase 7, decision D8).

PROBLEM. Restoring an older database (or object-storage) backup silently resurrects photos that
were deleted later, access links that were revoked later, consent that was withdrawn later, and
guest sessions that had ended. The application database cannot protect against its own rollback.

DESIGN. A tiny append-only register that lives OUTSIDE the application database (its own
directory, to be placed on a different volume and backed up on a different, tighter schedule):

* one file per fact, named after the fact (`asset_deleted__<asset id>.json`), created with an
  atomic create-exclusive link - so recording is idempotent and safe from many processes;
* the content is minimal identifiers only (ids, org/event ids, storage keys, time) - never a
  photograph, selfie, name or e-mail address;
* every file carries an HMAC-SHA256 with a key that is not in the database, so a record cannot be
  forged or edited without the key (deleting a file is detected differently, see below);
* the database remembers which records it has reconciled (`register_applied`). Guests are let in
  only when it has reconciled ALL of them: a restored older database lacks the newer ids and is
  therefore closed to guests until `reconcile` has run. A register that is unreadable, holds a record
  with a bad MAC, or is MISSING a record the database already applied (truncation) also keeps guests
  out. Closed is the failure mode, always.

WHAT IT DOES NOT DO. It cannot stop someone with write access to the register directory AND the
key from forging records; it cannot recreate a record that was never written (a crash between the
database commit and the register write is avoided by writing the register FIRST; a revocation that
could not be recorded is logged and recovered by `afm register backfill`). Production should put the
directory on append-only / object-lock storage. See docs/phases/PHASE_07_COMPLETION_REPORT.md.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import logging
import os
import re
import tempfile
import threading
import time
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import RegisterApplied

log = logging.getLogger("afm.register")

KINDS = (
    "asset_deleted",
    "event_deleted",
    "grant_revoked",
    "consent_withdrawn",
    "guest_session_ended",
    "user_sessions_revoked",
    "user_session_revoked",
    "account_deleted",
    "workspace_deleted",
    "guest_unsubscribed",
)
_NAME_RE = re.compile(r"^([a-z_]+)__([A-Za-z0-9._-]{1,200})\.json$")
_SAFE_RE = re.compile(r"[^A-Za-z0-9._-]")
CACHE_SECONDS = 1.0


class RegisterError(RuntimeError):
    """The register cannot be written or read right now."""


@dataclass(frozen=True)
class Record:
    id: str
    kind: str
    subject: str
    org_id: str | None
    event_id: str | None
    data: dict
    at: str


@dataclass
class GateState:
    open: bool
    reason: str = ""
    pending: list[str] = field(default_factory=list)
    invalid: list[str] = field(default_factory=list)
    missing: list[str] = field(default_factory=list)  # applied by the database, absent in register


# ---- location and key ---------------------------------------------------------------------------
def _dir() -> Path:
    return get_settings().register_dir


def _spool() -> Path:
    return get_settings().register_spool_dir


def _key() -> bytes:
    s = get_settings()
    if s.register_key:
        return s.register_key.encode()
    if s.env != "dev":
        raise RegisterError("AFM_REGISTER_KEY is not configured")
    d = _dir()
    path = d / ".register_key"
    try:
        d.mkdir(parents=True, exist_ok=True)
        if not path.exists():
            try:
                fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
                with os.fdopen(fd, "w") as f:
                    f.write(uuid.uuid4().hex + uuid.uuid4().hex)
            except FileExistsError:
                pass
        return path.read_text().strip().encode()
    except OSError as exc:
        raise RegisterError(f"cannot read the register key ({type(exc).__name__})") from None


def _mac(payload: dict) -> str:
    body = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()
    return hmac.new(_key(), body, hashlib.sha256).hexdigest()


def record_id(kind: str, subject: str) -> str:
    return f"{kind}__{_SAFE_RE.sub('_', subject)}"


# ---- writing ------------------------------------------------------------------------------------
def append(
    kind: str,
    subject: str,
    *,
    org_id: uuid.UUID | str | None = None,
    event_id: uuid.UUID | str | None = None,
    data: dict | None = None,
) -> bool:
    """Durably record one fact. Idempotent: True if this call created the record, False if it
    already existed. Raises RegisterError when it could not be made durable."""
    if not get_settings().register_enabled:
        return False
    if kind not in KINDS:
        raise ValueError(f"unknown register kind {kind!r}")
    rid = record_id(kind, str(subject))
    payload = {
        "v": 1,
        "id": rid,
        "kind": kind,
        "subject": str(subject),
        "org_id": str(org_id) if org_id else None,
        "event_id": str(event_id) if event_id else None,
        "data": data or {},
        "at": datetime.now(UTC).isoformat(),
    }
    doc = json.dumps({"record": payload, "mac": _mac(payload)}, separators=(",", ":"))
    try:
        created = _write(_dir(), rid, doc)
    except RegisterError as main_exc:
        # The register is unavailable. Keep the fact in the independent spool so that a database
        # restored later still finds it (the worker moves it into the register when it is back).
        try:
            created = _write(_spool(), rid, doc)
        except RegisterError:
            raise main_exc from None
        log.error("register unavailable; the record was kept in the spool (%s)", main_exc)
    _invalidate()
    return created


def _write(d: Path, rid: str, doc: str) -> bool:
    """Atomic create-exclusive write of one record file into directory `d`."""
    final = d / f"{rid}.json"
    try:
        d.mkdir(parents=True, exist_ok=True)
        if final.exists():
            return False
        fd, tmp_name = tempfile.mkstemp(dir=d, prefix=".tmp-", suffix=".part")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                f.write(doc)
                f.flush()
                os.fsync(f.fileno())
            try:
                os.link(tmp_name, final)  # atomic create-exclusive: the loser of a race returns
            except FileExistsError:
                return False
        finally:
            Path(tmp_name).unlink(missing_ok=True)
    except OSError as exc:
        raise RegisterError(f"cannot write the register ({type(exc).__name__})") from None
    return True


def flush_spool() -> int:
    """Move spooled records (already MAC-verified) into the register. Idempotent; returns how
    many were moved. Records stay in the spool, and still count, while the register is down."""
    sp = _spool()
    if not sp.exists():
        return 0
    moved = 0
    for e in sorted(os.scandir(sp), key=lambda x: x.name):
        if not e.is_file() or e.name.startswith(".") or not _NAME_RE.match(e.name):
            continue
        if _read(Path(e.path)) is None:  # not authentic: leave it in place, the gate stays closed
            continue
        try:
            doc = Path(e.path).read_text(encoding="utf-8")
            _write(_dir(), e.name[: -len(".json")], doc)
            Path(e.path).unlink()
            moved += 1
        except (OSError, RegisterError):
            break  # register still down; try again next time
    if moved:
        _invalidate()
    return moved


def note(
    db: Session,
    kind: str,
    subject: str,
    *,
    org_id: uuid.UUID | str | None = None,
    event_id: uuid.UUID | str | None = None,
    data: dict | None = None,
    best_effort: bool = False,
) -> None:
    """Record a fact in the register AND mark it applied in the CALLER's transaction.

    The caller is making this very change in this very database, so this database must not wait
    for a reconciliation of its own action; the mark commits or rolls back together with the change.
    A database restored from an older backup lacks the mark - which is exactly what re-opens the
    reconciliation. Deletions pass best_effort=False (cannot be recorded => not performed);
    revocations and withdrawals pass True (never block a privacy action on a register outage)."""
    if not get_settings().register_enabled:
        return
    try:
        append(kind, subject, org_id=org_id, event_id=event_id, data=data)
    except RegisterError as exc:
        if not best_effort:
            raise
        log.error("could not record a revocation in the register: %s", exc)
        return
    db.execute(
        pg_insert(RegisterApplied)
        .values(record_id=record_id(kind, str(subject)))
        .on_conflict_do_nothing()
    )


# ---- reading ------------------------------------------------------------------------------------
_verified: dict[tuple[str, int, int], bool] = {}


def _read(path: Path) -> Record | None:
    st = path.stat()
    cache_key = (str(path), st.st_mtime_ns, st.st_size)
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
        rec = doc["record"]
        ok = hmac.compare_digest(str(doc["mac"]), _mac(rec)) and rec["id"] + ".json" == path.name
    except (OSError, ValueError, KeyError, TypeError):
        ok = False
    _verified[cache_key] = ok
    if not ok:
        return None
    return Record(
        id=rec["id"],
        kind=rec["kind"],
        subject=rec["subject"],
        org_id=rec.get("org_id"),
        event_id=rec.get("event_id"),
        data=rec.get("data") or {},
        at=rec["at"],
    )


def load() -> tuple[list[Record], list[str]]:
    """(valid records oldest first, names of invalid files). Raises RegisterError if unreadable."""
    valid: dict[str, Record] = {}
    invalid: list[str] = []
    for d in (_dir(), _spool()):
        if not d.exists():
            continue
        try:
            names = sorted(
                e.name for e in os.scandir(d) if e.is_file() and not e.name.startswith(".")
            )
        except OSError as exc:
            raise RegisterError(f"cannot list the register ({type(exc).__name__})") from None
        for name in names:
            if not _NAME_RE.match(name):
                invalid.append(name)
                continue
            rec = _read(d / name)
            if rec:
                valid.setdefault(rec.id, rec)
            else:
                invalid.append(name)
    return sorted(valid.values(), key=lambda r: r.at), invalid


def _listing() -> tuple[set[str], list[str]]:
    """Cheap version of `load` for the guest gate: names only, MACs verified once per file."""
    ids: set[str] = set()
    invalid: list[str] = []
    for d in (_dir(), _spool()):  # records waiting in the spool count as records
        if not d.exists():
            continue
        try:
            for e in os.scandir(d):
                if not e.is_file() or e.name.startswith("."):
                    continue
                if not _NAME_RE.match(e.name):
                    invalid.append(e.name)
                    continue
                st = e.stat()
                known = _verified.get((str(Path(e.path)), st.st_mtime_ns, st.st_size))
                if known is None:
                    known = _read(Path(e.path)) is not None
                if known:
                    ids.add(e.name[: -len(".json")])
                else:
                    invalid.append(e.name)
        except OSError as exc:
            raise RegisterError(f"cannot list the register ({type(exc).__name__})") from None
    return ids, invalid


# ---- the guest gate -----------------------------------------------------------------------------
_cache: dict[tuple[str, int], tuple[float, GateState]] = {}
_cache_lock = threading.Lock()


def _invalidate() -> None:
    global _sess_cache
    with _cache_lock:
        _cache.clear()
    with _sess_lock:
        _sess_cache = (0.0, {}, set())


def applied_ids(db: Session) -> set[str]:
    return set(db.scalars(select(RegisterApplied.record_id)))


def gate_state(db: Session, *, fresh: bool = False) -> GateState:
    """Open only when the register is readable and intact and this database has reconciled every
    record in it (and has not reconciled records the register no longer has)."""
    if not get_settings().register_enabled:
        return GateState(open=True, reason="register disabled")
    ck = (str(_dir()), id(db.get_bind()))
    now = time.monotonic()
    if not fresh:
        with _cache_lock:
            hit = _cache.get(ck)
            if hit and now - hit[0] < CACHE_SECONDS:
                return hit[1]
    try:
        ids, invalid = _listing()
        _key()  # an unreadable key means nothing can be verified
        applied = applied_ids(db)
    except (RegisterError, SQLAlchemyError) as exc:
        state = GateState(
            open=False, reason=f"register or database unavailable: {type(exc).__name__}"
        )
    else:
        pending = sorted(ids - applied)
        missing = sorted(applied - ids)
        if invalid:
            state = GateState(
                False, "the register holds invalid records", pending, invalid, missing
            )
        elif missing:
            state = GateState(
                False, "the register is missing records already applied", pending, invalid, missing
            )
        elif pending:
            state = GateState(False, "reconciliation pending", pending, invalid, missing)
        else:
            state = GateState(True)
    with _cache_lock:
        _cache[ck] = (now, state)
    return state


# ---- staff sessions: revoked-before-restore check -------------------------------------------------
_sess_cache: tuple[float, dict[str, list[tuple[datetime, str | None]]], set[str]] = (0.0, {}, set())
_sess_lock = threading.Lock()


def _session_cutoffs() -> tuple[dict[str, list[tuple[datetime, str | None]]], set[str]]:
    """user id -> [(cutoff, kept session id)] from every `user_sessions_revoked` record, whether or
    not this database has reconciled it yet. Cached for a second; raises RegisterError."""
    global _sess_cache
    now = time.monotonic()
    with _sess_lock:
        if now - _sess_cache[0] < CACHE_SECONDS:
            return _sess_cache[1], _sess_cache[2]
    out: dict[str, list[tuple[datetime, str | None]]] = {}
    ended: set[str] = set()
    for d in (_dir(), _spool()):
        if not d.exists():
            continue
        try:
            entries = [
                e
                for e in os.scandir(d)
                if e.name.startswith(("user_sessions_revoked__", "user_session_revoked__"))
            ]
        except OSError as exc:
            raise RegisterError(f"cannot list the register ({type(exc).__name__})") from None
        for e in entries:
            rec = _read(Path(e.path)) if _NAME_RE.match(e.name) else None
            if rec is None:
                continue
            if rec.kind == "user_session_revoked":
                ended.add(rec.subject)
                continue
            try:
                out.setdefault(rec.data["user"], []).append(
                    (datetime.fromisoformat(rec.data["before"]), rec.data.get("keep"))
                )
            except (KeyError, ValueError):
                continue
    with _sess_lock:
        _sess_cache = (now, out, ended)
    return out, ended


def session_revoked(user_id: uuid.UUID, session_id: uuid.UUID, created_at: datetime) -> bool:
    """True when a recorded "revoke this user's sessions" fact covers this session, even if a
    restored older database still shows it as valid.

    Staff are NOT locked out wholesale while a restore is being reconciled (the operator must be
    able to sign in); only the sessions the register says were ended are refused. If the register
    cannot be read this check cannot run: it is skipped (logged), never turned into a lock-out."""
    if not get_settings().register_enabled:
        return False
    try:
        by_user, ended = _session_cutoffs()
    except RegisterError as exc:
        log.warning("session revocation check skipped: %s", exc)
        return False
    if str(session_id) in ended:
        return True
    return any(
        created_at <= before and str(session_id) != keep
        for before, keep in by_user.get(str(user_id), ())
    )
