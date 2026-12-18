"""Phase 21: the photographer portfolio.

The studio's side (`/api/workspaces/{org}/portfolio`, needs `portfolio.manage`: the owner, or a member the
owner granted it to; event-scoped roles can never hold it) builds the page as a draft, chooses the
photos that may be shown, and publishes or unpublishes it. The public side (`/api/portfolio/{slug}`) is
what a visitor gets: no login, no cookie, nothing about faces, guests or other photos of an event.

A visitor sees only the published snapshot, only while it is live, and only the chosen photos that are
still allowed to be shown (ready, not in the trash, not hidden); that is decided again on every request.
Unknown, never-published and unpublished pages all answer the same 404."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Literal
from xml.sax.saxutils import escape

from fastapi import APIRouter, HTTPException, Query, Request, Response, status
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app import own_domain, watermark
from app import portfolio as rules
from app import portfolio_shell as shell
from app.api.assets import file_response
from app.api.crm_public import EVENT_TYPES, EnquiryIn
from app.api.guest import Storage
from app.audit import audit
from app.config import get_settings
from app.crm import intake
from app.crm.common import gate, settings_of
from app.deps import CurrentUser, DbSession
from app.models import Organization, Portfolio, StorageObject
from app.ratelimit import client_ip, enforce
from app.storage.registry import resolve_obj

router = APIRouter(prefix="/api/workspaces/{org_id}/portfolio", tags=["portfolio"])
public_router = APIRouter(prefix="/api/portfolio", tags=["portfolio"])
pages_router = APIRouter(tags=["portfolio"])  # `/p/<address>`: the HTML for crawlers (production proxy only)

PERM = "portfolio.manage"
_NOT_FOUND = "Portfolio not found"


def _nf() -> HTTPException:
    return HTTPException(status.HTTP_404_NOT_FOUND, _NOT_FOUND)


# =========================================================================================
# the studio's side
# =========================================================================================
class AuthorizationOut(BaseModel):
    version: str
    text: str
    last_confirmed_at: datetime | None
    last_photo_count: int | None


class DomainOut(BaseModel):
    name: str
    state: Literal["not_set_up", "plan", "waiting", "live"]
    note: str
    target: str | None = None  # where the DNS record must point (shown only while it is needed)


class ProfileOut(BaseModel):
    """What the workspace profile holds, so the editor can show what each tick would reveal."""

    name: str
    email: str | None
    phone: str | None
    website: str | None
    social: dict[str, str]
    has_logo: bool


class PortfolioOut(BaseModel):
    slug: str
    public_path: str
    status: Literal["draft", "published", "changes", "unpublished"]
    live: bool
    version: int
    indexable: bool
    enquiry_enabled: bool
    draft: dict
    published_content: dict | None
    published_at: datetime | None
    draft_updated_at: datetime | None
    missing_photos: list[uuid.UUID]
    authorization: AuthorizationOut
    custom_domain: DomainOut | None
    profile: ProfileOut


def _status(p: Portfolio) -> str:
    if p.live:
        same = (p.published or {}).get("content") == (p.draft or rules.dump(rules.PortfolioContent()))
        return "published" if same else "changes"
    return "unpublished" if p.published else "draft"


def _domain_out(db, org: Organization, domain: str | None) -> DomainOut | None:
    if not domain:
        return None
    state = own_domain.state_of(db, org, domain)
    return DomainOut(
        name=domain,
        state=state,
        note=own_domain.note_for(state, domain),
        target=own_domain.target() or None if state == "waiting" else None,
    )


def _out(db, org: Organization, p: Portfolio) -> PortfolioOut:
    draft = rules.parse(p.draft) or rules.PortfolioContent()
    return PortfolioOut(
        slug=p.slug,
        public_path=f"/p/{p.slug}",
        status=_status(p),
        live=p.live,
        version=p.version,
        indexable=p.indexable,
        enquiry_enabled=p.enquiry_enabled,
        draft=rules.dump(draft),
        published_content=(p.published or {}).get("content"),
        published_at=p.published_at,
        draft_updated_at=p.draft_updated_at,
        missing_photos=rules.missing_photos(db, org.id, draft),
        authorization=AuthorizationOut(
            version=rules.AUTHORIZATION_VERSION,
            text=rules.AUTHORIZATION_TEXT,
            last_confirmed_at=p.authorized_at,
            last_photo_count=p.authorized_photo_count,
        ),
        custom_domain=_domain_out(db, org, p.custom_domain),
        profile=ProfileOut(
            name=org.name,
            email=org.contact_email or None,
            phone=org.contact_phone or None,
            website=org.website or None,
            social=dict(org.social_links or {}),
            has_logo=org.logo_data is not None,
        ),
    )


def _load(db, user: CurrentUser, org_id: uuid.UUID, *, lock: bool = False) -> tuple[Organization, Portfolio]:
    gate(db, user, org_id, PERM)
    enforce(db, "portfolio.edit", str(user.id))
    org = db.get(Organization, org_id)
    if org is None:
        raise _nf()
    p = rules.get_or_create(db, org)
    if lock:
        db.refresh(p, with_for_update=True)
    return org, p


def _log(db, user, org_id, action: str, **meta) -> None:
    """Audit with ids and counts only: never the text, a name, an address or a domain."""
    audit(db, action, org_id=org_id, actor=user.id, object_type="portfolio", object_id=org_id, **meta)


@router.get("", response_model=PortfolioOut)
def get_portfolio(org_id: uuid.UUID, user: CurrentUser, db: DbSession) -> PortfolioOut:
    org, p = _load(db, user, org_id)
    db.commit()
    return _out(db, org, p)


@router.put("/draft", response_model=PortfolioOut)
def save_draft(org_id: uuid.UUID, body: rules.PortfolioContent, user: CurrentUser, db: DbSession) -> PortfolioOut:
    org, p = _load(db, user, org_id, lock=True)
    ids = rules.photo_ids(body)
    ok = rules.eligible_ids(db, org.id, ids)
    bad = [i for i in ids if i not in ok]
    if bad:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            f"{len(bad)} photo(s) cannot be shown publicly (hidden, in the trash, still processing, or "
            "not in this workspace). Remove or replace them.",
        )
    p.draft = rules.dump(body)
    p.draft_updated_at, p.draft_updated_by = datetime.now(UTC), user.id
    _log(db, user, org.id, "portfolio.draft_saved", photos=len(ids), galleries=len(body.galleries))
    db.commit()
    return _out(db, org, p)


class SettingsIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    slug: str | None = Field(default=None, max_length=60)
    indexable: bool | None = None
    enquiry_enabled: bool | None = None
    custom_domain: str | None = Field(default=None, max_length=253)  # "" clears it


@router.patch("/settings", response_model=PortfolioOut)
def change_settings(org_id: uuid.UUID, body: SettingsIn, user: CurrentUser, db: DbSession) -> PortfolioOut:
    org, p = _load(db, user, org_id, lock=True)
    changed: list[str] = []
    if body.slug is not None and body.slug.strip().lower() != p.slug:
        slug = body.slug.strip().lower()
        if (problem := rules.slug_problem(slug)) is not None:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, problem)
        if rules.slug_taken(db, slug, org.id):
            raise HTTPException(status.HTTP_409_CONFLICT, "That address is taken. Please choose another")
        rules.retire_slug(db, org.id, p.slug, slug)
        p.slug = slug
        changed.append("slug")
    if body.indexable is not None and body.indexable != p.indexable:
        p.indexable = body.indexable
        changed.append("indexable")
    if body.enquiry_enabled is not None and body.enquiry_enabled != p.enquiry_enabled:
        p.enquiry_enabled = body.enquiry_enabled
        changed.append("enquiry_enabled")
    if body.custom_domain is not None:
        domain = body.custom_domain.strip().lower()
        if domain and (problem := rules.domain_problem(domain)) is not None:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, problem)
        new = domain or None
        if new != p.custom_domain:
            p.custom_domain = new
            changed.append("custom_domain")
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status.HTTP_409_CONFLICT, "That address or domain cannot be used. Please choose another"
        ) from None
    if changed:
        _log(db, user, org.id, "portfolio.settings_changed", changed=changed)
    db.commit()
    return _out(db, org, p)


class SlugCheck(BaseModel):
    slug: str
    available: bool
    problem: str | None


@router.get("/slug-check", response_model=SlugCheck)
def slug_check(org_id: uuid.UUID, user: CurrentUser, db: DbSession, slug: str = Query(max_length=60)) -> SlugCheck:
    _org, p = _load(db, user, org_id)
    slug = slug.strip().lower()
    problem = rules.slug_problem(slug)
    if problem is None and slug != p.slug and rules.slug_taken(db, slug, p.org_id):
        problem = "That address is taken. Please choose another"
    return SlugCheck(slug=slug, available=problem is None, problem=problem)


class PublishIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    confirm: bool
    version: str


@router.post("/publish", response_model=PortfolioOut)
def publish(org_id: uuid.UUID, body: PublishIn, user: CurrentUser, db: DbSession) -> PortfolioOut:
    org, p = _load(db, user, org_id, lock=True)
    content = rules.parse(p.draft)
    if content is None:
        raise HTTPException(status.HTTP_409_CONFLICT, "Save the portfolio first")
    if not body.confirm:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "Tick the box to confirm you may show these photos publicly",
        )
    if body.version != rules.AUTHORIZATION_VERSION:
        raise HTTPException(
            status.HTTP_409_CONFLICT, "The wording changed; please reload the page and confirm again"
        )
    if (problem := rules.publish_problem(content, org.name)) is not None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, problem)
    if (missing := rules.missing_photos(db, org.id, content)):
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            f"{len(missing)} photo(s) can no longer be shown (hidden, in the trash or removed). Remove them first.",
        )
    n = len(rules.photo_ids(content))
    now = datetime.now(UTC)
    p.published = {"content": rules.dump(content), "studio": rules.studio_snapshot(org, content)}
    p.live = True
    p.version += 1
    p.published_at, p.published_by = now, user.id
    p.authorization_version, p.authorized_at = rules.AUTHORIZATION_VERSION, now
    p.authorized_by, p.authorized_photo_count = user.id, n
    _log(db, user, org.id, "portfolio.published", version=p.version, photos=n, authorization=p.authorization_version)
    db.commit()
    return _out(db, org, p)


@router.post("/unpublish", response_model=PortfolioOut)
def unpublish(org_id: uuid.UUID, user: CurrentUser, db: DbSession) -> PortfolioOut:
    org, p = _load(db, user, org_id, lock=True)
    if not p.live:
        raise HTTPException(status.HTTP_409_CONFLICT, "The portfolio is not published")
    p.live = False
    _log(db, user, org.id, "portfolio.unpublished")
    db.commit()
    return _out(db, org, p)


@router.get("/photo/{asset_id}")
def staff_photo(
    org_id: uuid.UUID,
    asset_id: uuid.UUID,
    user: CurrentUser,
    db: DbSession,
    storage: Storage,
    size: Literal["thumb", "preview"] = "thumb",
) -> Response:
    """The same web-size copy a visitor would get, for the editor's preview. Only photos that may be
    shown; never an original."""
    org, _ = _load(db, user, org_id)
    if asset_id not in rules.eligible_ids(db, org.id, [asset_id]):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Photo not found")
    obj = db.scalar(select(StorageObject).where(StorageObject.asset_id == asset_id, StorageObject.kind == size))
    if obj is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Photo not found")
    return file_response(storage, obj, {"Cache-Control": "private, max-age=60"})


# =========================================================================================
# what a visitor gets
# =========================================================================================
class PublicStudio(BaseModel):
    name: str
    has_logo: bool
    brand_color: str | None
    email: str | None
    phone: str | None
    website: str | None
    social: dict[str, str]


class PublicEnquiry(BaseModel):
    enabled: bool
    notice: str
    notice_version: int
    interests: list[str]


class PublicPortfolio(BaseModel):
    slug: str
    version: int
    indexable: bool
    studio: PublicStudio
    content: dict
    enquiry: PublicEnquiry


def platform_origin(request: Request) -> str:
    """The address crawlers must see for platform pages. Behind the production proxy the request arrives
    over plain http on an internal host name, so the configured public address is used (P21-9)."""
    s = get_settings()
    if s.env != "dev" and s.public_url:
        return s.public_url.rstrip("/")
    return str(request.base_url).rstrip("/")


def _headers(p: Portfolio, cache: str = "public, max-age=60") -> dict[str, str]:
    h = {"Cache-Control": cache}
    if not p.indexable:
        h["X-Robots-Tag"] = "noindex, nofollow"
    return h


@public_router.get("/sitemap.xml")
def sitemap(request: Request, db: DbSession) -> Response:
    """Every published page whose studio chose to be listed, and no other. The address is built from the
    host the request came to."""
    enforce(db, "portfolio.sitemap", client_ip(request))
    base = platform_origin(request)
    rows = db.scalars(
        select(Portfolio)
        .join(Organization, Organization.id == Portfolio.org_id)
        .where(
            Portfolio.live.is_(True),
            Portfolio.indexable.is_(True),
            Organization.suspended_at.is_(None),
            Organization.deletion_due_at.is_(None),
            Organization.deleted_at.is_(None),
        )
        .order_by(Portfolio.slug)
    ).all()
    urls = "".join(
        f"<url><loc>{escape(base)}/p/{escape(r.slug)}</loc>"
        + (f"<lastmod>{r.published_at.date().isoformat()}</lastmod>" if r.published_at else "")
        + "</url>"
        for r in rows
    )
    body = f'<?xml version="1.0" encoding="UTF-8"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{urls}</urlset>'
    return Response(body, media_type="application/xml", headers={"Cache-Control": "public, max-age=300"})


@public_router.get("/{slug}", response_model=PublicPortfolio)
def public_page(slug: str, request: Request, response: Response, db: DbSession) -> PublicPortfolio:
    enforce(db, "portfolio.view", client_ip(request))
    found = rules.live_by_slug(db, slug)
    if found is None:
        moved = rules.current_slug_of_old(db, slug)
        if moved is not None:  # an address the studio changed: send the visitor to the new one
            return RedirectResponse(f"/api/portfolio/{moved}", status_code=status.HTTP_301_MOVED_PERMANENTLY)  # type: ignore[return-value]
        raise _nf()
    p, org, studio, content = found
    s = settings_of(db, org.id)
    services = [x.title for x in content.services]
    db.commit()
    response.headers.update(_headers(p))
    return PublicPortfolio(
        slug=p.slug,
        version=p.version,
        indexable=p.indexable,
        studio=PublicStudio(
            name=org.name,  # the name is live; every other detail is the snapshot taken at publish
            has_logo=org.logo_data is not None,
            brand_color=studio.get("brand_color"),
            email=studio.get("email"),
            phone=studio.get("phone"),
            website=studio.get("website"),
            social=studio.get("social") or {},
        ),
        content=rules.public_content(db, org.id, content),
        enquiry=PublicEnquiry(
            enabled=p.enquiry_enabled,
            notice=intake.effective_notice(s, org.name),
            notice_version=s.enquiry_notice_version,
            interests=[*services, "Other"] if services else EVENT_TYPES,
        ),
    )


@pages_router.get("/p/{slug}", include_in_schema=False)
def public_html(slug: str, request: Request, db: DbSession) -> Response:
    """The portfolio page as HTML with its own tags and text, for crawlers and link previews. The proxy
    sends `/p/*` here in production; see `app/portfolio_shell.py`."""
    enforce(db, "portfolio.view", client_ip(request))
    html = shell.template()
    if html is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not available here")
    found = rules.live_by_slug(db, slug)
    if found is None:
        moved = rules.current_slug_of_old(db, slug)
        if moved is not None:
            return RedirectResponse(f"/p/{moved}", status_code=status.HTTP_301_MOVED_PERMANENTLY)
        # the app's own page (it shows "not available"); never indexed
        return Response(html, status_code=404, media_type="text/html; charset=utf-8", headers={"X-Robots-Tag": "noindex, nofollow", "Cache-Control": "no-store"})
    p, org, studio, content = found
    db.commit()
    page = shell.render(html, content=content, studio_name=org.name, studio=studio, slug=p.slug, origin=platform_origin(request), indexable=p.indexable)
    return Response(page, media_type="text/html; charset=utf-8", headers=_headers(p, "public, max-age=60"))


def _host(request: Request) -> str:
    return (request.headers.get("host") or "").split(":")[0].strip().lower()


@pages_router.get("/_own", include_in_schema=False)
def own_domain_page(request: Request, db: DbSession) -> Response:
    """The page at the root of a studio's own domain (the proxy rewrites `/` to here on such hosts). The same
    HTML as `/p/<address>`, with the domain itself as the canonical address and a marker the app reads to
    show the portfolio instead of the home page."""
    enforce(db, "portfolio.view", client_ip(request))
    html = shell.template()
    host = _host(request)
    found = own_domain.serving(db, host, check_dns=False) if html is not None else None
    if html is None or found is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not available here")
    p, org = found
    live = rules.live_by_slug(db, p.slug)
    if live is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not available here")
    _p, _org, studio, content = live
    db.commit()
    page = shell.render(
        html, content=content, studio_name=org.name, studio=studio, slug=p.slug,
        origin=f"https://{host}", indexable=p.indexable, path="/",
    )
    page = page.replace("</head>", f'    <meta name="afm-portfolio" content="{escape(p.slug, {chr(34): "&quot;"})}" />\n  </head>', 1)
    return Response(page, media_type="text/html; charset=utf-8", headers=_headers(p, "public, max-age=60"))


internal_router = APIRouter(tags=["internal"])


@internal_router.get("/internal/domain-ok", include_in_schema=False)
def domain_ok(domain: str, k: str, db: DbSession) -> Response:
    """The web server asks this before it requests a certificate for a host name it has never seen. 200 only
    for a recorded, published, entitled domain that already points here. Not forwarded to the outside."""
    import hmac

    token = get_settings().internal_token
    if not token or not hmac.compare_digest(k.encode(), token.encode()):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not found")
    if own_domain.serving(db, domain, check_dns=True) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not found")
    return Response("ok", media_type="text/plain")


@public_router.get("/{slug}/photo/{asset_id}")
def public_photo(
    slug: str,
    asset_id: uuid.UUID,
    request: Request,
    db: DbSession,
    storage: Storage,
    size: Literal["thumb", "preview"] = "preview",
) -> Response:
    """Web-size copy of ONE chosen photo that may still be shown. Never an original, never any other
    photo of the event, and 404 the moment the photo is hidden, trashed or removed."""
    enforce(db, "portfolio.file", client_ip(request))
    found = rules.live_by_slug(db, slug)
    if found is None:
        raise _nf()
    p, org, _studio, content = found
    if asset_id not in rules.photo_ids(content) or asset_id not in rules.eligible_ids(db, org.id, [asset_id]):
        raise _nf()
    obj = db.scalar(select(StorageObject).where(StorageObject.asset_id == asset_id, StorageObject.kind == size))
    if obj is None:
        raise _nf()
    if content.watermark:  # the page asked for the studio's stamp: every photo shown on it carries it
        try:
            spec = rules.watermark_spec(org.name)
            store = resolve_obj(storage, obj)
            data = watermark.watermarked(obj.sha256, lambda: store.read_bytes(obj.key), spec)
        except (ValueError, OSError):
            raise _nf() from None  # fail closed: never show the photo unstamped when a stamp was asked for
        return Response(data, media_type="image/jpeg", headers=_headers(p, "public, max-age=300"))
    return file_response(storage, obj, _headers(p, "public, max-age=300"))


@public_router.get("/{slug}/logo")
def public_logo(slug: str, request: Request, db: DbSession) -> Response:
    enforce(db, "portfolio.file", client_ip(request))
    found = rules.live_by_slug(db, slug)
    if found is None or found[1].logo_data is None:
        raise _nf()
    p, org, _s, _c = found
    return Response(
        org.logo_data,
        media_type=org.logo_content_type or "image/png",
        headers=_headers(p, "public, max-age=300"),
    )


class EnquiryOk(BaseModel):
    ok: bool = True


@public_router.post("/{slug}/enquiry", response_model=EnquiryOk, status_code=status.HTTP_201_CREATED)
def send_enquiry(slug: str, body: EnquiryIn, request: Request, response: Response, db: DbSession) -> EnquiryOk:
    """Becomes a CRM lead with the source "portfolio", exactly like the studio's own enquiry form: the
    same consent tick, notice wording and version, audit row and notification. Always the same answer
    whatever the address; a bot's hidden field gets the same answer and nothing is stored."""
    enforce(db, "portfolio.enquiry", client_ip(request))
    found = rules.live_by_slug(db, slug)
    if found is None or not found[0].enquiry_enabled:
        raise _nf()
    org = found[1]
    enforce(db, "portfolio.enquiry_page", str(org.id))
    enforce(db, "portfolio.enquiry_address", str(body.email).lower())
    response.headers.update({"Cache-Control": "no-store", "X-Robots-Tag": "noindex, nofollow"})
    if body.website.strip():
        return EnquiryOk()
    if not body.consent:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Please tick the box to send your enquiry")
    s = settings_of(db, org.id)
    if body.notice_version != s.enquiry_notice_version:
        raise HTTPException(status.HTTP_409_CONFLICT, "The wording changed; please reload the page and try again")
    lead = intake.create_enquiry_lead(db, org, s, body, "portfolio")
    lead.source_detail = "Portfolio page"
    db.commit()
    return EnquiryOk()
