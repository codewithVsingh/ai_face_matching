"""Bounded Phase 6 benchmark against a LOCAL, disposable stack (real HTTP, real storage, real worker).

    python scripts/phase6_benchmark.py --api http://127.0.0.1:8011 --images D:/scratch/bench100 \
        --count 100 --concurrency 4 --mode direct --label direct-100 --json-out bench.json

What it measures (and ONLY what it measures - nothing is estimated or extrapolated):
  * upload phase: wall time, files/s, MB/s, per-file latency p50/p95/max, failures
  * time until every photo is ready (derivatives built by the worker): wall time, photos/s
  * bytes stored per kind afterwards (originals vs previews vs thumbnails)
  * for --multipart: the time of one large multipart upload and its part count

Safety: it registers a throw-away account (`bench-<random>@bench.example.com`) on the API you name and
refuses any API host that is not loopback/private unless --allow-remote-test-target is given.
It never reads or writes anything else. The resulting numbers describe THIS machine and THIS stack.
"""

from __future__ import annotations

import argparse
import hashlib
import ipaddress
import json
import math
import secrets
import statistics
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import urlparse

import httpx


def _is_local(host: str) -> bool:
    if host in ("localhost",):
        return True
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        return False
    return ip.is_loopback or ip.is_private


def pct(values: list[float], q: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, round(q * (len(ordered) - 1)))]


class Bench:
    def __init__(self, api: str):
        self.client = httpx.Client(base_url=api, timeout=120, follow_redirects=False)
        email = f"bench-{secrets.token_hex(5)}@bench.example.com"
        pw = secrets.token_urlsafe(16) + "Aa1!"
        r = self.client.post(
            "/api/auth/register", json={"email": email, "password": pw, "display_name": "Bench"}
        )
        r.raise_for_status()
        self.event = self.client.post("/api/events", json={"name": "Benchmark event"}).json()

    def direct(self, path: Path) -> float:
        data = path.read_bytes()
        t0 = time.perf_counter()
        r = self.client.post(
            f"/api/events/{self.event['id']}/uploads",
            json={"filename": path.name, "size": len(data), "content_type": "image/jpeg"},
            headers={"Idempotency-Key": secrets.token_hex(12)},
        )
        r.raise_for_status()
        sess = r.json()
        if sess["mode"] == "single":
            u = sess["uploads"][0]
            httpx.put(u["url"], content=data, headers=u["headers"], timeout=120).raise_for_status()
        else:
            self._parts(sess, data)
        self.client.post(f"/api/uploads/{sess['id']}/complete").raise_for_status()
        return time.perf_counter() - t0

    def _parts(self, sess: dict, data: bytes) -> None:
        part, count, per = sess["part_size"], sess["part_count"], sess["max_part_urls"]
        numbers = list(range(1, count + 1))

        def send(urls):
            for u in urls:
                lo = (u["number"] - 1) * part
                httpx.put(
                    u["url"], content=data[lo : lo + u["size"]], headers=u["headers"], timeout=300
                ).raise_for_status()

        batches = [numbers[i : i + per] for i in range(0, len(numbers), per)]
        with ThreadPoolExecutor(3) as ex:
            futs = []
            for b in batches:
                r = self.client.post(f"/api/uploads/{sess['id']}/urls", json={"parts": b})
                r.raise_for_status()
                futs.append(ex.submit(send, r.json()["uploads"]))
            for f in futs:
                f.result()

    def legacy(self, path: Path) -> float:
        t0 = time.perf_counter()
        r = self.client.post(
            f"/api/events/{self.event['id']}/assets",
            files={"file": (path.name, path.read_bytes(), "image/jpeg")},
        )
        r.raise_for_status()
        return time.perf_counter() - t0

    def wait_ready(self, expected: int, timeout: float) -> float:
        t0 = time.perf_counter()
        while time.perf_counter() - t0 < timeout:
            s = self.client.get(f"/api/events/{self.event['id']}/processing").json()
            ready = s["assets"].get("ready", 0)
            bad = s["assets"].get("failed", 0) + s["assets"].get("quarantined", 0)
            if ready + bad >= expected:
                return time.perf_counter() - t0
            time.sleep(0.5)
        return float("nan")

    def usage(self) -> dict:
        org = self.client.get("/api/account/usage").json()["organizations"][0]
        return {
            k: org[k] for k in ("original_bytes", "preview_bytes", "thumbnail_bytes", "photo_count")
        }


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("--api", required=True)
    p.add_argument("--images", type=Path, required=True)
    p.add_argument("--count", type=int, default=20)
    p.add_argument("--concurrency", type=int, default=4)
    p.add_argument("--mode", choices=["direct", "legacy"], default="direct")
    p.add_argument("--multipart", type=Path, help="one large JPEG to send as a multipart upload")
    p.add_argument("--label", default="run")
    p.add_argument("--ready-timeout", type=float, default=900)
    p.add_argument("--json-out", type=Path)
    p.add_argument("--allow-remote-test-target", action="store_true")
    args = p.parse_args(argv)
    host = urlparse(args.api).hostname or ""
    if not _is_local(host) and not args.allow_remote_test_target:
        print(f"refusing: {host!r} is not a local/private host", file=sys.stderr)
        return 2

    files = sorted(args.images.glob("*.jpg"))
    files = [f for f in files if "multipart" not in f.name][: args.count]
    if len(files) < args.count:
        print(f"only {len(files)} images in {args.images}", file=sys.stderr)
        return 2
    bench = Bench(args.api)
    result: dict = {
        "label": args.label,
        "mode": args.mode,
        "count": len(files),
        "concurrency": args.concurrency,
    }
    total_bytes = sum(f.stat().st_size for f in files)
    result["face_search_enabled"] = bool(bench.event.get("face_search_enabled"))
    fn = bench.direct if args.mode == "direct" else bench.legacy
    latencies: list[float] = []
    failures = 0
    t0 = time.perf_counter()
    with ThreadPoolExecutor(args.concurrency) as ex:
        for fut in [ex.submit(fn, f) for f in files]:
            try:
                latencies.append(fut.result())
            except Exception:  # noqa: BLE001 - counted, never hidden
                failures += 1
    upload_s = time.perf_counter() - t0
    result["upload"] = {
        "wall_seconds": round(upload_s, 3),
        "files_per_second": round(len(latencies) / upload_s, 3),
        "megabytes_per_second": round(total_bytes / (1 << 20) / upload_s, 3),
        "latency_seconds": {
            "p50": round(pct(latencies, 0.5), 3),
            "p95": round(pct(latencies, 0.95), 3),
            "max": round(max(latencies, default=0.0), 3),
            "mean": round(statistics.fmean(latencies), 3) if latencies else 0.0,
        },
        "failures": failures,
        "input_bytes": total_bytes,
    }
    ready_s = bench.wait_ready(len(latencies), args.ready_timeout)
    result["processing"] = {
        "seconds_after_upload_finished_until_all_ready": round(ready_s, 3),
        "photos_per_second_end_to_end": round(len(latencies) / (upload_s + ready_s), 3)
        if not math.isnan(ready_s)
        else None,
    }
    result["stored"] = bench.usage()
    if args.multipart:
        big = args.multipart.read_bytes()
        t = time.perf_counter()
        bench.direct(args.multipart)
        secs = time.perf_counter() - t
        result["multipart"] = {
            "bytes": len(big),
            "sha256_prefix": hashlib.sha256(big).hexdigest()[:12],
            "seconds": round(secs, 3),
            "megabytes_per_second": round(len(big) / (1 << 20) / secs, 3),
        }
    print(json.dumps(result, indent=2))
    if args.json_out:
        args.json_out.write_text(json.dumps(result, indent=2))
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
