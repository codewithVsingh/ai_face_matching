"""Event analytics (Phase 18): privacy-conscious AGGREGATES for photographers, organizers and sponsors.

Everything here is computed on request from records that already exist and are kept long enough:
the audit log (never pruned), tables that persist (consents, processing jobs, photos, storage
objects) and the daily e-mail counters. Nothing identifies a person:

* a guest is never named, listed or followed. Per-visit questions ("did this visit also search?") are
  answered INSIDE the database and only totals leave it; there is no drill-down and no id in any result;
* no IP address, user agent, fingerprint or persistent visitor id is stored to make the numbers
  better - "unique visitors" is an honest lower-bound estimate (see `unique_note`);
* face data is not used at all: only the fact that a search happened and how many photos it found.

The definitions are returned with the numbers so every screen and export can say what a figure means."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import HTTPException, status
from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.orm import Session

from app import usage
from app.models import Event, Organization

MAX_RANGE_DAYS = 400
MAX_HOURLY_DAYS = 31
GRAINS = ("hour", "day", "month")

DEFINITIONS: dict[str, str] = {
    "visits": "A visit is one guest session started through a link (not a staff preview).",
    "unique_visitors": (
        "Visits where the browser did not already hold a valid guest session. An expired or "
        "cleared cookie counts as new, so this is an estimate that can only be too high, never too low."
    ),
    "registrations": (
        "Shown as separate lines because they mean different things: guests who agreed to face "
        "matching, e-mail alert sign-ups, RSVP replies and consent-based leads."
    ),
    "discovery": "A discovery request is one 'find my photos' search. 'Found nothing' means zero photos matched.",
    "funnel": (
        "Each step counts visits that reached it, counted inside the database. No visit or person "
        "can be looked up behind a number."
    ),
    "sources": "QR = the link was opened from a QR code made in QR Studio. Older printed codes count as link.",
    "downloads": "Single-photo downloads plus ZIP files fetched. Photos in ZIPs are counted from the ZIP.",
    "shares": "Successful shares through the phone's share sheet. Copying a link cannot be observed.",
    "notifications": "E-mail outcomes by UTC day. Mail is only verified against the local mail catcher.",
}


# ---- the window --------------------------------------------------------------------------------
@dataclass(frozen=True)
class Window:
    lo: datetime  # UTC, inclusive
    hi: datetime  # UTC, exclusive
    tz: str
    grain: str
    first: date  # local dates, both inclusive
    last: date

    @property
    def days(self) -> int:
        return (self.last - self.first).days + 1


# Browsers (Chromium reports "Asia/Calcutta") and older settings still use these names. Python's
# tzdata accepts them but current PostgreSQL builds have dropped them, so they are renamed to the
# current name before anything is computed (found in the Phase 18 browser walkthrough).
_RENAMED_ZONES = {
    "Asia/Calcutta": "Asia/Kolkata",
    "Asia/Katmandu": "Asia/Kathmandu",
    "Asia/Rangoon": "Asia/Yangon",
    "Asia/Saigon": "Asia/Ho_Chi_Minh",
    "Asia/Dacca": "Asia/Dhaka",
    "Europe/Kiev": "Europe/Kyiv",
    "America/Buenos_Aires": "America/Argentina/Buenos_Aires",
    "America/Indianapolis": "America/Indiana/Indianapolis",
    "Atlantic/Faeroe": "Atlantic/Faroe",
    "Pacific/Samoa": "Pacific/Pago_Pago",
}


def _bad(message: str) -> HTTPException:
    return HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, message)


def workspace_zone(db: Session, org_id: uuid.UUID) -> str:
    org = db.get(Organization, org_id)
    name = (org.settings or {}).get("timezone") if org is not None else None
    return name or "UTC"


def make_window(
    first: date | None,
    last: date | None,
    tz: str | None,
    grain: str | None,
    *,
    default_tz: str = "UTC",
    default_days: int = 30,
) -> Window:
    name = _RENAMED_ZONES.get(tz or default_tz, tz or default_tz)
    try:
        zone = ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError, OSError):
        raise _bad("Unknown time zone") from None
    today = datetime.now(zone).date()
    last = last or today
    first = first or (last - timedelta(days=default_days - 1))
    if first > last:
        raise _bad("The start date is after the end date")
    if (last - first).days + 1 > MAX_RANGE_DAYS:
        raise _bad(f"Choose at most {MAX_RANGE_DAYS} days")
    g = grain or ("hour" if (last - first).days + 1 <= 2 else "day")
    if g not in GRAINS:
        raise _bad("grain must be hour, day or month")
    if g == "hour" and (last - first).days + 1 > MAX_HOURLY_DAYS:
        raise _bad(f"Hourly numbers are available for at most {MAX_HOURLY_DAYS} days")
    lo = datetime.combine(first, time.min, tzinfo=zone).astimezone(UTC)
    hi = datetime.combine(last + timedelta(days=1), time.min, tzinfo=zone).astimezone(UTC)
    return Window(lo=lo, hi=hi, tz=name, grain=g, first=first, last=last)


def bucket_keys(w: Window) -> list[datetime]:
    """Every bucket start in the window as a NAIVE local time - the same thing the database's
    `date_trunc(grain, created_at AT TIME ZONE tz)` returns - so empty hours show as zeros. Across a
    clock change the repeated local hour is one bucket (as in the database); the skipped hour is absent."""
    zone = ZoneInfo(w.tz)
    out: list[datetime] = []
    if w.grain == "hour":
        t = w.lo
        while t < w.hi:
            local = t.astimezone(zone).replace(minute=0, second=0, microsecond=0, tzinfo=None)
            if not out or out[-1] != local:
                out.append(local)
            t += timedelta(hours=1)
    elif w.grain == "day":
        d = w.first
        while d <= w.last:
            out.append(datetime.combine(d, time.min))
            d += timedelta(days=1)
    else:
        y, m = w.first.year, w.first.month
        while date(y, m, 1) <= w.last:
            out.append(datetime(y, m, 1))
            y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    return out


# ---- result shapes -------------------------------------------------------------------------------
class Point(BaseModel):
    t: str  # local time of the bucket start, ISO without zone
    visits: int = 0
    searches: int = 0
    downloads: int = 0
    shares: int = 0


class Funnel(BaseModel):
    visits: int
    consented: int
    searched: int
    found: int
    downloaded: int


class Sources(BaseModel):
    qr: int
    link: int
    alert_email: int
    other: int


class Registrations(BaseModel):
    face_search_consents: int
    alert_signups: int
    alert_subscribers_now: int
    rsvp_replies: int
    leads: int


class Discovery(BaseModel):
    searches: int
    found: int
    found_nothing: int
    consents_withdrawn: int
    nothing_rate: float | None  # None until there are enough searches to say anything
    enough_data: bool


class Downloads(BaseModel):
    single: int
    single_web: int
    single_original: int
    zip_requests: int
    zip_downloads: int
    zip_photos: int
    shares: int


class LinkRow(BaseModel):
    id: uuid.UUID
    label: str | None
    kind: str
    state: str  # active | revoked | expired
    visits: int
    searches: int
    downloads: int


class Processing(BaseModel):
    photos_ready: int
    photos_processing: int
    photos_failed: int
    photos_quarantined: int
    jobs_succeeded: int
    jobs_failed: int
    jobs_waiting: int
    failure_rate: float | None
    avg_seconds: float | None
    failures: dict[str, int]


class StorageUse(BaseModel):
    original_bytes: int
    preview_bytes: int
    thumbnail_bytes: int
    workspace_quota_bytes: int | None
    workspace_used_bytes: int
    share_of_quota: float | None


class MailStats(BaseModel):
    sent: int
    failed: int
    expired: int
    waiting: int
    by_family: dict[str, dict[str, int]]


class PhotographerRow(BaseModel):
    name: str
    photos: int
    ready: int
    failed: int
    bytes: int


class Analytics(BaseModel):
    first: date
    last: date
    tz: str
    grain: str
    visits: int
    unique_visitors: int
    returning_visits: int
    unclassified_visits: int
    unique_note: str
    sources: Sources
    registrations: Registrations
    discovery: Discovery
    downloads: Downloads
    funnel: Funnel
    series: list[Point]
    links: list[LinkRow]
    processing: Processing
    storage: StorageUse
    mail: MailStats
    photographers: list[PhotographerRow]
    definitions: dict[str, str]


# ---- queries ---------------------------------------------------------------------------------------
# Rows from a staff preview carry meta.preview = true and are never counted. `meta ->> 'preview'`
# is NULL for everything else.
_REAL = "(meta ->> 'preview') IS NULL"


def _row(db: Session, sql: str, **params):
    return db.execute(text(sql), params).one()


def totals(db: Session, event_id: uuid.UUID, w: Window) -> dict[str, int]:
    r = _row(
        db,
        f"""
        SELECT
          count(*) FILTER (WHERE action = 'guest.enter' AND decision = 'allow') AS visits,
          count(*) FILTER (WHERE action = 'guest.enter' AND decision = 'allow'
                           AND meta ->> 'returning' = 'false') AS fresh,
          count(*) FILTER (WHERE action = 'guest.enter' AND decision = 'allow'
                           AND meta ->> 'returning' = 'true') AS returning,
          count(*) FILTER (WHERE action = 'guest.enter' AND decision = 'allow'
                           AND meta ->> 'src' = 'qr') AS src_qr,
          count(*) FILTER (WHERE action = 'guest.enter' AND decision = 'allow'
                           AND meta ->> 'src' = 'alert_email') AS src_alert,
          count(*) FILTER (WHERE action = 'guest.enter' AND decision = 'allow'
                           AND meta ->> 'via' IS NOT NULL
                           AND meta ->> 'via' <> 'alert_email') AS src_other,
          count(*) FILTER (WHERE action = 'guest.search') AS searches,
          count(*) FILTER (WHERE action = 'guest.search'
                           AND coalesce((meta ->> 'result_count')::int, 0) = 0) AS searches_empty,
          count(*) FILTER (WHERE action = 'guest.consent_granted') AS consents,
          count(*) FILTER (WHERE action = 'guest.consent_withdrawn') AS withdrawn,
          count(*) FILTER (WHERE action = 'guest.download') AS single,
          count(*) FILTER (WHERE action = 'guest.download'
                           AND meta ->> 'quality' = 'original') AS single_original,
          count(*) FILTER (WHERE action = 'guest.export.request') AS zip_requests,
          count(*) FILTER (WHERE action = 'guest.export.download') AS zip_downloads,
          coalesce(sum((meta ->> 'photos')::int)
                   FILTER (WHERE action = 'guest.export.download'), 0) AS zip_photos,
          count(*) FILTER (WHERE action = 'guest.share') AS shares,
          count(*) FILTER (WHERE action = 'guest.alert_signup') AS alert_signups,
          count(*) FILTER (WHERE action = 'invitation.reply') AS rsvp_replies,
          count(*) FILTER (WHERE action = 'guest.lead') AS leads
        FROM audit_event
        WHERE event_id = :e AND created_at >= :lo AND created_at < :hi AND {_REAL}
        """,
        e=event_id,
        lo=w.lo,
        hi=w.hi,
    )
    return {k: int(v or 0) for k, v in r._mapping.items()}


def funnel(db: Session, event_id: uuid.UUID, w: Window) -> Funnel:
    """Visits that started in the window and what the SAME visits went on to do (up to two days
    later). Counted with set logic inside the database; only the five totals come out."""
    r = _row(
        db,
        f"""
        WITH s AS (
          SELECT DISTINCT object_id AS sid FROM audit_event
          WHERE event_id = :e AND action = 'guest.enter' AND decision = 'allow'
            AND created_at >= :lo AND created_at < :hi AND {_REAL}
        ), act AS (
          SELECT action, object_id AS sid, meta FROM audit_event
          WHERE event_id = :e AND created_at >= :lo AND created_at < :hi_plus AND {_REAL}
            AND action IN ('guest.consent_granted', 'guest.search', 'guest.download')
          UNION ALL
          SELECT action, meta ->> 'session' AS sid, meta FROM audit_event
          WHERE event_id = :e AND created_at >= :lo AND created_at < :hi_plus AND {_REAL}
            AND action = 'guest.export.request'
        )
        SELECT
          (SELECT count(*) FROM s) AS visits,
          (SELECT count(DISTINCT sid) FROM act WHERE action = 'guest.consent_granted'
             AND sid IN (SELECT sid FROM s)) AS consented,
          (SELECT count(DISTINCT sid) FROM act WHERE action = 'guest.search'
             AND sid IN (SELECT sid FROM s)) AS searched,
          (SELECT count(DISTINCT sid) FROM act WHERE action = 'guest.search'
             AND coalesce((meta ->> 'result_count')::int, 0) > 0
             AND sid IN (SELECT sid FROM s)) AS found,
          (SELECT count(DISTINCT sid) FROM act
             WHERE action IN ('guest.download', 'guest.export.request')
             AND sid IN (SELECT sid FROM s)) AS downloaded
        """,
        e=event_id,
        lo=w.lo,
        hi=w.hi,
        hi_plus=w.hi + timedelta(days=2),
    )
    return Funnel(**{k: int(v or 0) for k, v in r._mapping.items()})


def series(db: Session, event_id: uuid.UUID, w: Window) -> list[Point]:
    if db.scalar(text("SELECT 1 FROM pg_timezone_names WHERE name = :tz"), {"tz": w.tz}) is None:
        raise _bad("This time zone is not supported")  # never a 500 for a name the database lacks
    rows = db.execute(
        text(
            f"""
            SELECT date_trunc(:grain, created_at AT TIME ZONE :tz) AS b,
              count(*) FILTER (WHERE action = 'guest.enter' AND decision = 'allow') AS visits,
              count(*) FILTER (WHERE action = 'guest.search') AS searches,
              count(*) FILTER (WHERE action IN ('guest.download', 'guest.export.download')) AS downloads,
              count(*) FILTER (WHERE action = 'guest.share') AS shares
            FROM audit_event
            WHERE event_id = :e AND created_at >= :lo AND created_at < :hi AND {_REAL}
              AND action IN ('guest.enter', 'guest.search', 'guest.download',
                             'guest.export.download', 'guest.share')
            GROUP BY b
            """
        ),
        {"grain": w.grain, "tz": w.tz, "e": event_id, "lo": w.lo, "hi": w.hi},
    ).all()
    by = {r.b: r for r in rows}
    out = []
    for key in bucket_keys(w):
        r = by.get(key)
        out.append(
            Point(
                t=key.isoformat(timespec="minutes"),
                visits=int(r.visits) if r else 0,
                searches=int(r.searches) if r else 0,
                downloads=int(r.downloads) if r else 0,
                shares=int(r.shares) if r else 0,
            )
        )
    return out


def links(db: Session, event_id: uuid.UUID, w: Window) -> list[LinkRow]:
    """Per link, from the audit log (durable). Rows written before Phase 18 do not name their link;
    those are matched through the guest session while it still exists."""
    usage_rows = db.execute(
        text(
            """
            SELECT coalesce(a.meta ->> 'grant', gs.grant_id::text) AS g,
              count(*) FILTER (WHERE a.action = 'guest.enter' AND a.decision = 'allow') AS visits,
              count(*) FILTER (WHERE a.action = 'guest.search') AS searches,
              count(*) FILTER (WHERE a.action IN ('guest.download', 'guest.export.download')) AS downloads
            FROM audit_event a
            LEFT JOIN guest_session gs
              ON a.meta ->> 'grant' IS NULL AND a.object_type = 'guest_session'
             AND gs.id::text = a.object_id
            WHERE a.event_id = :e AND a.created_at >= :lo AND a.created_at < :hi
              AND (a.meta ->> 'preview') IS NULL
              AND a.action IN ('guest.enter', 'guest.search', 'guest.download')
            GROUP BY g
            """
        ),
        {"e": event_id, "lo": w.lo, "hi": w.hi},
    ).all()
    stats = {r.g: r for r in usage_rows if r.g}
    grants = db.execute(
        text(
            """
            SELECT id, label, kind, revoked_at, expires_at FROM access_grant
            WHERE event_id = :e AND preview = false ORDER BY created_at DESC
            """
        ),
        {"e": event_id},
    ).all()
    now = datetime.now(UTC)
    out = []
    for g in grants:
        r = stats.get(str(g.id))
        state = (
            "revoked"
            if g.revoked_at is not None
            else "expired"
            if g.expires_at is not None and g.expires_at <= now
            else "active"
        )
        out.append(
            LinkRow(
                id=g.id,
                label=g.label,
                kind=g.kind,
                state=state,
                visits=int(r.visits) if r else 0,
                searches=int(r.searches) if r else 0,
                downloads=int(r.downloads) if r else 0,
            )
        )
    return out


def link_usage(db: Session, event_id: uuid.UUID) -> dict[str, tuple[int, int, datetime | None]]:
    """All-time visits, searches and the last visit per link, for the Sharing tab. Durable: it
    does not shrink when old guest sessions are deleted."""
    rows = db.execute(
        text(
            """
            SELECT coalesce(a.meta ->> 'grant', gs.grant_id::text) AS g,
              count(*) FILTER (WHERE a.action = 'guest.enter' AND a.decision = 'allow') AS visits,
              count(*) FILTER (WHERE a.action = 'guest.search') AS searches,
              max(a.created_at) FILTER (WHERE a.action = 'guest.enter' AND a.decision = 'allow') AS last_visit
            FROM audit_event a
            LEFT JOIN guest_session gs
              ON a.meta ->> 'grant' IS NULL AND a.object_type = 'guest_session'
             AND gs.id::text = a.object_id
            WHERE a.event_id = :e AND (a.meta ->> 'preview') IS NULL
              AND a.action IN ('guest.enter', 'guest.search')
            GROUP BY g
            """
        ),
        {"e": event_id},
    ).all()
    return {r.g: (int(r.visits), int(r.searches), r.last_visit) for r in rows if r.g}


def processing(db: Session, event_id: uuid.UUID, w: Window) -> Processing:
    assets = dict(
        db.execute(
            text(
                "SELECT status, count(*) FROM media_asset WHERE event_id = :e AND deleted_at IS NULL "
                "GROUP BY status"
            ),
            {"e": event_id},
        ).all()
    )
    jobs = dict(
        db.execute(
            text(
                "SELECT state, count(*) FROM processing_job WHERE event_id = :e "
                "AND created_at >= :lo AND created_at < :hi GROUP BY state"
            ),
            {"e": event_id, "lo": w.lo, "hi": w.hi},
        ).all()
    )
    failures = {
        (code or "unknown"): int(n)
        for code, n in db.execute(
            text(
                "SELECT failure_code, count(*) FROM processing_job WHERE event_id = :e "
                "AND state = 'failed' AND created_at >= :lo AND created_at < :hi GROUP BY failure_code"
            ),
            {"e": event_id, "lo": w.lo, "hi": w.hi},
        ).all()
    }
    avg = db.scalar(
        text(
            "SELECT avg(extract(epoch FROM (finished_at - created_at))) FROM processing_job "
            "WHERE event_id = :e AND state = 'succeeded' AND kind = 'process_asset' "
            "AND finished_at IS NOT NULL AND created_at >= :lo AND created_at < :hi"
        ),
        {"e": event_id, "lo": w.lo, "hi": w.hi},
    )
    ok, bad = int(jobs.get("succeeded", 0)), int(jobs.get("failed", 0))
    return Processing(
        photos_ready=int(assets.get("ready", 0)),
        photos_processing=int(assets.get("processing", 0)) + int(assets.get("uploaded", 0)),
        photos_failed=int(assets.get("failed", 0)),
        photos_quarantined=int(assets.get("quarantined", 0)),
        jobs_succeeded=ok,
        jobs_failed=bad,
        jobs_waiting=int(jobs.get("queued", 0)) + int(jobs.get("leased", 0)),
        failure_rate=round(bad / (ok + bad), 4) if ok + bad else None,
        avg_seconds=round(float(avg), 1) if avg is not None else None,
        failures=failures,
    )


def storage(db: Session, event: Event) -> StorageUse:
    by_kind = dict(
        db.execute(
            text(
                "SELECT o.kind, coalesce(sum(o.byte_size), 0) FROM storage_object o "
                "JOIN media_asset a ON a.id = o.asset_id WHERE a.event_id = :e GROUP BY o.kind"
            ),
            {"e": event.id},
        ).all()
    )
    org = db.get(Organization, event.org_id)
    s = usage.summary(db, org) if org is not None else None
    original = int(by_kind.get("original", 0))
    quota = s.quota_bytes if s else None
    return StorageUse(
        original_bytes=original,
        preview_bytes=int(by_kind.get("preview", 0)),
        thumbnail_bytes=int(by_kind.get("thumb", 0)),
        workspace_quota_bytes=quota,
        workspace_used_bytes=s.charged_bytes if s else 0,
        share_of_quota=round(original / quota, 4) if quota else None,
    )


def mail(db: Session, event_id: uuid.UUID, w: Window) -> MailStats:
    rows = db.execute(
        text(
            "SELECT metric, sum(value) FROM event_metric_day WHERE event_id = :e "
            "AND day >= :d1 AND day <= :d2 AND metric LIKE 'mail.%' GROUP BY metric"
        ),
        {"e": event_id, "d1": w.lo.date(), "d2": (w.hi - timedelta(seconds=1)).date()},
    ).all()
    total = {"sent": 0, "failed": 0, "expired": 0}
    families: dict[str, dict[str, int]] = {}
    for metric, value in rows:
        _, outcome, family = metric.split(".", 2)
        total[outcome] = total.get(outcome, 0) + int(value)
        families.setdefault(family, {})[outcome] = int(value)
    waiting = db.scalar(
        text(
            "SELECT count(*) FROM outbound_message WHERE event_id = :e AND state IN ('queued', 'sending')"
        ),
        {"e": event_id},
    )
    return MailStats(
        sent=total["sent"],
        failed=total["failed"],
        expired=total["expired"],
        waiting=int(waiting or 0),
        by_family=families,
    )


def photographers(db: Session, event: Event) -> list[PhotographerRow]:
    rows = db.execute(
        text(
            """
            SELECT a.uploaded_by AS uid, u.display_name AS name, m.user_id AS member,
                   count(*) AS photos,
                   count(*) FILTER (WHERE a.status = 'ready') AS ready,
                   count(*) FILTER (WHERE a.status IN ('failed', 'quarantined')) AS failed,
                   coalesce(sum(a.byte_size), 0) AS bytes
            FROM media_asset a
            LEFT JOIN app_user u ON u.id = a.uploaded_by
            LEFT JOIN membership m ON m.user_id = a.uploaded_by AND m.org_id = a.org_id
            WHERE a.event_id = :e AND a.deleted_at IS NULL
            GROUP BY a.uploaded_by, u.display_name, m.user_id
            ORDER BY photos DESC
            """
        ),
        {"e": event.id},
    ).all()
    out = []
    for r in rows:
        # only people who belong to this workspace are named; anyone else is not identified
        name = r.name if r.uid is not None and r.member is not None else "Former or unknown member"
        out.append(
            PhotographerRow(
                name=name, photos=int(r.photos), ready=int(r.ready), failed=int(r.failed), bytes=int(r.bytes)
            )
        )
    return out


MIN_SEARCHES_FOR_RATE = 20  # below this a percentage says nothing


def build(db: Session, event: Event, w: Window) -> Analytics:
    t = totals(db, event.id, w)
    subscribers = db.scalar(
        text("SELECT count(*) FROM guest_subscription WHERE event_id = :e AND state = 'active'"),
        {"e": event.id},
    )
    leads = t["leads"]
    enough = t["searches"] >= MIN_SEARCHES_FOR_RATE
    return Analytics(
        first=w.first,
        last=w.last,
        tz=w.tz,
        grain=w.grain,
        visits=t["visits"],
        unique_visitors=t["fresh"],
        returning_visits=t["returning"],
        unclassified_visits=max(t["visits"] - t["fresh"] - t["returning"], 0),
        unique_note=DEFINITIONS["unique_visitors"],
        sources=Sources(
            qr=t["src_qr"],
            alert_email=t["src_alert"],
            other=t["src_other"],
            link=max(t["visits"] - t["src_qr"] - t["src_alert"] - t["src_other"], 0),
        ),
        registrations=Registrations(
            face_search_consents=t["consents"],
            alert_signups=t["alert_signups"],
            alert_subscribers_now=int(subscribers or 0),
            rsvp_replies=t["rsvp_replies"],
            leads=leads,
        ),
        discovery=Discovery(
            searches=t["searches"],
            found=t["searches"] - t["searches_empty"],
            found_nothing=t["searches_empty"],
            consents_withdrawn=t["withdrawn"],
            nothing_rate=round(t["searches_empty"] / t["searches"], 4) if enough else None,
            enough_data=enough,
        ),
        downloads=Downloads(
            single=t["single"],
            single_web=t["single"] - t["single_original"],
            single_original=t["single_original"],
            zip_requests=t["zip_requests"],
            zip_downloads=t["zip_downloads"],
            zip_photos=t["zip_photos"],
            shares=t["shares"],
        ),
        funnel=funnel(db, event.id, w),
        series=series(db, event.id, w),
        links=links(db, event.id, w),
        processing=processing(db, event.id, w),
        storage=storage(db, event),
        mail=mail(db, event.id, w),
        photographers=photographers(db, event),
        definitions=DEFINITIONS,
    )


# ---- the public report: a subset that is safe to hand to a client or sponsor -------------------------
class Report(BaseModel):
    event_name: str
    event_date: date | None
    first: date
    last: date
    tz: str
    grain: str
    visits: int
    unique_visitors: int
    sources: Sources
    registrations: Registrations
    discovery: Discovery
    downloads: Downloads
    funnel: Funnel
    series: list[Point]
    definitions: dict[str, str]


def report_of(event: Event, a: Analytics) -> Report:
    """Engagement only: no links, no photographers, no processing, storage or mail details."""
    return Report(
        event_name=event.name,
        event_date=event.event_date,
        first=a.first,
        last=a.last,
        tz=a.tz,
        grain=a.grain,
        visits=a.visits,
        unique_visitors=a.unique_visitors,
        sources=a.sources,
        registrations=a.registrations,
        discovery=a.discovery,
        downloads=a.downloads,
        funnel=a.funnel,
        series=a.series,
        definitions={k: v for k, v in a.definitions.items() if k != "notifications"},
    )


# ---- the CSV (built when asked, never stored) ----------------------------------------------------------
def csv_rows(event: Event, a: Analytics) -> list[tuple[str, str, str, str]]:
    """(section, period, metric, value) - one long table that opens cleanly in a spreadsheet."""
    rng = f"{a.first.isoformat()} to {a.last.isoformat()} ({a.tz})"
    rows: list[tuple[str, str, str, str]] = []

    def add(section: str, metric: str, value: object, period: str = rng) -> None:
        rows.append((section, period, metric, "" if value is None else str(value)))

    add("Summary", "Visits", a.visits)
    add("Summary", "Unique visitors (estimate)", a.unique_visitors)
    add("Summary", "Returning visits", a.returning_visits)
    add("Summary", "Visits before returning was measured", a.unclassified_visits)
    for k, v in a.sources.model_dump().items():
        add("Sources", k.replace("_", " "), v)
    for k, v in a.registrations.model_dump().items():
        add("Registrations", k.replace("_", " "), v)
    for k, v in a.discovery.model_dump().items():
        add("Discovery", k.replace("_", " "), v)
    for k, v in a.downloads.model_dump().items():
        add("Downloads", k.replace("_", " "), v)
    for k, v in a.funnel.model_dump().items():
        add("Funnel", k, v)
    for k, v in a.processing.model_dump().items():
        if k != "failures":
            add("Processing", k.replace("_", " "), v)
    for code, n in a.processing.failures.items():
        add("Processing failures", code, n)
    for k, v in a.storage.model_dump().items():
        add("Storage", k.replace("_", " "), v)
    add("Mail", "sent", a.mail.sent)
    add("Mail", "failed", a.mail.failed)
    add("Mail", "expired", a.mail.expired)
    for link in a.links:
        label = link.label or "(no label)"
        add("Links", f"{label} - visits", link.visits)
        add("Links", f"{label} - searches", link.searches)
        add("Links", f"{label} - downloads", link.downloads)
    for p in a.photographers:
        add("Photographers", f"{p.name} - photos", p.photos)
        add("Photographers", f"{p.name} - bytes", p.bytes)
    for pt in a.series:
        for name in ("visits", "searches", "downloads", "shares"):
            add("Activity", name, getattr(pt, name), period=pt.t)
    return rows


# ---- live operations --------------------------------------------------------------------------------
class Operations(BaseModel):
    paused: bool
    paused_at: datetime | None
    pause_note: str | None
    jobs_waiting: int
    jobs_running: int
    failure_rate_24h: float | None
    active_sessions: int
    visits_15m: int
    searches_15m: int
    mail_waiting: int
    photos_processing: int
    photos_failed: int
    checked_at: datetime


def operations(db: Session, event: Event) -> Operations:
    now = datetime.now(UTC)
    since = now - timedelta(minutes=15)
    day = now - timedelta(hours=24)
    jobs = dict(
        db.execute(
            text("SELECT state, count(*) FROM processing_job WHERE event_id = :e GROUP BY state"),
            {"e": event.id},
        ).all()
    )
    recent = dict(
        db.execute(
            text(
                "SELECT state, count(*) FROM processing_job WHERE event_id = :e AND finished_at >= :d "
                "AND state IN ('succeeded', 'failed') GROUP BY state"
            ),
            {"e": event.id, "d": day},
        ).all()
    )
    ok, bad = int(recent.get("succeeded", 0)), int(recent.get("failed", 0))
    live = _row(
        db,
        f"""
        SELECT
          count(*) FILTER (WHERE action = 'guest.enter' AND decision = 'allow') AS visits,
          count(*) FILTER (WHERE action = 'guest.search') AS searches
        FROM audit_event
        WHERE event_id = :e AND created_at >= :since AND {_REAL}
          AND action IN ('guest.enter', 'guest.search')
        """,
        e=event.id,
        since=since,
    )
    active = db.scalar(
        text(
            "SELECT count(*) FROM guest_session WHERE event_id = :e AND revoked_at IS NULL "
            "AND expires_at > :now"
        ),
        {"e": event.id, "now": now},
    )
    waiting = db.scalar(
        text("SELECT count(*) FROM outbound_message WHERE event_id = :e AND state IN ('queued', 'sending')"),
        {"e": event.id},
    )
    assets = dict(
        db.execute(
            text(
                "SELECT status, count(*) FROM media_asset WHERE event_id = :e AND deleted_at IS NULL "
                "GROUP BY status"
            ),
            {"e": event.id},
        ).all()
    )
    return Operations(
        paused=event.guest_paused_at is not None,
        paused_at=event.guest_paused_at,
        pause_note=event.guest_pause_note,
        jobs_waiting=int(jobs.get("queued", 0)),
        jobs_running=int(jobs.get("leased", 0)),
        failure_rate_24h=round(bad / (ok + bad), 4) if ok + bad else None,
        active_sessions=int(active or 0),
        visits_15m=int(live.visits or 0),
        searches_15m=int(live.searches or 0),
        mail_waiting=int(waiting or 0),
        photos_processing=int(assets.get("processing", 0)) + int(assets.get("uploaded", 0)),
        photos_failed=int(assets.get("failed", 0)),
        checked_at=now,
    )


# ---- the whole workspace ---------------------------------------------------------------------------------
class EventRow(BaseModel):
    id: uuid.UUID
    name: str
    visits: int
    searches: int
    downloads: int


class WorkspaceAnalytics(BaseModel):
    first: date
    last: date
    tz: str
    visits: int
    searches: int
    downloads: int
    shares: int
    events: list[EventRow]


def workspace(db: Session, org_id: uuid.UUID, w: Window) -> WorkspaceAnalytics:
    rows = db.execute(
        text(
            """
            SELECT a.event_id AS id, e.name AS name,
              count(*) FILTER (WHERE a.action = 'guest.enter' AND a.decision = 'allow') AS visits,
              count(*) FILTER (WHERE a.action = 'guest.search') AS searches,
              count(*) FILTER (WHERE a.action IN ('guest.download', 'guest.export.download')) AS downloads,
              count(*) FILTER (WHERE a.action = 'guest.share') AS shares
            FROM audit_event a JOIN event e ON e.id = a.event_id
            WHERE a.org_id = :o AND a.created_at >= :lo AND a.created_at < :hi
              AND (a.meta ->> 'preview') IS NULL
              AND a.action IN ('guest.enter', 'guest.search', 'guest.download',
                               'guest.export.download', 'guest.share')
            GROUP BY a.event_id, e.name
            ORDER BY visits DESC, e.name
            """
        ),
        {"o": org_id, "lo": w.lo, "hi": w.hi},
    ).all()
    return WorkspaceAnalytics(
        first=w.first,
        last=w.last,
        tz=w.tz,
        visits=sum(int(r.visits) for r in rows),
        searches=sum(int(r.searches) for r in rows),
        downloads=sum(int(r.downloads) for r in rows),
        shares=sum(int(r.shares) for r in rows),
        events=[
            EventRow(
                id=r.id, name=r.name, visits=int(r.visits), searches=int(r.searches), downloads=int(r.downloads)
            )
            for r in rows
            if r.visits or r.searches or r.downloads
        ][:50],
    )
