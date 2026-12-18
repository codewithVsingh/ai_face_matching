"""22.7 (P21-1): the portfolio page as HTML a crawler or a link preview can read.

The portal is a React app, so a crawler that does not run script sees only the app's generic page. In
production the proxy sends `/p/<address>` here; we take the portal's own built `index.html`, write this
page's title, description, share picture, canonical address, robots choice and structured data into the
head, and put the text of the page (headline, tagline, about, services) inside the root element, where the
app replaces it on load. Everything written comes from the studio's *published* snapshot and is escaped.
No page is created for an unpublished address: that is a 404 with the plain app page and `noindex`."""

from __future__ import annotations

import json
import re
from html import escape
from pathlib import Path

from app.config import get_settings
from app.portfolio import PortfolioContent

_cache: dict[str, tuple[float, str]] = {}
_HEAD_TAGS = (
    re.compile(r"<title>.*?</title>\s*", re.DOTALL),
    re.compile(r'<meta\s+name="robots"[^>]*>\s*'),
    re.compile(r'<meta\s+name="description"[^>]*>\s*'),
)


def template() -> str | None:
    """The built portal page, read again when the file changes (a new release), or None when not set up."""
    raw = get_settings().portal_index_path
    if not raw:
        return None
    path = Path(raw)
    try:
        mtime = path.stat().st_mtime
    except OSError:
        return None
    hit = _cache.get(raw)
    if hit is None or hit[0] != mtime:
        _cache[raw] = (mtime, path.read_text(encoding="utf-8"))
    return _cache[raw][1]


def _meta(content: PortfolioContent, studio_name: str, studio: dict, slug: str, origin: str, indexable: bool, path: str | None = None) -> dict:
    c = content
    title = c.seo.title or " | ".join(x for x in (c.headline, studio_name) if x) or studio_name
    first_line = c.bio.split("\n", 1)[0][:160]
    description = c.seo.description or c.tagline or first_line or f"{studio_name}: photography portfolio"
    canonical = f"{origin}{path}" if path is not None else f"{origin}/p/{slug}"
    image_id = c.seo.image_asset_id or c.hero_asset_id
    image = f"{origin}/api/portfolio/{slug}/photo/{image_id}?size=preview" if image_id else None
    same_as = [u for k, u in (studio.get("social") or {}).items() if k in c.social]
    ld: dict = {"@context": "https://schema.org", "@type": "ProfessionalService", "name": studio_name, "description": description, "url": canonical}
    if image:
        ld["image"] = image
    if studio.get("email"):
        ld["email"] = studio["email"]
    if studio.get("phone"):
        ld["telephone"] = studio["phone"]
    if c.contact.location_text:
        ld["address"] = c.contact.location_text
    if same_as:
        ld["sameAs"] = same_as
    return {"title": title, "description": description, "canonical": canonical, "image": image, "robots": "index, follow" if indexable else "noindex, nofollow", "ld": ld}


def _body(content: PortfolioContent, studio_name: str) -> str:
    out = [f"<header><p>{escape(studio_name)}</p>"]
    if content.headline:
        out.append(f"<h1>{escape(content.headline)}</h1>")
    if content.tagline:
        out.append(f"<p>{escape(content.tagline)}</p>")
    out.append("</header>")
    if content.bio:
        out.append("<section><h2>About</h2>" + "".join(f"<p>{escape(p)}</p>" for p in content.bio.split("\n\n") if p.strip()) + "</section>")
    if content.services:
        items = "".join(f"<li><strong>{escape(s.title)}</strong>{' - ' + escape(s.text) if s.text else ''}</li>" for s in content.services)
        out.append(f"<section><h2>Services</h2><ul>{items}</ul></section>")
    return "<main>" + "".join(out) + "</main>"


def render(html: str, *, content: PortfolioContent, studio_name: str, studio: dict, slug: str, origin: str, indexable: bool, path: str | None = None) -> str:
    m = _meta(content, studio_name, studio, slug, origin, indexable, path)
    for pat in _HEAD_TAGS:
        html = pat.sub("", html, count=1)
    ld = json.dumps(m["ld"], ensure_ascii=False).replace("<", "\\u003c")  # no `</script>` can end the block early
    tags = [
        f"<title>{escape(m['title'])}</title>",
        f'<meta name="robots" content="{m["robots"]}" />',
        f'<meta name="description" content="{escape(m["description"], quote=True)}" />',
        f'<link rel="canonical" href="{escape(m["canonical"], quote=True)}" />',
        f'<meta property="og:title" content="{escape(m["title"], quote=True)}" />',
        f'<meta property="og:description" content="{escape(m["description"], quote=True)}" />',
        '<meta property="og:type" content="website" />',
        f'<meta property="og:url" content="{escape(m["canonical"], quote=True)}" />',
    ]
    if m["image"]:
        tags.append(f'<meta property="og:image" content="{escape(m["image"], quote=True)}" />')
    tags.append(f'<meta name="twitter:card" content="{"summary_large_image" if m["image"] else "summary"}" />')
    tags.append(f'<script type="application/ld+json">{ld}</script>')
    html = html.replace("</head>", "    " + "\n    ".join(tags) + "\n  </head>", 1)
    return html.replace('<div id="root"></div>', f'<div id="root">{_body(content, studio_name)}</div>', 1)


def plain(html: str) -> str:
    """The app's own page, for an address that is not published: the app shows its "not available" notice."""
    return html
