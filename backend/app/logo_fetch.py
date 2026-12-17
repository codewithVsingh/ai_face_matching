"""Fetch a sponsor's logo safely from their own website.

Security controls:
- Only https:// on the default port. Every address a name resolves to must be globally routable, on
  the first request and on every redirect, and the connection is made to the address that was checked
  (so a name cannot resolve to something else between the check and the request).
- Downloads are streamed and dropped as soon as they pass the size limit; one fetch has a time limit.
- Only the sponsor's own site is contacted (and hosts its pages point to): no third-party icon service.
- Every downloaded image is verified and re-encoded as a 256px clean PNG via `logos.process_logo`.
"""

from __future__ import annotations

import io
import ipaddress
import json
import re
import socket
import time
from html.parser import HTMLParser
from urllib.parse import urljoin, urlsplit

import httpx
from PIL import Image

from app import logos
from app.config import get_settings

_HEADERS = {
    "User-Agent": "EventLensLogoFetcher/1.0",
    "Accept": "text/html,application/xhtml+xml,image/png,image/jpeg,image/webp,image/x-icon,*/*;q=0.8",
}
_HTML_LIMIT = 512 * 1024  # inspect up to 512 KB of page markup
_TOTAL_SECONDS = 20.0  # for the whole fetch, however slowly a server answers


class LogoFetchError(ValueError):
    """Raised when no usable public logo could be retrieved."""


def _public_address(url: str) -> str | None:
    """The address to connect to for `url`, or None unless all of its addresses are public."""
    try:
        parts = urlsplit(url)
        port = parts.port
    except ValueError:
        return None
    if parts.scheme != "https" or not parts.hostname or parts.username or parts.password:
        return None
    if port not in (None, 443):
        return None
    try:
        infos = socket.getaddrinfo(parts.hostname, None, type=socket.SOCK_STREAM)
    except (OSError, UnicodeError):
        return None
    found: list[str] = []
    for info in infos:
        addr = info[4][0].split("%")[0]
        try:
            ip = ipaddress.ip_address(addr)
        except ValueError:
            return None
        ip = getattr(ip, "ipv4_mapped", None) or ip
        # is_global also refuses carrier-grade NAT (100.64/10), which is not "private"
        if not ip.is_global or ip.is_multicast or ip.is_reserved:
            return None
        found.append(addr)
    return found[0] if found else None


def _is_public_url(url: str) -> bool:
    return _public_address(url) is not None


def _safe_get(
    client: httpx.Client,
    url: str,
    *,
    max_bytes: int,
    deadline: float,
    truncate: bool = False,
    check_public: bool = True,
) -> tuple[str, bytes, str] | None:
    """Fetch `url` following up to 3 HTTPS redirects, checking and pinning each hop's address.
    A body over `max_bytes` is refused, or cut there when `truncate` is set."""
    current = url
    for _ in range(4):
        if time.monotonic() > deadline:
            return None
        target = httpx.URL(current)
        headers = dict(_HEADERS)
        extensions: dict[str, str] = {}
        if check_public:
            address = _public_address(current)
            if address is None:
                return None
            headers["Host"] = target.netloc.decode("ascii")
            extensions["sni_hostname"] = target.raw_host.decode("ascii")
            target = target.copy_with(host=address)
        try:
            with client.stream(
                "GET", target, headers=headers, extensions=extensions, follow_redirects=False
            ) as r:
                if 300 <= r.status_code < 400 and "location" in r.headers:
                    current = urljoin(current, r.headers["location"].strip())
                    continue
                if r.status_code != 200:
                    return None
                body = bytearray()
                for chunk in r.iter_bytes():
                    body += chunk
                    if len(body) > max_bytes or time.monotonic() > deadline:
                        if truncate:
                            break
                        return None
                ctype = (r.headers.get("content-type") or "").split(";")[0].strip().lower()
                return current, bytes(body[:max_bytes]), ctype
        except (httpx.HTTPError, httpx.InvalidURL):
            return None
    return None


def _size_hint(raw: str) -> int:
    m = re.search(r"(\d+)\s*x\s*\d+", raw or "", re.IGNORECASE)
    return int(m.group(1)) if m else 0


class _MetaLogoParser(HTMLParser):
    def __init__(self, base_url: str) -> None:
        super().__init__()
        self.base_url = base_url
        self.apple: list[tuple[int, str]] = []
        self.icons: list[tuple[int, str]] = []
        self.meta: list[tuple[int, str]] = []
        self.ld_json: list[str] = []
        self._in_ld = False
        self._ld_buf: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        t = tag.lower()
        d = {k.lower(): (v or "") for k, v in attrs}
        if t == "link":
            href = d.get("href", "").strip()
            if not href or href.startswith("data:"):
                return
            rels = {r.lower() for r in d.get("rel", "").split()}
            full = urljoin(self.base_url, href)
            sz = _size_hint(d.get("sizes", ""))
            if "apple-touch-icon" in rels or "apple-touch-icon-precomposed" in rels:
                self.apple.append((sz or 180, full))
            elif "icon" in rels or ("shortcut" in rels and "icon" in d.get("rel", "").lower()):
                bonus = 500 if ".png" in href.lower() or ".webp" in href.lower() else 0
                self.icons.append((sz + bonus, full))
        elif t == "meta":
            key = (d.get("property") or d.get("name") or "").lower().strip()
            content = d.get("content", "").strip()
            if not content or content.startswith("data:"):
                return
            full = urljoin(self.base_url, content)
            if key == "og:logo":
                self.meta.append((300, full))
            elif key in ("og:image", "og:image:secure_url"):
                self.meta.append((200, full))
            elif key in ("twitter:image", "twitter:image:src"):
                self.meta.append((100, full))
        elif t == "script" and d.get("type", "").lower() == "application/ld+json":
            self._in_ld = True
            self._ld_buf = []

    def handle_data(self, data: str) -> None:
        if self._in_ld:
            self._ld_buf.append(data)

    def handle_endtag(self, tag: str) -> None:
        if tag.lower() == "script" and self._in_ld:
            self._in_ld = False
            self.ld_json.append("".join(self._ld_buf))

    def candidates(self) -> list[str]:
        ld_urls: list[str] = []
        for raw in self.ld_json:
            try:
                parsed = json.loads(raw)
            except ValueError:
                continue
            stack = [parsed]
            while stack:
                node = stack.pop()
                if isinstance(node, list):
                    stack.extend(node)
                elif isinstance(node, dict):
                    logo = node.get("logo")
                    if isinstance(logo, str) and logo.strip():
                        ld_urls.append(urljoin(self.base_url, logo.strip()))
                    elif isinstance(logo, dict) and isinstance(logo.get("url"), str):
                        ld_urls.append(urljoin(self.base_url, logo["url"].strip()))
                    stack.extend(v for v in node.values() if isinstance(v, (dict, list)))
        ordered: list[str] = []
        for _, u in sorted(self.apple, key=lambda x: -x[0]):
            ordered.append(u)
        ordered.extend(ld_urls)
        for _, u in sorted(self.icons, key=lambda x: -x[0]):
            ordered.append(u)
        for _, u in sorted(self.meta, key=lambda x: -x[0]):
            ordered.append(u)
        return list(dict.fromkeys(ordered))


def _decode_candidate(raw: bytes) -> tuple[bytes, int] | None:
    try:
        with Image.open(io.BytesIO(raw)) as im:
            edge = min(im.width, im.height)
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError):
        return None
    try:
        png = logos.process_logo(raw, allow_ico=True)
    except logos.BadLogo:
        return None
    return png, edge


def fetch_logo_from_url(
    website_url: str,
    *,
    transport: httpx.BaseTransport | None = None,
    check_public: bool = True,
) -> tuple[bytes, str]:
    """Return `(png_bytes, source_url)` for `website_url` or raise `LogoFetchError`."""
    website_url = website_url.strip()
    parts = urlsplit(website_url)
    if parts.scheme != "https" or not parts.hostname:
        raise LogoFetchError("Sponsor web address must start with https://.")
    root = f"https://{parts.netloc}"
    max_bytes = get_settings().logo_max_bytes
    deadline = time.monotonic() + _TOTAL_SECONDS

    candidates: list[str] = []
    with httpx.Client(
        timeout=httpx.Timeout(connect=4.0, read=6.0, write=4.0, pool=4.0),
        transport=transport,
        trust_env=False,  # a proxy from the environment would undo the pinned address
    ) as client:
        page = _safe_get(
            client, website_url, max_bytes=_HTML_LIMIT, deadline=deadline, truncate=True,
            check_public=check_public,
        )
        if page is not None:
            final_url, html_bytes, ctype = page
            if not ctype or "html" in ctype or "xml" in ctype:
                parser = _MetaLogoParser(final_url)
                parser.feed(html_bytes.decode("utf-8", errors="ignore"))
                candidates.extend(parser.candidates())

        candidates.extend(
            [
                f"{root}/apple-touch-icon.png",
                f"{root}/apple-touch-icon-precomposed.png",
                f"{root}/favicon.png",
                f"{root}/favicon.ico",
            ]
        )
        candidates = list(dict.fromkeys(candidates))

        fallback_small: tuple[bytes, str] | None = None
        for cand in candidates:
            if not cand.startswith("https://"):
                continue
            res = _safe_get(
                client, cand, max_bytes=max_bytes, deadline=deadline, check_public=check_public
            )
            if res is None:
                continue
            resolved_url, img_bytes, _ = res
            decoded = _decode_candidate(img_bytes)
            if decoded is None:
                continue
            png, edge = decoded
            if edge >= 32:
                return png, resolved_url
            if fallback_small is None:
                fallback_small = (png, resolved_url)
        if fallback_small is not None:
            return fallback_small
    raise LogoFetchError(
        "Could not find a PNG, JPEG, or WebP logo at that address. Please upload the logo file manually."
    )
