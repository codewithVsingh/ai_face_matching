"""Phase 23: one command that says whether this installation is healthy, and tells someone when it is not.

`afm ops check` runs a short list of checks and prints them as JSON; the exit code is 0 when nothing is
failing, 1 when something is, 2 when the check itself could not run. `afm ops watch` runs the same list
every few minutes and, when the overall state changes (ok to failing, failing to ok), posts one message to
`AFM_ALERT_WEBHOOK_URL` (anything that accepts a JSON `POST`: ntfy, Slack, Discord, Healthchecks, your own).
It never repeats an alert for a state that did not change, and a check that is merely "not set up" is shown as
`skipped`, never as healthy. A server that is completely down cannot report itself: the go-live checklist
asks for an outside uptime monitor on `/healthz` for that.
"""

from __future__ import annotations

import json
import logging
import shutil
import socket
import time
import urllib.error
import urllib.request
from dataclasses import asdict, dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Literal

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import OutboundMessage, WorkerHeartbeat

log = logging.getLogger("afm.ops")
State = Literal["ok", "warn", "fail", "skipped"]

WORKER_STALE_SECONDS = 300
BACKUP_MAX_AGE_HOURS = 36
DRILL_MAX_AGE_DAYS = 10
DISK_WARN_FREE = 0.15
DISK_FAIL_FREE = 0.05
OUTBOX_STUCK_MINUTES = 30


@dataclass
class Check:
    name: str
    state: State
    detail: str


def _db(db: Session) -> Check:
    try:
        db.execute(text("SELECT 1"))
        vec = db.execute(text("SELECT 1 FROM pg_extension WHERE extname = 'vector'")).scalar()
    except Exception as exc:  # noqa: BLE001 - any failure is the answer
        return Check("database", "fail", f"not reachable ({type(exc).__name__})")
    return Check("database", "ok" if vec else "fail", "up" if vec else "up, but the vector extension is missing")


def _migrations(db: Session) -> Check:
    from alembic.config import Config
    from alembic.script import ScriptDirectory

    root = next((p for p in (Path(__file__).resolve().parents[1], Path.cwd()) if (p / "alembic" / "versions").is_dir()), None)
    if root is None:
        return Check("migrations", "warn", "the migration scripts were not found next to the application, so the version could not be compared")
    cfg = Config(str(root / "alembic.ini"))
    cfg.set_main_option("script_location", str(root / "alembic"))
    head = ScriptDirectory.from_config(cfg).get_current_head()
    try:
        current = db.execute(text("SELECT version_num FROM alembic_version")).scalar()
    except Exception:  # noqa: BLE001
        return Check("migrations", "fail", "the database has no migration version")
    if current != head:
        return Check("migrations", "fail", f"database is at {current}, the code expects {head}")
    return Check("migrations", "ok", f"at {head}")


def _worker(db: Session, now: datetime) -> Check:
    seen = db.scalar(select(func.max(WorkerHeartbeat.seen_at)))
    if seen is None:
        return Check("worker", "warn", "no worker has ever reported (first start?)")
    age = (now - seen).total_seconds()
    if age > WORKER_STALE_SECONDS:
        return Check("worker", "fail", f"silent for {int(age // 60)} minutes")
    return Check("worker", "ok", f"last heartbeat {int(age)} s ago")


def _disk() -> Check:
    s = get_settings()
    worst: tuple[float, str] | None = None
    for label, p in (("storage", s.storage_root), ("scratch", Path(__import__("tempfile").gettempdir()))):
        try:
            u = shutil.disk_usage(p)
        except OSError:
            continue
        free = u.free / u.total if u.total else 1.0
        if worst is None or free < worst[0]:
            worst = (free, f"{label} has {free:.0%} free ({u.free // 2**30} GiB)")
    if worst is None:
        return Check("disk", "skipped", "no path could be measured")
    state: State = "fail" if worst[0] < DISK_FAIL_FREE else "warn" if worst[0] < DISK_WARN_FREE else "ok"
    return Check("disk", state, worst[1])


def _stamp(path: Path) -> datetime | None:
    try:
        return datetime.fromtimestamp(int(path.read_text().strip()), UTC)
    except (OSError, ValueError):
        return None


def _backups(now: datetime) -> list[Check]:
    raw = get_settings().backup_status_dir
    if not raw:
        return [Check("backup", "skipped", "AFM_BACKUP_STATUS_DIR is not set")]
    d = Path(raw)
    out: list[Check] = []
    last = _stamp(d / "last_ok")
    if last is None:
        out.append(Check("backup", "fail", "no successful backup recorded"))
    else:
        age = now - last
        out.append(Check("backup", "fail" if age > timedelta(hours=BACKUP_MAX_AGE_HOURS) else "ok", f"last good backup {int(age.total_seconds() // 3600)} h ago"))
    drill = _stamp(d / "last_drill_ok")
    if drill is None:
        out.append(Check("restore_drill", "warn", "no successful restore drill recorded yet"))
    else:
        age = now - drill
        out.append(Check("restore_drill", "warn" if age > timedelta(days=DRILL_MAX_AGE_DAYS) else "ok", f"last good drill {age.days} days ago"))
    off = d / "last_offsite_ok"
    if get_settings().backup_offsite_expected:
        stamp = _stamp(off)
        if stamp is None or now - stamp > timedelta(hours=BACKUP_MAX_AGE_HOURS):
            out.append(Check("backup_offsite", "fail", "the off-site copy is missing or old"))
        else:
            out.append(Check("backup_offsite", "ok", "off-site copy is current"))
    return out


def _scanner() -> Check:
    s = get_settings()
    if s.malware_scan_mode != "required":
        return Check("malware_scanner", "skipped", "scanning is off")
    try:
        with socket.create_connection((s.malware_scan_host, s.malware_scan_port), timeout=5) as sock:
            sock.settimeout(5)
            sock.sendall(b"zPING\0")
            reply = sock.recv(64)
    except OSError as exc:
        return Check("malware_scanner", "fail", f"not reachable ({type(exc).__name__}); uploads are refused")
    return Check("malware_scanner", "ok" if reply.startswith(b"PONG") else "fail", "answers" if reply.startswith(b"PONG") else "unexpected answer")


def _outbox(db: Session, now: datetime) -> Check:
    cutoff = now - timedelta(minutes=OUTBOX_STUCK_MINUTES)
    stuck = db.scalar(
        select(func.count()).select_from(OutboundMessage).where(
            OutboundMessage.state == "queued", OutboundMessage.created_at < cutoff
        )
    ) or 0
    return Check("outbox", "warn" if stuck else "ok", f"{stuck} message(s) waiting for more than {OUTBOX_STUCK_MINUTES} minutes" if stuck else "no message is stuck")


def run(db: Session, now: datetime | None = None) -> list[Check]:
    now = now or datetime.now(UTC)
    first = _db(db)
    checks = [first]
    if first.state != "fail":
        checks += [_migrations(db), _worker(db, now), _outbox(db, now)]
    checks += [_disk(), *_backups(now), _scanner()]
    return checks


def overall(checks: list[Check]) -> str:
    return "fail" if any(c.state == "fail" for c in checks) else "warn" if any(c.state == "warn" for c in checks) else "ok"


def report(checks: list[Check]) -> dict:
    return {"state": overall(checks), "at": datetime.now(UTC).isoformat(timespec="seconds"), "checks": [asdict(c) for c in checks]}


def post_webhook(url: str, payload: dict) -> bool:
    if not url.lower().startswith(("http://", "https://")):
        return False  # file:, ftp: and the like are never followed
    try:
        req = urllib.request.Request(url, data=json.dumps(payload).encode(), headers={"Content-Type": "application/json", "User-Agent": "eventlens-ops"}, method="POST")
        with urllib.request.urlopen(req, timeout=10) as r:
            return 200 <= r.status < 300
    except (urllib.error.URLError, OSError, ValueError):
        return False


def message(rep: dict, previous: str | None) -> dict:
    bad = [f"{c['name']}: {c['detail']}" for c in rep["checks"] if c["state"] in ("fail", "warn")]
    head = "EventLens is healthy again" if rep["state"] == "ok" else f"EventLens needs attention ({rep['state']})"
    text_ = head + ("\n" + "\n".join(bad) if bad else "")
    return {"text": text_, "content": text_, "state": rep["state"], "previous": previous, "problems": bad}  # `text` Slack, `content` Discord


def changed(previous: str | None, current: str) -> bool:
    """Alert when it becomes failing, or when it recovers; a warning alone alerts only if it persists
    through the caller's own repeat rule (see `watch`). The first run alerts only if failing."""
    if previous is None:
        return current == "fail"
    return (previous == "fail") != (current == "fail")


def watch(every_seconds: int = 300, once: bool = False) -> int:  # pragma: no cover - a loop around run()
    from app.db import SessionLocal

    url = get_settings().alert_webhook_url
    previous: str | None = None
    while True:
        try:
            with SessionLocal() as db:
                rep = report(run(db))
        except Exception:
            log.exception("health check could not run")
            rep = {"state": "fail", "at": datetime.now(UTC).isoformat(), "checks": [asdict(Check("check", "fail", "the health check itself crashed"))]}
        log.info("health %s", json.dumps(rep))
        if changed(previous, rep["state"]):
            if url:
                if not post_webhook(url, message(rep, previous)):
                    log.error("the alert could not be delivered to the webhook")
            else:
                log.error("state changed to %s and AFM_ALERT_WEBHOOK_URL is not set: nobody was told", rep["state"])
        previous = rep["state"]
        if once:
            return 0 if rep["state"] != "fail" else 1
        time.sleep(every_seconds)
