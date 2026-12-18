"""Browser-facing protections applied to every API response (Phase 7).

* CSRF: the cookies are SameSite=Lax; on top of that every state-changing request must come from
  an allowed origin. A browser always sends `Origin` (or `Referer`) on a cross-site POST, so a
  request whose origin is present and not allowed is refused. Requests that carry neither header
  and no `Sec-Fetch-Site: cross-site` hint are not browsers (scripts, tests) and cannot be forged
  from another site, so they are allowed - their only credential would be the cookie they
  would have to steal first.
* Request-body limits: enforced on `Content-Length` AND while streaming, so a missing or lying
  header cannot push gigabytes into memory or onto the disk. Only the upload routes may be large.
* Security headers on every response, no-store on every API response that did not choose its own
  cache policy, an HSTS header when cookies are Secure.
* A coarse per-process, per-IP request ceiling (defence in depth; the per-endpoint limits live in
  `app.ratelimit` and are shared across processes).
"""

from __future__ import annotations

import json
import re
import threading
import time
from collections import defaultdict, deque
from urllib.parse import urlsplit

from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.config import get_settings

UNSAFE = {"POST", "PUT", "PATCH", "DELETE"}
_UPLOAD_PATH = re.compile(r"^/api/events/[0-9a-fA-F-]{36}/assets$")
_OVERHEAD = 1024 * 1024  # multipart framing and the other form fields

API_CSP = "default-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'"
# What the portal's web server should send with the single-page app (documented, tested below).
PORTAL_CSP = (
    "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
    "img-src 'self' data: blob: https:; connect-src 'self' https:; font-src 'self'; "
    "media-src 'self' blob:; object-src 'none'; base-uri 'self'; form-action 'self'; "
    "frame-ancestors 'none'"
)


class _TooLarge(Exception):
    pass


def _origin(url: str) -> str | None:
    p = urlsplit(url)
    return f"{p.scheme}://{p.netloc}".lower() if p.scheme and p.netloc else None


def allowed_origins(host: str | None) -> set[str]:
    s = get_settings()
    out = {o.lower() for o in s.origin_list(s.allowed_origins)}
    pub = _origin(s.public_url)
    if pub:
        out.add(pub)
    if host:
        out.update({f"http://{host.lower()}", f"https://{host.lower()}"})
    if s.env == "dev":  # on one machine localhost and 127.0.0.1 are the same site
        for o in list(out):
            for a, b in (("//localhost", "//127.0.0.1"), ("//127.0.0.1", "//localhost")):
                if a in o:
                    out.add(o.replace(a, b, 1))
    return out


_LOGO_PATH = re.compile(
    r"^/api/(workspaces/[0-9a-fA-F-]{36}/logo|events/[0-9a-fA-F-]{36}/sponsors/[0-9a-fA-F-]{36}/logo)$"
)


def body_limit(method: str, path: str) -> int:
    s = get_settings()
    if method == "PUT" and _LOGO_PATH.match(path):
        return s.logo_max_bytes + _OVERHEAD
    if method == "POST" and _UPLOAD_PATH.match(path):
        return s.max_upload_bytes + _OVERHEAD
    if method == "POST" and path == "/api/guest/search":
        return s.max_selfie_bytes + _OVERHEAD
    return s.max_json_body_bytes


def _json_response(status: int, body: dict, extra: list[tuple[bytes, bytes]] | None = None):
    payload = json.dumps(body).encode()
    headers = [
        (b"content-type", b"application/json"),
        (b"content-length", str(len(payload)).encode()),
        *(extra or []),
    ]
    return [
        {"type": "http.response.start", "status": status, "headers": headers},
        {"type": "http.response.body", "body": payload},
    ]


class _IpCeiling:
    def __init__(self) -> None:
        self._hits: dict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def over(self, ip: str, limit: int) -> bool:
        now = time.monotonic()
        with self._lock:
            q = self._hits[ip]
            while q and now - q[0] > 60:
                q.popleft()
            q.append(now)
            if len(self._hits) > 5000:  # bound the memory an attacker can make us spend
                for k in [k for k, v in self._hits.items() if not v or now - v[-1] > 60][:2500]:
                    self._hits.pop(k, None)
            return len(q) > limit


ip_ceiling = _IpCeiling()


class SecurityMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        settings = get_settings()
        headers = {k.decode("latin-1").lower(): v.decode("latin-1") for k, v in scope["headers"]}
        method, path = scope["method"], scope["path"]
        is_api = path.startswith("/api/")

        async def reject(status: int, code: str, detail: str, extra=None) -> None:
            started = {"v": False}

            async def tracked(msg: Message) -> None:
                started["v"] = True
                await self._send_with_headers(send, msg, scope, is_api)

            for msg in _json_response(status, {"detail": detail, "code": code}, extra):
                await tracked(msg)

        # 1. coarse ceiling per client IP (per process)
        if settings.api_ip_per_minute and is_api:
            client = scope.get("client")
            ip = client[0] if client else "?"
            if settings.trust_forwarded_for and headers.get("x-forwarded-for"):
                ip = headers["x-forwarded-for"].split(",")[-1].strip()
            if ip_ceiling.over(ip, settings.api_ip_per_minute):
                await reject(
                    429,
                    "rate_limited",
                    "Too many requests. Try again shortly.",
                    [(b"retry-after", b"30")],
                )
                return

        # 2. CSRF / origin check
        if is_api and method in UNSAFE:
            verdict = self._origin_verdict(headers)
            if verdict is not None:
                await reject(403, "csrf_origin", verdict)
                return

        # 3. body limit: declared length first, then count what actually arrives
        state = {"started": False, "over": False}
        limit = body_limit(method, path) if method in UNSAFE else None
        wrapped_receive = receive
        if limit is not None:
            declared = headers.get("content-length")
            if declared and declared.isdigit() and int(declared) > limit:
                await reject(413, "body_too_large", "The request body is too large.")
                return
            seen = {"n": 0}

            async def counting_receive() -> Message:
                msg = await receive()
                if msg["type"] == "http.request":
                    seen["n"] += len(msg.get("body", b""))
                    if seen["n"] > limit:
                        state["over"] = True
                        raise _TooLarge
                return msg

            wrapped_receive = counting_receive

        async def send_wrapper(message: Message) -> None:
            if state["over"]:
                return  # the framework turned our abort into its own error page: drop it
            if message["type"] == "http.response.start":
                state["started"] = True
            await self._send_with_headers(send, message, scope, is_api)

        try:
            await self.app(scope, wrapped_receive, send_wrapper)
        except _TooLarge:
            pass
        if state["over"] and not state["started"]:
            await reject(413, "body_too_large", "The request body is too large.")

    def _origin_verdict(self, headers: dict[str, str]) -> str | None:
        host = headers.get("host")
        allowed = allowed_origins(host)
        origin = headers.get("origin")
        if origin is not None:
            if origin.lower().rstrip("/") in allowed:
                return None
            return "Cross-site request blocked."
        referer = headers.get("referer")
        if referer:
            ref_origin = _origin(referer)
            return None if ref_origin in allowed else "Cross-site request blocked."
        if headers.get("sec-fetch-site", "same-origin") in ("cross-site", "same-site"):
            return "Cross-site request blocked."
        return None

    async def _send_with_headers(self, send: Send, message: Message, scope: Scope, is_api: bool):
        if message["type"] == "http.response.start":
            settings = get_settings()
            existing = {k.lower() for k, _ in message.get("headers", [])}
            extra: list[tuple[bytes, bytes]] = []

            def add(name: str, value: str) -> None:
                if name.encode() not in existing:
                    extra.append((name.encode(), value.encode()))

            add("x-content-type-options", "nosniff")
            add("referrer-policy", "no-referrer")  # guest links carry a secret in the URL
            add("x-frame-options", "DENY")
            add("cross-origin-resource-policy", "same-origin")
            add("permissions-policy", "camera=(self), microphone=(), geolocation=(), payment=()")
            if is_api:
                add("cache-control", "no-store")
            docs = scope["path"] in ("/docs", "/redoc", "/openapi.json", "/docs/oauth2-redirect")
            # The portfolio's HTML pages are meant to be shown: the web server wraps them in the app's own
            # policy. The API's `default-src 'none'` on top of it would stop the page loading (found in the
            # Phase 23 container run: both policies apply, the stricter one wins).
            page = scope["path"].startswith("/p/") or scope["path"] == "/_own"
            if not docs and not page:
                add("content-security-policy", API_CSP)
            if settings.cookie_secure and settings.hsts_seconds:
                add("strict-transport-security", f"max-age={settings.hsts_seconds}")
            message = {**message, "headers": [*message.get("headers", []), *extra]}
        await send(message)


def validate_runtime_config() -> None:
    """Refuse to start a non-development environment with development-grade secrets."""
    s = get_settings()
    if s.env == "dev":
        return
    problems = []
    if s.secret_key in ("", "dev-only-change-me") or len(s.secret_key) < 32:
        problems.append("AFM_SECRET_KEY must be set to a random value of at least 32 characters")
    if len(s.encryption_key) < 32:
        problems.append("AFM_ENCRYPTION_KEY must be set to a random value of at least 32 characters")
    if s.register_enabled and len(s.register_key) < 32:
        problems.append("AFM_REGISTER_KEY must be set (32+ characters) when the register is on")
    if s.public_url.startswith("http://") and "localhost" not in s.public_url:
        problems.append("AFM_PUBLIC_URL must be https outside development")
    if s.custom_domain_target and len(s.internal_token) < 32:
        problems.append("AFM_INTERNAL_TOKEN must be set (32+ characters) when AFM_CUSTOM_DOMAIN_TARGET is set")
    if problems:
        raise RuntimeError("Unsafe configuration: " + "; ".join(problems))
