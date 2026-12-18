"""Phase 21: the photographer portfolio - what a page may contain and which photos may be shown.

A portfolio is the studio's public page (`/p/<slug>`). Its content goes draft -> publish. The rules that
matter most are about photographs:

* a photo is on the page only because someone **chose it** in the picker (nothing is ever included
  automatically, no event or album is published as a whole);
* publishing needs a **ticked, versioned statement** about the right to show the photos (kept with who,
  when and how many photos);
* a photo is shown **only while** it is still ready, not in the trash, not removed and not hidden, and
  that is checked again on every request, so hiding or trashing a photo takes it off the page at once;
* only web-size copies are ever served, never an original.

Nothing here reads faces, guest sessions or search data."""

from __future__ import annotations

import re
import secrets
import uuid
from typing import Annotated, Literal
from urllib.parse import urlparse

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    ValidationError,
    field_validator,
    model_validator,
)
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import watermark
from app.closed import workspace_closed
from app.gallery_design import BodyFont, HeadingFont, Mode, Theme
from app.invitations import MAPS_HOSTS, clean_line
from app.models import MediaAsset, Organization, Portfolio, PortfolioOldSlug

SOCIAL_KEYS = ("instagram", "facebook", "youtube", "x", "linkedin", "tiktok", "pinterest")

# What the publisher confirms. The wording is an open owner decision (D18); the version is recorded
# with every publish, and a change of wording raises it so nobody has "agreed" to text they never saw.
AUTHORIZATION_VERSION = "2026-12-v1"
AUTHORIZATION_TEXT = (
    "I have the right to show every photo on this page to the public, and the people who can be "
    "recognised in them have agreed to that where their agreement is needed."
)

MAX_SERVICES = 12
MAX_GALLERIES = 8
MAX_PHOTOS_PER_GALLERY = 60
MAX_PHOTOS_TOTAL = 300
MAX_TESTIMONIALS = 12
MAX_PEOPLE = 8

# Words that are already routes, brand words, or would be confusing in an address.
RESERVED_SLUGS = frozenset(
    {
        "app", "api", "admin", "assets", "static", "login", "logout", "register", "welcome", "invite",
        "enquire", "enquiry", "contact", "about", "help", "support", "pricing", "billing", "settings",
        "account", "www", "mail", "ftp", "eventlens", "d", "i", "g", "r", "p", "s", "u", "sitemap",
        "robots", "favicon", "health", "healthz", "docs", "blog", "status", "null", "undefined",
    }
)
_SLUG = re.compile(r"^[a-z0-9][a-z0-9-]{1,38}[a-z0-9]$")
_HEX = re.compile(r"^#[0-9a-fA-F]{6}$")
_HOST = re.compile(
    r"^(?=.{4,253}$)(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}$"
)

Short = Annotated[str, StringConstraints(strip_whitespace=True, max_length=80)]
Line = Annotated[str, StringConstraints(strip_whitespace=True, max_length=120)]
Para = Annotated[str, StringConstraints(strip_whitespace=True, max_length=400)]


# ---- slugs and domains ------------------------------------------------------------------------------
def slug_problem(slug: str) -> str | None:
    """Why this cannot be the address, or None when it can."""
    if not _SLUG.match(slug) or "--" in slug:
        return "Use 3 to 40 lower-case letters, digits and single hyphens (not at the start or end)"
    if slug in RESERVED_SLUGS:
        return "That address is reserved. Please choose another"
    return None


def slugify(name: str) -> str:
    base = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:30].strip("-")
    if len(base) < 3 or base in RESERVED_SLUGS:
        base = "studio"
    return base


def domain_problem(domain: str) -> str | None:
    d = domain.strip().lower()
    if not _HOST.match(d):
        return "Enter a domain name such as photos.example.com (no https://, no path)"
    if d.replace(".", "").isdigit():
        return "Enter a domain name, not an IP address"
    return None


# ---- content ------------------------------------------------------------------------------------------
class Service(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: Short = Field(min_length=1, max_length=60)
    text: Para = ""
    from_text: Annotated[str, StringConstraints(strip_whitespace=True, max_length=40)] = ""

    @field_validator("title", "text", "from_text")
    @classmethod
    def _tidy(cls, v: str) -> str:
        return clean_line(v, 400)


CAPTION_MAX = 140


class GalleryBlock(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: uuid.UUID
    title: Short = Field(min_length=1, max_length=60)
    text: Para = ""
    photo_ids: list[uuid.UUID] = Field(default_factory=list, max_length=MAX_PHOTOS_PER_GALLERY)
    # 22.7: a line under a photo; it is also what a screen reader reads for that photo. Photo id -> text.
    captions: dict[uuid.UUID, Annotated[str, StringConstraints(strip_whitespace=True, max_length=CAPTION_MAX)]] = Field(default_factory=dict)

    @field_validator("title", "text")
    @classmethod
    def _tidy(cls, v: str) -> str:
        return clean_line(v, 400)

    @field_validator("photo_ids")
    @classmethod
    def _unique(cls, v):
        return list(dict.fromkeys(v))

    @field_validator("captions")
    @classmethod
    def _captions(cls, v):
        return {k: t for k, t in ((k, clean_line(t, CAPTION_MAX)) for k, t in v.items()) if t}

    @model_validator(mode="after")
    def _only_for_photos_here(self):
        self.captions = {k: t for k, t in self.captions.items() if k in set(self.photo_ids)}
        return self


class Testimonial(BaseModel):
    model_config = ConfigDict(extra="forbid")
    quote: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]
    name: Short = Field(min_length=1)
    detail: Short = ""
    # the studio confirms the person agreed to be quoted here; the page cannot be published without it
    permission: bool

    @field_validator("quote", "name", "detail")
    @classmethod
    def _tidy(cls, v: str) -> str:
        return clean_line(v, 500)

    @field_validator("permission")
    @classmethod
    def _must(cls, v: bool) -> bool:
        if not v:
            raise ValueError("Tick that this person agreed to be quoted, or remove the testimonial")
        return v


class Person(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: Short = Field(min_length=1)
    role: Short = ""
    bio: Para = ""

    @field_validator("name", "role", "bio")
    @classmethod
    def _tidy(cls, v: str) -> str:
        return clean_line(v, 400)


class ContactChoices(BaseModel):
    """Which of the studio's own details appear on the page. Nothing is shown unless ticked."""

    model_config = ConfigDict(extra="forbid")
    show_email: bool = False
    show_phone: bool = False
    show_website: bool = False
    location_text: Annotated[str, StringConstraints(strip_whitespace=True, max_length=160)] = ""
    map_url: Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)] | None = None

    @field_validator("location_text")
    @classmethod
    def _loc(cls, v: str) -> str:
        return clean_line(v, 160)

    @field_validator("map_url")
    @classmethod
    def _map(cls, v):
        if not v:
            return None
        u = urlparse(v)
        host = (u.hostname or "").lower()
        if u.scheme != "https" or host not in MAPS_HOSTS or u.username or u.password or u.port:
            raise ValueError("Use an https link from Google Maps, Apple Maps or OpenStreetMap")
        needed = MAPS_HOSTS[host]
        if needed and not u.path.startswith(needed):
            raise ValueError("That looks like a link to something other than a map")
        return v


class Seo(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: Annotated[str, StringConstraints(strip_whitespace=True, max_length=70)] = ""
    description: Annotated[str, StringConstraints(strip_whitespace=True, max_length=160)] = ""
    image_asset_id: uuid.UUID | None = None

    @field_validator("title", "description")
    @classmethod
    def _tidy(cls, v: str) -> str:
        return clean_line(v, 160)


class PortfolioContent(BaseModel):
    """Everything the studio writes and chooses. Unknown keys are refused, not ignored."""

    model_config = ConfigDict(extra="forbid")

    v: Literal[1] = 1
    # the look (the same fixed lists the event galleries use)
    theme: Theme = "classic"
    heading_font: HeadingFont = "theme"
    body_font: BodyFont = "theme"
    accent: str | None = None
    mode: Mode = "theme"
    # the words
    headline: Annotated[str, StringConstraints(strip_whitespace=True, max_length=120)] = ""
    tagline: Annotated[str, StringConstraints(strip_whitespace=True, max_length=160)] = ""
    photographer_name: Short = ""
    bio: Annotated[str, StringConstraints(strip_whitespace=True, max_length=3000)] = ""
    hero_asset_id: uuid.UUID | None = None
    services: list[Service] = Field(default_factory=list, max_length=MAX_SERVICES)
    galleries: list[GalleryBlock] = Field(default_factory=list, max_length=MAX_GALLERIES)
    testimonials: list[Testimonial] = Field(default_factory=list, max_length=MAX_TESTIMONIALS)
    people: list[Person] = Field(default_factory=list, max_length=MAX_PEOPLE)
    contact: ContactChoices = Field(default_factory=ContactChoices)
    social: list[str] = Field(default_factory=list, max_length=len(SOCIAL_KEYS))
    enquiry_title: Short = ""
    enquiry_intro: Para = ""
    # 22.7: stamp the studio's name on the photos shown on the page (never on the originals, which are not shown)
    watermark: bool = False
    seo: Seo = Field(default_factory=Seo)

    @field_validator("headline", "tagline", "photographer_name", "enquiry_title", "enquiry_intro")
    @classmethod
    def _line(cls, v: str) -> str:
        return clean_line(v, 400)

    @field_validator("bio")
    @classmethod
    def _bio(cls, v: str) -> str:
        # paragraphs are kept; control characters are not
        text = v.replace("\r\n", "\n").replace("\r", "\n")
        text = "".join(ch for ch in text if ch == "\n" or (ch >= " " and ch != "\x7f"))
        return re.sub(r"\n{3,}", "\n\n", text).strip()

    @field_validator("accent")
    @classmethod
    def _accent(cls, v):
        if v in (None, ""):
            return None
        if not _HEX.match(v):
            raise ValueError("Use a colour like #7a4b2a")
        return v.lower()

    @field_validator("social")
    @classmethod
    def _social(cls, v):
        for k in v:
            if k not in SOCIAL_KEYS:
                raise ValueError(f"Unsupported social link: {k}")
        return list(dict.fromkeys(v))

    @model_validator(mode="after")
    def _limits(self):
        if len(photo_ids(self)) > MAX_PHOTOS_TOTAL:
            raise ValueError(f"A portfolio can show at most {MAX_PHOTOS_TOTAL} photos")
        ids = [g.id for g in self.galleries]
        if len(ids) != len(set(ids)):
            raise ValueError("Two galleries share an id")
        return self


def photo_ids(content: PortfolioContent) -> list[uuid.UUID]:
    """Every photo the content refers to, once each, in page order."""
    out: list[uuid.UUID] = []
    if content.hero_asset_id:
        out.append(content.hero_asset_id)
    for g in content.galleries:
        out.extend(g.photo_ids)
    if content.seo.image_asset_id:
        out.append(content.seo.image_asset_id)
    return list(dict.fromkeys(out))


def parse(raw: dict | None) -> PortfolioContent | None:
    """Stored content, or None when it does not validate (the public page then answers 404)."""
    if not raw:
        return None
    try:
        return PortfolioContent.model_validate(raw)
    except ValidationError:
        return None


def dump(content: PortfolioContent) -> dict:
    return content.model_dump(mode="json")


def watermark_spec(studio_name: str) -> watermark.Spec:
    """The stamp for a page that asked for one: the studio's name, small, in a corner."""
    return watermark.Spec(text=watermark.validate_text(f"© {studio_name}"), text_position="bottom_right", text_opacity=70)


def publish_problem(content: PortfolioContent, studio_name: str = "") -> str | None:
    if not content.headline:
        return "Give the page a headline before publishing"
    if content.watermark:
        try:
            watermark_spec(studio_name)
        except ValueError as exc:  # a name the stamp cannot draw: refuse, never publish the photos unstamped
            return f"The studio name cannot be stamped on photos: {exc} Change the name or switch the stamp off."
    return None


# ---- which photos may be shown ------------------------------------------------------------------------
def eligible_ids(db: Session, org_id: uuid.UUID, ids: list[uuid.UUID]) -> set[uuid.UUID]:
    """Of these, the photos of this workspace that may be shown publicly right now: ready, not in the
    trash, not removed and not hidden by the photographer."""
    if not ids:
        return set()
    return set(
        db.scalars(
            select(MediaAsset.id).where(
                MediaAsset.org_id == org_id,
                MediaAsset.id.in_(ids),
                MediaAsset.status == "ready",
                MediaAsset.deleted_at.is_(None),
                MediaAsset.hidden_at.is_(None),
                MediaAsset.hidden_by_trash.is_(False),
            )
        )
    )


def missing_photos(db: Session, org_id: uuid.UUID, content: PortfolioContent) -> list[uuid.UUID]:
    """Photos the content names that cannot be shown (hidden, trashed, removed, or not this workspace's)."""
    ids = photo_ids(content)
    ok = eligible_ids(db, org_id, ids)
    return [i for i in ids if i not in ok]


def public_content(db: Session, org_id: uuid.UUID, content: PortfolioContent) -> dict:
    """The content as a visitor gets it: photos that are no longer eligible are dropped, and a gallery
    left with no photo is dropped too."""
    ok = eligible_ids(db, org_id, photo_ids(content))
    out = content.model_copy(deep=True)
    if out.hero_asset_id not in ok:
        out.hero_asset_id = None
    if out.seo.image_asset_id not in ok:
        out.seo.image_asset_id = None
    for g in out.galleries:
        g.photo_ids = [i for i in g.photo_ids if i in ok]
        g.captions = {k: t for k, t in g.captions.items() if k in set(g.photo_ids)}
    out.galleries = [g for g in out.galleries if g.photo_ids]
    return dump(out)


def studio_snapshot(org: Organization, content: PortfolioContent) -> dict:
    """The studio's own details, copied at publish and only those the studio ticked, so editing the
    workspace profile never changes the public page silently."""
    c = content.contact
    social = {k: (org.social_links or {}).get(k) for k in content.social}
    return {
        "name": org.name,
        "has_logo": org.logo_data is not None,
        "brand_color": org.brand_color,
        "email": org.contact_email if c.show_email and org.contact_email else None,
        "phone": org.contact_phone if c.show_phone and org.contact_phone else None,
        "website": org.website if c.show_website and org.website else None,
        "social": {k: v for k, v in social.items() if v},
    }


# ---- the row -------------------------------------------------------------------------------------------
def get_or_create(db: Session, org: Organization) -> Portfolio:
    """The workspace's portfolio row, created on first use with a free address made from its name."""
    row = db.get(Portfolio, org.id)
    if row is not None:
        return row
    base = slugify(org.name)
    for attempt in range(6):
        slug = base if attempt == 0 else f"{base}-{secrets.token_hex(2)}"
        if slug_problem(slug) is not None or db.get(PortfolioOldSlug, slug) is not None:
            continue
        try:
            with db.begin_nested():
                row = Portfolio(org_id=org.id, slug=slug)
                db.add(row)
                db.flush()
            return row
        except IntegrityError:
            existing = db.get(Portfolio, org.id)  # another request made it first
            if existing is not None:
                return existing
    raise RuntimeError("could not find a free portfolio address")


def by_slug(db: Session, slug: str) -> Portfolio | None:
    return db.scalar(select(Portfolio).where(Portfolio.slug == slug.lower()))


# ---- addresses a page used to have (22.7, P21-11) ---------------------------------------------------------
MAX_OLD_SLUGS = 5  # per studio: enough for a few corrections, not a way to hold on to many names


def slug_taken(db: Session, slug: str, org_id: uuid.UUID) -> bool:
    """Used by another studio now, or kept for another studio as its old address."""
    row = by_slug(db, slug)
    if row is not None and row.org_id != org_id:
        return True
    old = db.get(PortfolioOldSlug, slug)
    return old is not None and old.org_id != org_id


def retire_slug(db: Session, org_id: uuid.UUID, old: str, new: str) -> None:
    """The address changed from `old` to `new`: keep `old` pointing at the page, and forget `new` if it was one."""
    taken_back = db.get(PortfolioOldSlug, new)
    if taken_back is not None and taken_back.org_id == org_id:
        db.delete(taken_back)
    if db.get(PortfolioOldSlug, old) is None:
        db.add(PortfolioOldSlug(slug=old, org_id=org_id))
    db.flush()
    keep = db.scalars(
        select(PortfolioOldSlug.slug).where(PortfolioOldSlug.org_id == org_id).order_by(PortfolioOldSlug.retired_at.desc(), PortfolioOldSlug.slug).offset(MAX_OLD_SLUGS)
    ).all()
    for slug in keep:
        db.delete(db.get(PortfolioOldSlug, slug))


def current_slug_of_old(db: Session, slug: str) -> str | None:
    """Where an old address goes now, or None when it is not an old address (or the page has never been published)."""
    old = db.get(PortfolioOldSlug, slug.lower())
    if old is None:
        return None
    row = db.get(Portfolio, old.org_id)
    return row.slug if row is not None and row.live and row.published else None


def live_by_slug(db: Session, slug: str) -> tuple[Portfolio, Organization, dict, PortfolioContent] | None:
    """A published, live portfolio with its stored snapshot, or None (unknown, never published,
    unpublished and unreadable snapshots all look the same to a visitor)."""
    row = by_slug(db, slug)
    if row is None or not row.live or not row.published:
        return None
    content = parse(row.published.get("content"))
    org = db.get(Organization, row.org_id)
    if content is None or org is None or org.suspended_at is not None or workspace_closed(db, row.org_id):
        return None  # a suspended workspace's page is offline (Phase 22); nothing is deleted
    return row, org, row.published.get("studio") or {}, content
