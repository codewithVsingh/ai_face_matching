"""The plan catalogue and what can be bought. DRAFT VALUES (open decision D19): they come from the
owner's market-research file and were never reviewed by the owner as final prices. Prices are whole
paise before GST, for the whole billing cycle (what is billed, not a monthly rate).

`ensure_seeded` inserts any plan that is missing and never touches a row that exists, so an edit made
by the platform administrator survives a restart. A workspace with NO subscription row is a founding
workspace (the `founders` plan: no limits)."""

from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Plan

CYCLE_MONTHS = {"monthly": 1, "quarterly": 3, "half_yearly": 6, "annual": 12}
CYCLE_LABELS = {
    "monthly": "Monthly",
    "quarterly": "Every 3 months",
    "half_yearly": "Every 6 months",
    "annual": "Every 12 months",
}
FOUNDERS = "founders"
FREE_PLAN = "pinhole"
FRAMES_PER_UNIT = 10_000  # one "Extra Frames" unit


# 22.5: what a plan can include. Which plan has what follows the owner's market-research table; all of it
# is a draft (D19) the platform administrator can change under Admin > Plans.
FEATURES = {
    "logo": "Your logo on galleries",
    "watermark": "Watermarks",
    "no_badge": "Galleries without the EventLens name",
    "proofing": "Client proofing",
    "invitations": "Digital invitations and RSVP",
    "analytics_basic": "Event analytics",
    "analytics_full": "Full analytics and exports",
    "crm": "Studio CRM",
    "desktop": "The desktop uploader",
    "own_domain": "Your own domain",
}
_LENS = ("logo", "desktop")
_PRIME = (*_LENS, "watermark", "no_badge", "proofing")
_ZOOM = (*_PRIME, "invitations", "analytics_basic")
_WIDE = (*_ZOOM, "crm", "analytics_full")
_PANORAMA = (*_WIDE, "own_domain")


def rupees(*cycle_rupees: int) -> dict[str, int]:
    """(monthly, quarterly, half-yearly, annual) billed amounts in rupees -> paise."""
    return {c: r * 100 for c, r in zip(CYCLE_MONTHS, cycle_rupees, strict=True)}


@dataclass(frozen=True)
class SeedPlan:
    key: str
    name: str
    kind: str
    frames: int | None
    events: int | None
    seats: int | None
    prices: dict[str, int]
    sort: int
    messages: int | None = None  # SMS + WhatsApp a month (22.3); None = no limit
    features: tuple[str, ...] | None = None  # None = everything
    cull: int | None = None  # photos the desktop app may cull a month; None = no limit
    gallery_days: int | None = None  # None = galleries stay open while the plan is paid


SEED_PLANS: tuple[SeedPlan, ...] = (
    SeedPlan("pinhole", "Pinhole", "free", 2_000, 2, 1, {}, 10, 0, (), 0, 60),
    SeedPlan("lens", "Lens", "paid", 20_000, None, 1, rupees(299, 807, 1434, 2508), 20, 100, _LENS, 1_000),
    SeedPlan("prime", "Prime", "paid", 50_000, None, 1, rupees(549, 1482, 2634, 4608), 30, 300, _PRIME, 5_000),
    SeedPlan("zoom", "Zoom", "paid", 150_000, None, 2, rupees(1199, 3237, 5754, 10068), 40, 500, _ZOOM),
    SeedPlan("wide", "Wide", "paid", 300_000, None, 3, rupees(1999, 5397, 9594, 16788), 50, 1000, _WIDE),
    SeedPlan("panorama", "Panorama", "paid", 600_000, None, 5, rupees(3499, 9447, 16794, 29388), 60, 2000,
             _PANORAMA),
    SeedPlan("darkroom", "Darkroom", "custom", None, None, None, {}, 90),
    SeedPlan("founders", "Founders", "legacy", None, None, None, {}, 99),
)


@dataclass(frozen=True)
class PassSku:
    sku: str
    label: str
    count: int  # how many passes the purchase creates
    kind: str
    frames: int
    valid_days: int
    price_paise: int


PASS_SKUS: dict[str, PassSku] = {
    s.sku: s
    for s in (
        PassSku("single", "Single Event Pass", 1, "single", 3_000, 90, 29_900),
        PassSku("pack5", "5 Event Passes", 5, "single", 3_000, 90, 124_900),
        PassSku("pack15", "15 Event Passes", 15, "single", 3_000, 90, 299_900),
        PassSku("pack40", "40 Event Passes", 40, "single", 3_000, 90, 699_900),
        PassSku("plus", "Event Pass Plus", 1, "plus", 10_000, 90, 69_900),
    )
}
PASS_ACTIVATE_WITHIN_DAYS = 365

# recurring add-ons, priced per unit per MONTH (whole cycle = unit x months)
ADDON_UNIT_PAISE = {"frames": 9_900, "seats": 9_900}
# 22.5: bought once for one event
EVENT_ADDONS = {
    "keepsake": ("Keepsake Extension: gallery open 12 more months", 19_900),
    "sponsor": ("Sponsor Strip for one event", 99_900),
}


def ensure_seeded(db: Session) -> None:
    """Insert missing default plans (never changes an existing row). The caller commits."""
    have = set(db.scalars(select(Plan.key)))
    for p in SEED_PLANS:
        if p.key not in have:
            db.add(
                Plan(
                    key=p.key,
                    name=p.name,
                    kind=p.kind,
                    frame_limit=p.frames,
                    live_event_limit=p.events,
                    seat_limit=p.seats,
                    message_allowance=p.messages,
                    features=None if p.features is None else list(p.features),
                    cull_allowance=p.cull,
                    gallery_days=p.gallery_days,
                    prices=p.prices,
                    sort=p.sort,
                )
            )
    db.flush()


def get_plan(db: Session, key: str) -> Plan | None:
    plan = db.get(Plan, key)
    if plan is None:
        ensure_seeded(db)
        plan = db.get(Plan, key)
    return plan


def list_plans(db: Session, *, include_inactive: bool = False) -> list[Plan]:
    ensure_seeded(db)
    q = select(Plan).order_by(Plan.sort, Plan.key)
    if not include_inactive:
        q = q.where(Plan.active.is_(True))
    return list(db.scalars(q))
