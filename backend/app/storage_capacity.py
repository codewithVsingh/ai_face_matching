"""How full the platform's storage is, and telling its administrators before it runs out.

Two different limits can be close: the cap an administrator set for a provider (or the provider's free
tier), and, for local storage, the machine's own disk, which other files share. They are reported
separately and the worse one raises the alert. A cap is advisory: nothing refuses an upload because of
it. Studios never see any of this; it goes to platform administrators only."""

from __future__ import annotations

import shutil

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import mailer, mailtext, outbox
from app.billing import invoices
from app.config import get_settings
from app.models import ExportJob, StorageObject, User

DEFAULT_CAPS: dict[str, int] = {"b2": 10 * 1024**3}
WARN_PCT, CRITICAL_PCT = 75.0, 90.0


def cap_for(provider: str, stored: dict) -> int | None:
    """The saved cap (None = deliberately uncapped), else the provider's default."""
    return stored[provider] if provider in stored else DEFAULT_CAPS.get(provider)


def disk_usage() -> dict | None:
    root = get_settings().storage_root
    try:
        root.mkdir(parents=True, exist_ok=True)
        du = shutil.disk_usage(root)
    except OSError:
        return None
    return {"total_bytes": int(du.total), "used_bytes": int(du.used), "free_bytes": int(du.free)}


def _pct(part: int, whole: int) -> float:
    return round(min(999.0, part / whole * 100), 1)


def level(pct: float | None) -> str | None:
    if pct is None:
        return None
    return "critical" if pct >= CRITICAL_PCT else "warn" if pct >= WARN_PCT else "ok"


def capacity(used: int, cap: int | None, disk: dict | None) -> dict:
    """`used_pct` is against the cap (the disk when there is none); `free_bytes` is what can really
    still be written: the room under the cap, and never more than the disk has left."""
    disk_pct = _pct(disk["used_bytes"], disk["total_bytes"]) if disk and disk["total_bytes"] else None
    if cap:
        free = max(0, cap - used)
        if disk:
            free = min(free, disk["free_bytes"])
        used_pct = _pct(used, cap)
    else:
        free = disk["free_bytes"] if disk else None
        used_pct = disk_pct
    worst = max((p for p in (used_pct, disk_pct) if p is not None), default=None)
    return {
        "free_bytes": free,
        "used_pct": used_pct,
        "disk_used_pct": disk_pct,
        "alert_level": level(worst),
    }


def used_bytes(db: Session, provider: str) -> int:
    stored = db.scalar(
        select(func.coalesce(func.sum(StorageObject.byte_size), 0)).where(StorageObject.backend == provider)
    )
    zips = db.scalar(
        select(func.coalesce(func.sum(ExportJob.byte_size), 0)).where(
            ExportJob.storage_key.is_not(None),
            func.coalesce(ExportJob.storage_backend, "local") == provider,
        )
    )
    return int(stored or 0) + int(zips or 0)


def sweep(db: Session) -> dict[str, int]:
    """Worker step: at most one warning a day per administrator and level. Without a mail server
    nothing is queued; the admin console shows the same alert."""
    provider = get_settings().storage_default_provider
    stored = dict(invoices.platform_settings(db).storage_caps or {})
    cap = cap_for(provider, stored)
    used = used_bytes(db, provider)
    state = capacity(used, cap, disk_usage() if provider == "local" else None)
    queued = 0
    if state["alert_level"] in ("warn", "critical"):
        worst = max(p for p in (state["used_pct"], state["disk_used_pct"]) if p is not None)
        subject, body = mailtext.storage_alert(
            provider, worst, mailer.absolute_url("/admin/storage")
        )
        admins = db.scalars(
            select(User).where(User.is_platform_admin.is_(True), User.is_active.is_(True))
        )
        for admin in admins:
            answer = outbox.enqueue(
                db,
                kind=f"admin.storage_{state['alert_level']}",
                to_email=admin.email,
                subject=subject,
                body=body,
                min_gap_seconds=86400,
            )
            queued += answer == "queued"
    db.commit()
    return {"queued": queued}
