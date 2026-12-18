"""Phase 23 (P21-2, P225-2): a studio's own domain for its portfolio.

How it works in production
  1. The studio saves `photos.theirstudio.com` in the portfolio settings and adds a DNS record (a CNAME to
     `AFM_CUSTOM_DOMAIN_TARGET`, or an A/AAAA record to the same address).
  2. We resolve the domain and the target. Only when they share an address is the domain "live".
  3. The web server (Caddy, on-demand TLS) asks `/internal/domain-ok?domain=...` before it asks Let's
     Encrypt for a certificate. We answer 200 only for a domain that is recorded, whose studio's plan has
     the feature, whose page is published, and that points here. Nothing else ever gets a certificate.
  4. A request on that host gets the portfolio page (`/_own`) and the public portfolio API; the rest of the
     API is not forwarded on such hosts.

Nothing here talks to a certificate authority: that is the web server's job."""

from __future__ import annotations

import socket
import threading
import time
from collections.abc import Callable

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.billing import entitlements
from app.closed import workspace_closed
from app.config import get_settings
from app.models import Organization, Portfolio

FEATURE = "own_domain"
_CACHE_SECONDS = 60
_cache: dict[str, tuple[float, frozenset[str]]] = {}
_lock = threading.Lock()


def _lookup(host: str) -> frozenset[str]:
    try:
        infos = socket.getaddrinfo(host, None, proto=socket.IPPROTO_TCP)
    except OSError:
        return frozenset()
    return frozenset(i[4][0] for i in infos)


# replaceable in tests: no test ever touches the real DNS
resolver: Callable[[str], frozenset[str]] = _lookup


def addresses(host: str) -> frozenset[str]:
    now = time.monotonic()
    with _lock:
        hit = _cache.get(host)
        if hit is not None and now - hit[0] < _CACHE_SECONDS:
            return hit[1]
    found = resolver(host)
    with _lock:
        if len(_cache) > 2000:
            _cache.clear()
        _cache[host] = (now, found)
    return found


def forget() -> None:
    with _lock:
        _cache.clear()


def target() -> str:
    return get_settings().custom_domain_target.strip().lower()


def points_here(domain: str) -> bool:
    t = target()
    if not t:
        return False
    mine = addresses(t)
    return bool(mine & addresses(domain))


def plan_allows(db: Session, org: Organization) -> bool:
    return FEATURE in entitlements.effective(db, org).features


def state_of(db: Session, org: Organization, domain: str) -> str:
    """not_set_up (this installation cannot serve domains) | plan (the plan lacks it) | waiting (DNS does not
    point here yet) | live."""
    if not target():
        return "not_set_up"
    if not plan_allows(db, org):
        return "plan"
    return "live" if points_here(domain) else "waiting"


def note_for(state: str, domain: str) -> str:
    t = target()
    if state == "not_set_up":
        return (
            "This installation is not set up to serve your own domain yet. Your page stays at the "
            "platform address above."
        )
    if state == "plan":
        return (
            "Your own domain is not part of your plan. Your page stays at the platform address; "
            "see Subscription to add it."
        )
    if state == "waiting":
        return (
            f"Add a CNAME record for {domain} that points to {t} (or an A record to the same address) "
            "at your domain provider. Changes can take up to a day to spread. This page checks again "
            "whenever you open it; the certificate is made automatically on the first visit."
        )
    return f"{domain} points to EventLens and serves your page."


def serving(db: Session, domain: str, *, check_dns: bool):
    """(portfolio, organization) for a domain that may be served now, or None."""
    d = (domain or "").strip().lower().rstrip(".")
    if not d:
        return None
    row = db.scalar(select(Portfolio).where(Portfolio.custom_domain == d))
    if row is None or not row.live or not row.published:
        return None
    org = db.get(Organization, row.org_id)
    if org is None or org.suspended_at is not None or workspace_closed(db, row.org_id):
        return None
    if not target() or not plan_allows(db, org):
        return None
    if check_dns and not points_here(d):
        return None
    return row, org
