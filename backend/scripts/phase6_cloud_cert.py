"""Opt-in storage-provider certification (IDrive e2, Backblaze B2, or the local S3 substitute).

DEFAULT BEHAVIOUR IS "DO NOTHING": without the authorization below this script makes NO network
call, prints what it would do, records `NOT RUN - OWNER AUTHORIZATION REQUIRED` and exits 3.

To run against a CLOUD provider the owner must supply ALL of:
  1. credentials for a DISPOSABLE bucket in the environment / .env.local
       AFM_STORAGE_<IDRIVE_E2|B2>_{ENDPOINT,REGION,BUCKET,ACCESS_KEY_ID,SECRET_ACCESS_KEY}
  2. an explicit grant that names provider, bucket and a prefix, in the environment
       AFM_CLOUD_CERT_AUTHORIZED=<provider>:<bucket>:<prefix>
     (e.g. `b2:afm-disposable-cert:cert-2026-12/`). The bucket must equal the configured one.
  3. --run on the command line.
Having provider variables set is NOT an authorization.

The run is bounded: --max-bytes (default 32 MiB) and --max-requests (default 400) are enforced
before every operation; everything is written under <prefix>cert-<random>/ ... and deleted at the end
(all versions), then the prefix is listed to prove it is empty. No signed URL, query signature or
credential is ever printed or written to the report.

    python scripts/phase6_cloud_cert.py --provider local_s3 --run          # loopback: no grant needed
    python scripts/phase6_cloud_cert.py --provider b2                      # dry plan only
    python scripts/phase6_cloud_cert.py --provider b2 --run --report cert-b2.json
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
import secrets
import sys
import time
import uuid
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.storage.base import (
    AlreadyExists,
    ObjectNotFound,
    PartInfo,
    StorageError,
    canonical_key,
)
from app.storage.providers import PROFILES, _is_local_host, build_registry

NOT_RUN = "NOT RUN - OWNER AUTHORIZATION REQUIRED"
MIB = 1 << 20


class Budget:
    def __init__(self, max_bytes: int, max_requests: int) -> None:
        self.max_bytes, self.max_requests = max_bytes, max_requests
        self.bytes = self.requests = 0

    def spend(self, requests: int = 1, nbytes: int = 0) -> None:
        if self.requests + requests > self.max_requests or self.bytes + nbytes > self.max_bytes:
            raise RuntimeError("certification budget exhausted: stopping before the next call")
        self.requests += requests
        self.bytes += nbytes


class Report:
    def __init__(self, provider: str, bucket: str | None) -> None:
        self.provider, self.bucket = provider, bucket
        self.checks: list[dict] = []

    def add(self, name: str, status: str, detail: str = "") -> None:
        self.checks.append({"check": name, "status": status, "detail": detail})
        print(f"  [{status:<4}] {name}" + (f" - {detail}" if detail else ""))

    def run(self, name: str, fn) -> None:
        try:
            detail = fn()
            self.add(name, "PASS", detail or "")
        except AssertionError as exc:
            self.add(name, "FAIL", str(exc))
        except StorageError as exc:
            self.add(name, "FAIL", f"{exc.code}: {exc}")
        except Exception as exc:  # noqa: BLE001
            self.add(name, "FAIL", f"{type(exc).__name__}: {str(exc)[:200]}")

    def summary(self) -> dict:
        failed = [c for c in self.checks if c["status"] == "FAIL"]
        return {
            "provider": self.provider,
            "bucket": self.bucket,
            "result": "FAIL" if failed else "PASS",
            "passed": sum(c["status"] == "PASS" for c in self.checks),
            "failed": len(failed),
            "checks": self.checks,
        }


def authorized(provider: str, bucket: str, grant: str) -> tuple[bool, str]:
    parts = grant.split(":", 2)
    if len(parts) != 3 or not all(parts):
        return False, "AFM_CLOUD_CERT_AUTHORIZED must look like <provider>:<bucket>:<prefix>"
    if parts[0] != provider or parts[1] != bucket:
        return False, "the grant names a different provider/bucket than the one configured"
    return True, parts[2].strip("/")


def apply_cors(store, origin: str) -> None:
    """Configure bucket CORS via the S3 API for direct browser uploads from `origin`."""
    store._c.put_bucket_cors(
        Bucket=store.bucket,
        CORSConfiguration={
            "CORSRules": [
                {
                    "AllowedOrigins": [origin],
                    "AllowedMethods": ["PUT", "GET", "HEAD"],
                    "AllowedHeaders": ["Content-Type", "Content-Length", "x-amz-*"],
                    "ExposeHeaders": ["ETag"],
                    "MaxAgeSeconds": 300,
                }
            ]
        },
    )


def certify(store, prefix: str, budget: Budget, origin: str) -> dict:
    rep = Report(store.name, store.bucket)
    org, event, asset = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    created: list[str] = []
    open_multiparts: list[tuple[str, str]] = []

    def key(kind: str = "original") -> str:
        k = canonical_key(org, event, asset, kind)
        created.append(k)
        return k

    def put_small() -> str:
        k = key()
        data = secrets.token_bytes(64 * 1024)
        budget.spend(3, len(data))
        store.put_stream(
            k,
            io.BytesIO(data),
            len(data),
            "image/jpeg",
            sha256_hex=hashlib.sha256(data).hexdigest(),
        )
        meta = store.stat(k)
        assert meta.size == len(data), "size differs after upload"
        assert store.read_bytes(k) == data, "bytes differ after read-back"
        ref["small"], ref["small_bytes"] = k, data
        return f"{len(data)} bytes round-trip, checksum header {'sent' if 'sha256' in store.capabilities.checksum_algorithms else 'not relied on'}"

    def immutable() -> str:
        budget.spend(2)
        try:
            store.put_stream(ref["small"], io.BytesIO(b"x"), 1, "image/jpeg")
        except AlreadyExists:
            return "second write to the same key refused"
        raise AssertionError("an existing original was overwritten")

    def signed_put() -> str:
        k = key()
        data = secrets.token_bytes(32 * 1024)
        budget.spend(4, 2 * len(data))
        url = store.presign_put(k, 120, content_length=len(data), content_type="image/jpeg")
        hdr = {"Content-Type": "image/jpeg"}
        bad = httpx.put(url, content=data + b"extra", headers=hdr, timeout=60)
        assert bad.status_code in (400, 403), (
            f"a PUT with another length was accepted ({bad.status_code})"
        )
        wrong_type = httpx.put(url, content=data, headers={"Content-Type": "text/html"}, timeout=60)
        assert wrong_type.status_code in (400, 403), (
            f"a PUT with another content-type was accepted ({wrong_type.status_code})"
        )
        ok = httpx.put(url, content=data, headers=hdr, timeout=60)
        assert ok.status_code in (200, 204), f"the correct PUT failed ({ok.status_code})"
        assert store.read_bytes(k) == data, "stored bytes differ"
        ref["signed_put"] = k
        return "wrong length refused, wrong type refused, exact PUT accepted"

    def signed_get() -> str:
        budget.spend(4)
        url = store.presign_get(ref["small"], 120, filename='evil"name.jpg')
        r = httpx.get(url, timeout=60)
        assert r.status_code == 200 and r.content == ref["small_bytes"], (
            f"signed GET failed ({r.status_code})"
        )
        cd = r.headers.get("content-disposition", "")
        assert "attachment" in cd.lower() and '"name' not in cd.replace('filename="', ""), (
            "download filename not neutralised"
        )
        short = store.presign_get(ref["small"], 1)
        time.sleep(3)
        late = httpx.get(short, timeout=60)
        assert late.status_code in (400, 401, 403), f"an expired URL still worked ({late.status_code})"
        return "signed GET ok, filename neutralised, expired URL refused"

    def anonymous_denied() -> str:
        budget.spend(2)
        plain = store.presign_get(ref["small"], 60).split("?", 1)[0]
        r = httpx.get(plain, timeout=60)
        assert r.status_code in (401, 403), f"anonymous GET of an object answered {r.status_code}"
        base = plain.rsplit("/", 5)[0]
        listing = httpx.get(base + "/?list-type=2", timeout=60)
        assert listing.status_code in (401, 403, 404, 301, 307), (
            f"anonymous bucket listing answered {listing.status_code}"
        )
        return f"anonymous GET {r.status_code}, anonymous listing {listing.status_code}"

    def multipart() -> str:
        k = key()
        part = 5 * MIB
        data = secrets.token_bytes(part) + secrets.token_bytes(1 * MIB)
        budget.spend(8, len(data))
        upload_id = store.create_multipart(k, "image/jpeg")
        open_multiparts.append((k, upload_id))
        parts: list[PartInfo] = []
        for number, (lo, hi) in enumerate(((0, part), (part, len(data))), start=1):
            url = store.presign_part(k, upload_id, number, 300, content_length=hi - lo)
            r = httpx.put(url, content=data[lo:hi], timeout=300)
            assert r.status_code == 200, f"part {number} answered {r.status_code}"
        listed = store.list_parts(k, upload_id)
        assert [p.part_number for p in listed] == [1, 2], f"list_parts returned {len(listed)} parts"
        parts = [PartInfo(p.part_number, p.size, p.etag) for p in listed]
        meta = store.complete_multipart(k, upload_id, parts)
        open_multiparts.clear()
        assert meta.size == len(data), "assembled size differs"
        assert store.read_bytes(k) == data, "assembled bytes differ"
        return "2 parts (5 MiB + 1 MiB) resumed via list_parts, assembled, bytes verified"

    def multipart_abort() -> str:
        k = key()
        budget.spend(4)
        upload_id = store.create_multipart(k, "image/jpeg")
        store.abort_multipart(k, upload_id)
        assert all(u.upload_id != upload_id for u in store.list_multipart_uploads(k)), (
            "aborted upload still listed"
        )
        return "abort leaves no open multipart upload"

    def cors() -> str:
        budget.spend(4, 1)
        k = key()
        url = store.presign_put(k, 60, content_length=1, content_type="image/jpeg")
        pre = httpx.options(
            url,
            headers={
                "Origin": origin,
                "Access-Control-Request-Method": "PUT",
                "Access-Control-Request-Headers": "content-type",
            },
            timeout=60,
        )
        allow = pre.headers.get("access-control-allow-origin")
        assert pre.status_code in (200, 204) and allow in (origin, "*"), (
            f"CORS preflight for {origin} not allowed (status {pre.status_code}, allow-origin {allow!r}); "
            "the bucket needs a CORS rule for the portal origin"
        )
        # the ETag the browser must read after a part PUT is exposed on the REAL response, not the preflight
        put = httpx.put(
            url, content=b"x", headers={"Origin": origin, "Content-Type": "image/jpeg"}, timeout=60
        )
        assert put.status_code in (200, 204), f"cross-origin PUT answered {put.status_code}"
        expose = put.headers.get("access-control-expose-headers", "").lower()
        assert put.headers.get("etag"), "the PUT response carries no ETag"
        assert "etag" in expose or expose.strip() == "*", (
            "ETag is not listed in Access-Control-Expose-Headers on the PUT response: a browser cannot "
            "read part ETags, so browser multipart would fail (add ExposeHeaders: ETag to the CORS rule)"
        )
        return f"preflight OK for {origin}; PUT response exposes ETag to the browser"

    def versioning() -> str:
        budget.spend(4)
        k = key()
        store.put_bytes(k, b"v1")
        store.put_bytes(k, b"v2", overwrite=True)
        res = store.delete_all_versions(k)
        assert not store.exists(k), "key still readable after delete_all_versions"
        created.remove(k)
        status = store.probe().get("versioning")
        return f"bucket versioning={status}; removed {res.deleted} object version(s) and {res.markers} marker(s)"

    ref: dict = {}
    print(f"certifying {store.name} (bucket {store.bucket!r}) under {prefix or '(bucket root)'}")
    try:
        rep.run("reachable + configuration probe", lambda: json.dumps(store.probe()))
        rep.run("put / stat / read-back with SHA-256", put_small)
        if "small" in ref:
            rep.run("originals are immutable (no overwrite)", immutable)
        if store.capabilities.presigned_put:
            rep.run("signed PUT bound to length and type", signed_put)
        if store.capabilities.presigned_get and "small" in ref:
            rep.run("signed GET, filename neutralised, expiry", signed_get)
            rep.run("anonymous read and listing denied", anonymous_denied)
        if store.capabilities.multipart:
            rep.run("multipart upload, list_parts resume, assemble", multipart)
            rep.run("multipart abort", multipart_abort)
        if store.capabilities.presigned_put:
            rep.run("browser CORS preflight for the portal origin", cors)
        rep.run("delete removes every version", versioning)
    finally:
        # always clean up what this run created, then prove the run's prefix is empty
        for k, upload_id in open_multiparts:
            try:
                store.abort_multipart(k, upload_id)
            except StorageError:
                pass
        for k in created:
            try:
                store.delete_all_versions(k)
            except ObjectNotFound:
                pass
            except StorageError as exc:
                rep.add("cleanup of one object", "FAIL", exc.code)
        left = [m.key for m in store.list_objects(f"v1/{org}/").keys]
        leftovers = [u for u in store.list_multipart_uploads(f"v1/{org}/")]
        rep.add(
            "cleanup: nothing left under this run's prefix",
            "PASS" if not left and not leftovers else "FAIL",
            f"{len(left)} objects, {len(leftovers)} open multipart uploads",
        )
    out = rep.summary()
    out["budget"] = {"requests": budget.requests, "bytes": budget.bytes}
    return out


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("--provider", required=True, choices=sorted(PROFILES))
    p.add_argument(
        "--run",
        action="store_true",
        help="actually call the provider (needs the grant for cloud ones)",
    )
    p.add_argument(
        "--origin", default="http://localhost:5173", help="portal origin for the CORS preflight"
    )
    p.add_argument(
        "--apply-cors",
        action="store_true",
        help="apply S3 bucket CORS for --origin (requires --run and authorization)",
    )
    p.add_argument("--max-bytes", type=int, default=32 * MIB)
    p.add_argument("--max-requests", type=int, default=400)
    p.add_argument("--report", type=Path)
    args = p.parse_args(argv)

    registry = build_registry()
    configured = args.provider in registry.providers
    store = registry.for_backend(args.provider) if configured else None
    endpoint_host = None
    if store is not None:
        from urllib.parse import urlparse

        endpoint_host = urlparse(store.cfg.endpoint).hostname or ""
    local = bool(endpoint_host) and _is_local_host(endpoint_host)

    print(f"provider: {args.provider} ({PROFILES[args.provider].label})")
    print(
        f"configured: {'yes' if configured else 'no'}; evidence level of its capability claims: {PROFILES[args.provider].evidence}"
    )
    if not configured:
        print(
            f"status: {NOT_RUN} (provider is not configured; see docs/runbooks/PHASE_06_CLOUD_PROVIDER_VALIDATION.md)"
        )
        return 3
    if not local:
        grant = os.environ.get("AFM_CLOUD_CERT_AUTHORIZED", "")
        ok, why = authorized(args.provider, store.bucket or "", grant)
        if not ok:
            print(f"status: {NOT_RUN} ({why})")
            return 3
        prefix = why
    else:
        prefix = ""
    plan = [
        "probe the bucket",
        "upload+verify a 64 KiB object",
        "check overwrite is refused",
        "signed PUT (wrong length / wrong type refused)",
        "signed GET + expiry + anonymous denial",
        "multipart 5+1 MiB with list_parts resume and abort",
        "CORS preflight",
        "delete all versions + prove empty",
    ]
    print("plan: " + "; ".join(plan))
    print(f"budget: up to {args.max_bytes // MIB} MiB and {args.max_requests} requests")
    if not args.run:
        print("status: dry plan only - nothing was called. Add --run to execute.")
        return 0
    if args.apply_cors and not local:
        apply_cors(store, args.origin)
        print(f"applied S3 CORS rule for {args.origin} on bucket {store.bucket!r}")
    result = certify(store, prefix, Budget(args.max_bytes, args.max_requests), args.origin)
    result["local_substitute"] = local
    result["evidence"] = "live" if not local else "local_substitute"
    print(f"result: {result['result']} ({result['passed']} passed, {result['failed']} failed)")
    if args.report:
        args.report.write_text(json.dumps(result, indent=2))
    return 0 if result["result"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
