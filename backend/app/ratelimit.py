"""Rate limiting backed by PostgreSQL (Phase 7), so every API process shares the same counters.

Why PostgreSQL: it is already required, one atomic `INSERT ... ON CONFLICT DO UPDATE` is a correct
shared counter, and no new service (Redis) is needed. Cost: one small write per limited request,
fine at this scale; a very large deployment would move the hot buckets to a dedicated store.

Two kinds of limiter share the same table:

* `FailureLimiter` - counts only failures (wrong password, wrong grant password, ...) and blocks
  once a key has too many inside the window; `clear` forgets a key after a success.
* `enforce(...)` - counts every call to an endpoint and answers 429 once a key is over its limit.

The estimate is a sliding-window counter (this window plus the unexpired share of the previous
one), so a burst cannot double up at a window boundary. Counters are written on their own
transaction: a request that later fails or rolls back still counts. The bucket key is an HMAC of
the caller's identity (e-mail, IP, user id), never the identity itself.
"""

from __future__ import annotations

import hashlib
import hmac
import math
import random
import time
from datetime import UTC, datetime, timedelta

from fastapi import HTTPException, Request
from sqlalchemy import delete, text
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import RateLimitCounter

# name -> (max requests, window seconds). Deliberately generous for normal use; every value can be
# overridden with AFM_RATE_LIMIT_OVERRIDES='{"upload.initiate": "30/60"}'.
DEFAULT_LIMITS: dict[str, tuple[int, int]] = {
    "register": (10, 3600),  # per client IP
    "auth.any": (120, 60),  # login/logout/password calls per client IP
    "guest.enter": (60, 3600),  # every entry attempt per IP (failures are limited separately)
    "upload.classic": (600, 60),  # per user
    "upload.initiate": (1200, 60),
    "upload.urls": (3000, 60),
    "upload.complete": (1200, 60),
    "asset.link": (600, 60),  # signed URL generation, per user
    "asset.file": (1800, 60),  # direct staff downloads, per user
    "guest.file": (600, 60),  # a guest's photo requests, per guest session
    "guest.download": (120, 60),  # single "download original/web" calls, per guest session
    "export.create": (10, 3600),  # ZIP generation requests, per user / per guest session
    "guest.search": (60, 3600),  # per IP (also the existing failure-style limiter below)
    "workspace.create": (10, 3600),  # per user
    "workspace.logo": (20, 3600),  # per user
    "team.invite": (30, 3600),  # per user
    "invitation.preview": (60, 60),  # per client IP (the token is the secret; this stops guessing)
    "invitation.accept": (30, 3600),  # per user
    # Phase 14
    "mail.test": (5, 3600),  # test e-mails, per user
    "guest.removal": (20, 3600),  # "please remove this photo" requests, per guest session
    "guest.removal_ip": (60, 3600),  # ... and per client IP
    "guest.alert": (5, 3600),  # "tell me about new photos" sign-ups, per guest session
    "guest.alert_ip": (20, 3600),  # ... per client IP
    "guest.alert_address": (3, 86400),  # ... and per e-mail address (nobody can be mailed in bulk)
    "guest.mail_link": (60, 3600),  # confirm / unsubscribe pages, per client IP
    "guest.return": (30, 3600),  # per client IP (the token is the secret; this stops guessing)
    "guest.pulse": (240, 3600),  # "anything new?" polls, per guest session
    # Phase 16: a client marking photos taps quickly (one call per tap), per guest session
    "guest.proof": (3000, 3600),
    # Phase 17: the public invitation page (the link is the secret; these stop guessing and floods)
    "invite.view": (240, 60),  # opening the invitation, per client IP
    "invite.file": (600, 60),  # its photos, per client IP
    "invite.rsvp": (20, 3600),  # sending a reply, per client IP
    "invite.rsvp_link": (600, 3600),  # ... and per invitation, so one link cannot be flooded
    "invite.reply": (60, 3600),  # looking at / changing / withdrawing one's own reply, per client IP
    "invite.rsvp_address": (3, 86400),  # ... and per e-mail address (nobody can be mailed in bulk)
    "invite.remind": (6, 3600),  # the studio's "send reminder now", per user
    # Phase 18: analytics, the read-only report, sponsors, the photo overlay and lead capture
    "analytics.read": (240, 60),  # opening / exporting analytics, per user
    "analytics.live": (120, 60),  # the operations panel refreshes itself, per user
    "report.view": (120, 60),  # the public report (the link is the secret), per client IP
    "guest.share": (60, 3600),  # "I shared a photo" notes, per guest session
    "guest.lead": (5, 3600),  # "stay in touch" sign-ups, per guest session
    "guest.lead_ip": (20, 3600),  # ... per client IP
    "guest.lead_address": (3, 86400),  # ... and per e-mail address (nobody can be mailed in bulk)
    "guest.favmail": (5, 3600),  # "e-mail me my favourites", per guest session
    "guest.favmail_ip": (20, 3600),  # ... per client IP
    "guest.favmail_address": (3, 86400),  # ... and per e-mail address (nobody can be mailed in bulk)
    "favlist.view": (600, 60),  # the e-mailed list and its pictures (the link is the secret), per client IP
    "favlist.act": (30, 3600),  # confirm a share / withdraw, per client IP
    "guest.upload": (20, 86400),  # photos a guest adds: 20 per visit (per guest session) ...
    "guest.upload_ip": (60, 86400),  # ... and per client IP
    "sponsor.logo": (30, 3600),  # logo uploads, per user
    "overlay.preview": (120, 60),  # the live overlay preview, per user
    # Phase 19: the studio CRM. The enquiry form and a client's document page are public (the link
    # is the secret; these stop guessing, floods and mass sign-ups)
    "crm.receipt": (60, 3600),  # attaching a receipt, per user
    "crm.feed": (120, 3600),  # a calendar app reading the studio feed, per client IP
    "crm.export": (20, 3600),  # CSV / calendar downloads, per user
    "enquiry.view": (120, 60),  # opening the enquiry form, per client IP
    "enquiry.submit": (5, 3600),  # sending an enquiry, per client IP
    "enquiry.link": (60, 3600),  # ... and per enquiry link, so one link cannot be flooded
    "enquiry.address": (3, 86400),  # ... and per e-mail address
    "doc.pay": (30, 3600),  # starting or finishing an online payment, per client IP
    "billing.keys": (10, 3600),  # changing a studio's payment keys (tries at the password)
    "doc.view": (240, 60),  # a client opening a document, per client IP
    "doc.decide": (20, 3600),  # accept / decline / agree, per client IP
    "doc.logo": (120, 60),  # the studio logo on a client page, per client IP
    # Phase 21: the public portfolio page. Anyone may open it; these stop floods and scraping
    "portfolio.view": (240, 60),  # opening a portfolio, per client IP
    "portfolio.file": (900, 60),  # its photos and logo, per client IP
    "portfolio.sitemap": (30, 60),  # the sitemap, per client IP
    "portfolio.enquiry": (5, 3600),  # sending an enquiry from the page, per client IP
    "portfolio.enquiry_page": (60, 3600),  # ... and per portfolio, so one page cannot be flooded
    "portfolio.enquiry_address": (3, 86400),  # ... and per e-mail address
    "portfolio.edit": (120, 60),  # editing the portfolio, per user
    # Phase 22: billing, platform administration, account mail
    "billing.edit": (60, 60),  # plan, passes, billing details, per user
    "billing.webhook": (600, 60),  # payment-gateway webhooks, per client IP
    "billing.invoice": (60, 60),  # opening invoices, per user
    "admin.read": (240, 60),  # platform administration, per user
    "admin.write": (60, 60),
    "auth.forgot": (10, 3600),  # asking for a reset link, per client IP
    "auth.forgot_address": (3, 3600),  # ... and per e-mail address
    "auth.reset": (20, 3600),  # using a reset link, per client IP (stops guessing)
    "auth.verify": (30, 3600),  # using a verification link, per client IP
    "auth.verify_send": (5, 3600),  # sending the verification mail again, per user
    "message.code": (3, 3600),  # codes to one address or number
    "message.code_ip": (10, 3600),  # codes asked for from one network
    "message.send": (60, 3600),  # messages a studio member sends by hand
    "messaging.webhook": (6000, 3600),
    "account.security": (30, 3600),  # changing the account or confirming the password, per user
    "auth.email_link": (30, 3600),  # address-change links, per client IP
    "privacy.request": (5, 3600),  # a guest asking about their data, per client IP
    "review.act": (120, 60),  # approving or rejecting uploads, per user
    # Phase 20: the desktop uploader. A pairing code is typed by a person; a linked computer is busy
    "device.create": (20, 3600),  # new pairing codes, per user
    "device.pair": (10, 3600),  # redeeming a code, per client IP (stops guessing)
    "device.call": (6000, 60),  # a linked computer's own calls, per computer
}

_PRUNE_PROBABILITY = 0.02


class RateLimited(HTTPException):
    """429 with a machine-readable body and a `Retry-After` header (see app.web_security)."""

    def __init__(self, retry_after: int, message: str = "Too many requests. Try again shortly."):
        super().__init__(429, message, headers={"Retry-After": str(retry_after)})
        self.retry_after = retry_after


def _digest(name: str, key: str) -> str:
    secret = get_settings().secret_key.encode()
    return hmac.new(secret, f"{name}|{key}".encode(), hashlib.sha256).hexdigest()[:40]


def client_ip(request: Request) -> str:
    if get_settings().trust_forwarded_for:
        fwd = request.headers.get("x-forwarded-for", "")
        if fwd:  # the LAST entry is the one our own proxy appended
            return fwd.split(",")[-1].strip() or "?"
    return request.client.host if request.client else "?"


def _own_session(db: Session) -> Session:
    # Never the global SessionLocal: in tests (and in scripts) the request session is bound to a
    # disposable database and this must follow it.
    return Session(bind=db.get_bind(), autoflush=False, expire_on_commit=False)


def _estimate(s: Session, bucket: str, window: int, now: float) -> float:
    idx = int(now // window)
    rows = dict(
        s.execute(
            text(
                "SELECT window_idx, hits FROM rate_limit_counter "
                "WHERE bucket = :b AND window_idx IN (:cur, :prev)"
            ),
            {"b": bucket, "cur": idx, "prev": idx - 1},
        ).all()
    )
    frac_prev = 1.0 - (now % window) / window
    return rows.get(idx, 0) + rows.get(idx - 1, 0) * frac_prev


def _add(s: Session, bucket: str, window: int, now: float) -> None:
    idx = int(now // window)
    s.execute(
        text(
            "INSERT INTO rate_limit_counter (bucket, window_idx, hits, expires_at) "
            "VALUES (:b, :w, 1, :exp) ON CONFLICT (bucket, window_idx) "
            "DO UPDATE SET hits = rate_limit_counter.hits + 1"
        ),
        {"b": bucket, "w": idx, "exp": datetime.fromtimestamp((idx + 2) * window, UTC)},
    )
    if random.random() < _PRUNE_PROBABILITY:
        s.execute(delete(RateLimitCounter).where(RateLimitCounter.expires_at < datetime.now(UTC)))


def _retry_after(window: int, now: float) -> int:
    return max(1, math.ceil(window - (now % window)))


class FailureLimiter:
    """Blocks a key after `max_failures` failures inside `window_seconds`."""

    def __init__(self, name: str, max_failures: int, window_seconds: int) -> None:
        self.name, self.max_failures, self.window = name, max_failures, window_seconds

    def _bucket(self, key: str) -> str:
        return _digest(self.name, key)

    def blocked(self, db: Session, key: str) -> bool:
        if not get_settings().rate_limit_enabled:
            return False
        with _own_session(db) as s:
            return _estimate(s, self._bucket(key), self.window, time.time()) >= self.max_failures

    def retry_after(self) -> int:
        return _retry_after(self.window, time.time())

    def record_failure(self, db: Session, key: str) -> None:
        with _own_session(db) as s:
            _add(s, self._bucket(key), self.window, time.time())
            s.commit()

    def clear(self, db: Session, key: str) -> None:
        with _own_session(db) as s:
            s.execute(delete(RateLimitCounter).where(RateLimitCounter.bucket == self._bucket(key)))
            s.commit()

    def raise_if_blocked(self, db: Session, key: str) -> None:
        if self.blocked(db, key):
            raise RateLimited(self.retry_after(), "Too many attempts. Try again later.")


login_limiter = FailureLimiter("login", max_failures=5, window_seconds=15 * 60)
guest_entry_limiter = FailureLimiter("guest-entry", 20, 15 * 60)  # per client IP
grant_password_limiter = FailureLimiter("grant-password", 10, 15 * 60)  # per grant
search_limiter = FailureLimiter("search", 60, 60 * 60)  # per client IP


def reset_all() -> None:
    """Kept for the test harness; the tables are emptied with the rest of the test database."""


def limit_for(name: str) -> tuple[int, int]:
    maximum, window = DEFAULT_LIMITS[name]
    override = get_settings().rate_limit_overrides.get(name)
    if override:
        m, _, w = override.partition("/")
        maximum, window = int(m), int(w or window)
    return maximum, window


def hit(db: Session, name: str, key: str, window: int) -> float:
    """Count one use of `key` and say how many there were in the window. Unlike `enforce` this always
    counts: it backs rules that are part of the design (a code works once), not abuse limits."""
    bucket = _digest(f"once:{name}", key)
    now = time.time()
    with _own_session(db) as s:
        _add(s, bucket, window, now)
        s.commit()
        return _estimate(s, bucket, window, now)


def enforce(db: Session, name: str, key: str) -> None:
    """Count one call of `name` by `key`; raise RateLimited when it is over its limit."""
    if not get_settings().rate_limit_enabled:
        return
    maximum, window = limit_for(name)
    bucket = _digest(f"hit:{name}", key)
    now = time.time()
    with _own_session(db) as s:
        # Count first, then judge: concurrent callers cannot all slip under the limit.
        _add(s, bucket, window, now)
        s.commit()
        used = _estimate(s, bucket, window, now)
    if used > maximum:
        raise RateLimited(_retry_after(window, now))


def expire_before(db: Session, when: datetime | None = None) -> int:
    """Housekeeping for the worker: drop counters of windows that can no longer matter."""
    with _own_session(db) as s:
        n = s.execute(
            delete(RateLimitCounter).where(
                RateLimitCounter.expires_at < (when or datetime.now(UTC) - timedelta(seconds=1))
            )
        ).rowcount
        s.commit()
        return n
