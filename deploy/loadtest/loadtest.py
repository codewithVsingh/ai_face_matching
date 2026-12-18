"""A small, honest load test for one EventLens installation.

    python deploy/loadtest/loadtest.py --base https://app.example.com --event <event id> \
        --slug <portfolio address> --asset <a real photo id> --users 20 --seconds 30

It needs a studio login (LT_EMAIL, LT_PASSWORD in the environment; never on the command line) only to make one
guest link for the event. It then runs the traffic a busy wedding weekend produces, all at once:

  guests   enter with the link, list a page of photos, fetch thumbnails      (60 % of the users)
  visitors open a studio portfolio (page, data and the app's own files)       (30 %)
  probes   /healthz                                                           (10 %)

and prints requests per second, p50/p95/p99 latency and errors per kind of request. It uses plain HTTP calls:
no browser, no images decoded. Run it against a copy, never against a live installation with real guests, and
with the rate limits switched off (AFM_RATE_LIMIT_ENABLED=false) or it will mostly measure the limiter.
The result describes ONE machine at ONE time; see docs/runbooks/PHASE_23_LOAD_TEST.md for how to read it."""

from __future__ import annotations

import argparse
import asyncio
import os
import sys
import time
from collections import defaultdict

import httpx


def pct(values: list[float], p: float) -> float:
    if not values:
        return 0.0
    values = sorted(values)
    return values[min(len(values) - 1, int(round(p / 100 * (len(values) - 1))))]


class Stats:
    def __init__(self) -> None:
        self.lat: dict[str, list[float]] = defaultdict(list)
        self.err: dict[str, int] = defaultdict(int)
        self.codes: dict[str, dict[int, int]] = defaultdict(lambda: defaultdict(int))

    def add(self, kind: str, seconds: float, status: int, ok_codes=(200, 304)) -> None:
        self.lat[kind].append(seconds * 1000)
        self.codes[kind][status] += 1
        if status not in ok_codes:
            self.err[kind] += 1


async def timed(client: httpx.AsyncClient, st: Stats, kind: str, method: str, url: str, **kw) -> httpx.Response | None:
    ok = kw.pop("ok", (200, 304))
    t = time.perf_counter()
    try:
        r = await client.request(method, url, **kw)
    except httpx.HTTPError:
        st.add(kind, time.perf_counter() - t, 0)
        return None
    st.add(kind, time.perf_counter() - t, r.status_code, ok)
    return r


async def guest(base: str, token: str, asset: str | None, st: Stats, stop: float, verify: bool) -> None:
    async with httpx.AsyncClient(base_url=base, verify=verify, timeout=30) as c:
        r = await timed(c, st, "guest enter", "POST", "/api/guest/enter", json={"token": token}, ok=(200,))
        if r is None or r.status_code != 200:
            return
        while time.time() < stop:
            r = await timed(c, st, "guest list 60 photos", "GET", "/api/guest/assets?limit=60")
            cursor = None
            if r is not None and r.status_code == 200:
                cursor = (r.json() or {}).get("next_cursor")
            if cursor:
                await timed(c, st, "guest next page", "GET", f"/api/guest/assets?limit=60&cursor={cursor}")
            if asset:
                for _ in range(6):
                    await timed(c, st, "guest thumbnail", "GET", f"/api/guest/assets/{asset}/thumb")
            await timed(c, st, "guest session", "GET", "/api/guest/session")
            await asyncio.sleep(0.2)


async def visitor(base: str, slug: str | None, st: Stats, stop: float, verify: bool) -> None:
    async with httpx.AsyncClient(base_url=base, verify=verify, timeout=30) as c:
        while time.time() < stop:
            await timed(c, st, "portal page (static)", "GET", "/")
            if slug:
                await timed(c, st, "portfolio page (HTML)", "GET", f"/p/{slug}")
                await timed(c, st, "portfolio data (JSON)", "GET", f"/api/portfolio/{slug}")
            await asyncio.sleep(0.2)


async def probe(base: str, st: Stats, stop: float, verify: bool) -> None:
    async with httpx.AsyncClient(base_url=base, verify=verify, timeout=30) as c:
        while time.time() < stop:
            await timed(c, st, "healthz", "GET", "/healthz")
            await asyncio.sleep(0.5)


async def make_link(base: str, event: str, verify: bool) -> str:
    email, password = os.environ.get("LT_EMAIL"), os.environ.get("LT_PASSWORD")
    if not email or not password:
        sys.exit("set LT_EMAIL and LT_PASSWORD (a studio login) in the environment")
    async with httpx.AsyncClient(base_url=base, verify=verify, timeout=30) as c:
        r = await c.post("/api/auth/login", json={"email": email, "password": password})
        r.raise_for_status()
        r = await c.post(f"/api/events/{event}/grants", json={"kind": "invite", "label": "load test"})
        r.raise_for_status()
        return r.json()["token"]


async def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", required=True)
    ap.add_argument("--event", required=True)
    ap.add_argument("--slug")
    ap.add_argument("--asset")
    ap.add_argument("--users", type=int, default=20, help="concurrent virtual users in total")
    ap.add_argument("--seconds", type=int, default=30)
    ap.add_argument("--insecure", action="store_true", help="accept a self-signed certificate (local tests only)")
    a = ap.parse_args()
    verify = not a.insecure
    token = await make_link(a.base, a.event, verify)
    st = Stats()
    stop = time.time() + a.seconds
    g, v = max(1, round(a.users * 0.6)), max(1, round(a.users * 0.3))
    p = max(1, a.users - g - v)
    tasks = [guest(a.base, token, a.asset, st, stop, verify) for _ in range(g)]
    tasks += [visitor(a.base, a.slug, st, stop, verify) for _ in range(v)]
    tasks += [probe(a.base, st, stop, verify) for _ in range(p)]
    t0 = time.time()
    await asyncio.gather(*tasks)
    elapsed = time.time() - t0
    total = sum(len(x) for x in st.lat.values())
    print(f"{a.users} users ({g} guests, {v} visitors, {p} probes), {elapsed:.0f} s, {total} requests, {total / elapsed:.0f} requests/s")
    print(f"{'request':26} {'count':>6} {'p50 ms':>8} {'p95 ms':>8} {'p99 ms':>8} {'errors':>7}  status codes")
    for kind in sorted(st.lat):
        l = st.lat[kind]
        codes = ", ".join(f"{k}:{n}" for k, n in sorted(st.codes[kind].items()))
        print(f"{kind:26} {len(l):6} {pct(l, 50):8.0f} {pct(l, 95):8.0f} {pct(l, 99):8.0f} {st.err[kind]:7}  {codes}")


if __name__ == "__main__":
    asyncio.run(main())
