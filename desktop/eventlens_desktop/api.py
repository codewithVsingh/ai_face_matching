"""The server contract (docs/architecture/DESKTOP_UPLOADER_CONTRACT.md): a small httpx client.

Signed storage URLs are used exactly as given and are never stored, logged or shown."""

from __future__ import annotations

import uuid

import httpx

from eventlens_desktop import paths


class Offline(Exception):
    """The server cannot be reached (no network, server down, timeout)."""


class Unauthorized(Exception):
    """The computer is not linked any more (revoked, expired, left the workspace)."""


class ServerRefused(Exception):
    """A definite answer that retrying will not change (415, 413, 422, 404 ...)."""

    def __init__(self, status: int, code: str | None, message: str):
        super().__init__(message)
        self.status, self.code, self.message = status, code, message


class ServerBusy(Exception):
    """429 / 5xx: try again later."""

    def __init__(self, retry_after: float | None = None, message: str = "The server is busy."):
        super().__init__(message)
        self.retry_after = retry_after


def _detail(resp: httpx.Response) -> tuple[str | None, str]:
    try:
        d = resp.json().get("detail")
    except Exception:  # noqa: BLE001
        return None, resp.text[:200]
    if isinstance(d, dict):
        return d.get("code"), str(d.get("message") or d.get("code") or "")
    return None, str(d or "")


class DeviceClient:
    def __init__(self, server: str, token: str | None = None, *, timeout: float = 30.0, transport=None):
        self.server = server.rstrip("/")
        self.token = token
        self._http = httpx.Client(
            base_url=self.server,
            timeout=httpx.Timeout(timeout, connect=10.0),
            headers={"User-Agent": f"EventLensDesktop/{paths.VERSION}"},
            transport=transport,
        )
        # storage is a different origin: a separate client that never carries the bearer token
        self._store = httpx.Client(timeout=httpx.Timeout(120.0, connect=10.0), transport=transport)

    def close(self) -> None:
        self._http.close()
        self._store.close()

    def _headers(self, extra: dict | None = None) -> dict:
        h = dict(extra or {})
        if self.token:
            h["Authorization"] = f"Bearer {self.token}"
        return h

    def _call(self, method: str, url: str, **kw) -> httpx.Response:
        try:
            resp = self._http.request(method, url, headers=self._headers(kw.pop("headers", None)), **kw)
        except (httpx.TransportError, httpx.TimeoutException) as exc:
            raise Offline(type(exc).__name__) from None
        if resp.status_code == 401:
            raise Unauthorized()
        if resp.status_code == 429 or resp.status_code >= 500:
            ra = resp.headers.get("Retry-After")
            raise ServerBusy(float(ra) if ra and ra.isdigit() else None)
        if resp.status_code >= 400:
            code, msg = _detail(resp)
            raise ServerRefused(resp.status_code, code, msg)
        return resp

    # ---- pairing -------------------------------------------------------------------------------
    def pair(self, code: str, label: str) -> dict:
        r = self._call("POST", "/api/device/pair", json={"code": code, "label": label, "client_version": paths.VERSION})
        return r.json()

    def me(self) -> dict:
        return self._call("GET", "/api/device/me").json()

    def cull_allowance(self, photos: int) -> None:
        """Ask the workspace's plan for this many photos to be culled; the server counts them."""
        self._call("POST", "/api/device/cull", json={"photos": photos})

    def events(self) -> list[dict]:
        return self._call("GET", "/api/device/events").json()

    def reconcile(self, event_id: str, items: list[dict]) -> list[dict]:
        out: list[dict] = []
        for i in range(0, len(items), 500):
            r = self._call(
                "POST", f"/api/device/events/{event_id}/reconcile", json={"items": items[i : i + 500]}
            )
            out.extend(r.json()["results"])
        return out

    # ---- uploads -------------------------------------------------------------------------------
    def start_upload(self, event_id: str, body: dict, idem_key: str) -> dict:
        r = self._call(
            "POST", f"/api/device/events/{event_id}/uploads", json=body, headers={"Idempotency-Key": idem_key}
        )
        return r.json()

    def upload_state(self, session_id: str) -> dict:
        return self._call("GET", f"/api/device/uploads/{session_id}").json()

    def renew(self, session_id: str, parts: list[int]) -> dict:
        return self._call("POST", f"/api/device/uploads/{session_id}/urls", json={"parts": parts}).json()

    def complete(self, session_id: str) -> dict:
        return self._call("POST", f"/api/device/uploads/{session_id}/complete").json()

    def cancel(self, session_id: str) -> dict:
        return self._call("POST", f"/api/device/uploads/{session_id}/cancel").json()

    def put(self, url_info: dict, content, *, length: int) -> httpx.Response:
        """PUT to a signed URL exactly as told. No Authorization header: storage must never see the token."""
        headers = dict(url_info.get("headers") or {})
        headers["Content-Length"] = str(length)
        try:
            resp = self._store.put(url_info["url"], content=content, headers=headers)
        except (httpx.TransportError, httpx.TimeoutException) as exc:
            raise Offline(type(exc).__name__) from None
        return resp


def new_idempotency_key() -> str:
    return "edu-" + uuid.uuid4().hex
