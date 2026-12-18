"""An in-process stand-in for the server's /api/device surface (httpx MockTransport).

It follows the real contract closely enough to exercise queueing, resume, duplicates, back-off and
revocation. The REAL server is exercised by backend/tests/uploads/test_phase20_device_upload.py and
by the walkthrough; this one only lets the desktop tests run without it."""

from __future__ import annotations

import hashlib
import json
import re

import httpx

from eventlens_desktop.api import DeviceClient

PART = 1000  # tiny parts so small test files go multipart


class FakeServer:
    def __init__(self):
        self.offline = False
        self.revoked = False
        self.sessions: dict[str, dict] = {}
        self.by_key: dict[str, str] = {}
        self.assets: dict[str, set[str]] = {}  # event -> sha256
        self.trash: dict[str, set[str]] = {}
        self.puts: list[tuple[str, int]] = []  # (session id, part number)
        self.calls: list[str] = []
        self.busy_next = 0
        self.refuse_quota = False
        self.cull_left = 1000
        self.culled: list[int] = []
        self._n = 0
        self.token = "tok-test"

    # ---- plumbing --------------------------------------------------------------------------
    def client(self, token: str | None = "tok-test") -> DeviceClient:
        return DeviceClient("http://server.test", token, transport=httpx.MockTransport(self.handle))

    def _json(self, status: int, body) -> httpx.Response:
        return httpx.Response(status, json=body)

    def handle(self, req: httpx.Request) -> httpx.Response:
        if self.offline:
            raise httpx.ConnectError("offline")
        path = req.url.path
        if req.url.host == "storage.test":
            return self._storage(req)
        self.calls.append(f"{req.method} {path}")
        if path == "/api/device/events" and not self.revoked:
            return self._json(200, [{"id": "ev-1", "name": "Wedding", "event_date": None, "albums": [{"id": "al-1", "title": "Haldi", "folders": []}]}])
        if path != "/api/device/pair" and (self.revoked or req.headers.get("authorization") != f"Bearer {self.token}"):
            return self._json(401, {"detail": "not linked"})
        if self.busy_next:
            self.busy_next -= 1
            return httpx.Response(503, json={"detail": "busy"}, headers={"Retry-After": "0"})
        if path == "/api/device/pair":
            body = json.loads(req.content)
            if body["code"] != "GOOD-CODE12":
                return self._json(400, {"detail": "That code is not valid. Make a new one in the portal."})
            return self._json(200, {"token": self.token, "device_id": "d1", "workspace_name": "Studio", "user_name": "Asha"})
        if path == "/api/device/cull":
            photos = json.loads(req.content)["photos"]
            if photos > self.cull_left:
                return self._json(402, {"detail": {"code": "plan_limit", "message": "Your plan culls no more photos this month."}})
            self.culled.append(photos)
            return self._json(200, {"allowed": True, "used": photos, "limit": self.cull_left})
        if path == "/api/device/me":
            return self._json(200, {"device_id": "d1", "label": "Test", "workspace_id": "w1", "workspace_name": "Studio", "user_name": "Asha"})
        m = re.fullmatch(r"/api/device/events/([^/]+)/uploads", path)
        if m and req.method == "POST":
            return self._start(m.group(1), json.loads(req.content), req.headers["idempotency-key"])
        m = re.fullmatch(r"/api/device/events/([^/]+)/reconcile", path)
        if m:
            ev = m.group(1)
            res = []
            for it in json.loads(req.content)["items"]:
                h = it["sha256"]
                st = "uploaded" if h in self.assets.get(ev, ()) else "in_trash" if h in self.trash.get(ev, ()) else "missing"
                res.append({"sha256": h, "status": st})
            return self._json(200, {"results": res})
        m = re.fullmatch(r"/api/device/uploads/([^/]+)(?:/(urls|complete|cancel))?", path)
        if m:
            return self._session_call(m.group(1), m.group(2), req)
        return self._json(404, {"detail": "no"})

    # ---- uploads ---------------------------------------------------------------------------
    def _view(self, s: dict, urls=None, parts=None) -> dict:
        return {
            "id": s["id"], "event_id": s["event"], "state": s["state"], "mode": s["mode"],
            "filename": s["filename"], "size": s["size"], "content_type": s["ctype"],
            "part_size": PART if s["mode"] == "multipart" else None,
            "part_count": s["count"] if s["mode"] == "multipart" else None,
            "asset_id": s.get("asset"), "duplicate": s.get("duplicate", False),
            "failure_code": None, "message": None, "uploads": urls or [],
            "uploaded_parts": parts, "max_part_urls": 3,
            "asset": {"id": s["asset"]} if s.get("asset") else None,
        }  # fmt: skip

    def _start(self, event: str, body: dict, key: str) -> httpx.Response:
        if self.refuse_quota:
            return self._json(413, {"detail": {"code": "quota_exceeded", "message": "Not enough storage left in this workspace for this file."}})
        if key in self.by_key:
            s = self.sessions[self.by_key[key]]
            parts = [{"number": n, "size": len(b)} for n, b in sorted(s["parts"].items())] if s["mode"] == "multipart" else None
            return self._json(200, self._view(s, parts=parts, urls=self._urls(s, [1]) if s["mode"] == "single" else []))
        self._n += 1
        sid = f"s{self._n}"
        size = body["size"]
        mode = "multipart" if size > 2 * PART else "single"
        s = {"id": sid, "event": event, "state": "uploading", "mode": mode, "filename": body["filename"], "size": size,
             "ctype": body["content_type"], "count": -(-size // PART), "parts": {}, "sha": body.get("sha256"), "body": body}  # fmt: skip
        self.sessions[sid], self.by_key[key] = s, sid
        return self._json(201, self._view(s, urls=self._urls(s, [1]) if mode == "single" else []))

    def _urls(self, s: dict, nums: list[int]) -> list[dict]:
        out = []
        for n in nums:
            size = s["size"] if s["mode"] == "single" else min(PART, s["size"] - (n - 1) * PART)
            out.append({"number": n, "size": size, "method": "PUT", "url": f"http://storage.test/{s['id']}/{n}?sig=secret", "headers": {"Content-Type": s["ctype"]}})
        return out

    def _session_call(self, sid: str, action: str | None, req: httpx.Request) -> httpx.Response:
        s = self.sessions.get(sid)
        if s is None:
            return self._json(404, {"detail": "no"})
        if action is None:
            parts = [{"number": n, "size": len(b)} for n, b in sorted(s["parts"].items())] if s["mode"] == "multipart" else None
            return self._json(200, self._view(s, parts=parts))
        if action == "urls":
            return self._json(200, self._view(s, urls=self._urls(s, json.loads(req.content)["parts"])))
        if action == "cancel":
            s["state"] = "canceled"
            return self._json(200, self._view(s))
        data = b"".join(s["parts"][n] for n in sorted(s["parts"]))
        if len(data) != s["size"] or hashlib.sha256(data).hexdigest() != s["sha"]:
            return self._json(422, {"detail": {"code": "size_mismatch", "message": "The upload did not match."}})
        assets = self.assets.setdefault(s["event"], set())
        s["duplicate"] = s["sha"] in assets
        assets.add(s["sha"])
        s["state"], s["asset"] = "verified", f"a-{s['sha'][:8]}"
        return self._json(200, self._view(s))

    def _storage(self, req: httpx.Request) -> httpx.Response:
        sid, n = req.url.path.strip("/").split("/")
        body = req.read()
        s = self.sessions[sid]
        self.puts.append((sid, int(n)))
        s["parts"][int(n)] = body
        return httpx.Response(200)
