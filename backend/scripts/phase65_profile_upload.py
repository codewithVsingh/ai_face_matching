"""Upload performance profile (Phase 6.5): where does the time, CPU, memory and I/O go?

    python scripts/phase65_profile_upload.py --mode direct --provider local_s3 --count 20 \
        --size-class 12mp --concurrency 2 --label direct-s3-12mp --out profile.json

Needs `pip install -e ".[perf]"` (psutil) and, for --provider local_s3, the local S3 substitute
(`docker compose --profile s3 up -d afm_s3`) with its credentials in `.env.local`.

Everything is disposable and local. The script
  * creates a database `afm_p65_perf` (dropped at the end) and a bucket `afm-p65-perf` on the LOCAL
    substitute (emptied and removed at the end); it refuses non-loopback endpoints;
  * starts its OWN API and worker processes with AFM_PROFILE=1 on a private port, with a private
    temp directory so scratch-file usage is measurable, and stops exactly those processes;
  * generates synthetic photographs (no real photos, nothing from any screenshot);
  * measures, per upload, on the client: initiate / bytes sent to storage / complete (or the single
    classic POST); on the server (from the AFM_PROFILE records): hashing, header inspection, canonical
    object creation, SQL, S3 requests and bytes; per process: CPU seconds and peak memory (RSS);
    the peak size of the scratch directory; and the time until every photo is ready (worker).
No number is estimated; every figure describes THIS machine, a loopback store and synthetic images.
"""

from __future__ import annotations

import argparse
import json
import os
import secrets
import shutil
import statistics
import subprocess
import sys
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

import httpx
import numpy as np
import psutil
from PIL import Image

DB = "afm_p65_perf"
BUCKET = "afm-p65-perf"
PORT = int(os.environ.get("AFM_P65_PORT", "8031"))
SIZE_CLASSES = {  # width, height, noise sigma (tuned so files look like phone / DSLR JPEGs)
    "12mp": (4000, 3000, 14.0),
    "24mp": (6000, 4000, 12.0),
    "3mp": (2000, 1500, 10.0),
}


def pct(values: list[float], q: float) -> float:
    if not values:
        return 0.0
    v = sorted(values)
    return v[min(len(v) - 1, round(q * (len(v) - 1)))]


def stats(values: list[float]) -> dict:
    return {
        "n": len(values),
        "sum": round(sum(values), 4),
        "mean": round(statistics.fmean(values), 4) if values else 0.0,
        "p50": round(pct(values, 0.5), 4),
        "p95": round(pct(values, 0.95), 4),
        "max": round(max(values), 4) if values else 0.0,
    }


# ---- synthetic photographs ---------------------------------------------------------------------
def make_photo(path: Path, cls: str, seed: int) -> int:
    w, h, sigma = SIZE_CLASSES[cls]
    rng = np.random.default_rng(seed)
    y, x = np.mgrid[0:h, 0:w].astype(np.float32)
    base = np.stack(
        [
            128 + 90 * np.sin(x / (w / 7) + seed) + 30 * np.sin(y / (h / 5)),
            128 + 80 * np.sin(y / (h / 6) - seed) + 40 * np.cos(x / (w / 11)),
            128 + 70 * np.sin((x + y) / (w / 4)),
        ],
        axis=-1,
    )
    for _ in range(25):  # a few flat "subjects" so it is not pure noise
        x0, y0 = int(rng.integers(0, w - 200)), int(rng.integers(0, h - 200))
        ww, hh = int(rng.integers(100, w // 4)), int(rng.integers(100, h // 4))
        base[y0 : y0 + hh, x0 : x0 + ww] += rng.integers(-60, 60, 3)
    base += rng.normal(0, sigma, base.shape).astype(np.float32)
    Image.fromarray(np.clip(base, 0, 255).astype(np.uint8)).save(path, "JPEG", quality=90)
    return path.stat().st_size


# ---- local services -----------------------------------------------------------------------------
def s3_config():
    """The local substitute's settings from .env.local (never printed), bucket replaced by ours."""
    from dataclasses import replace

    from app.storage.providers import PROFILES, _env, load_s3_config

    env = _env()
    cfg = load_s3_config(PROFILES["local_s3"], env)
    if cfg is None:
        sys.exit("the local S3 substitute is not configured (.env.local)")
    if not any(h in cfg.endpoint for h in ("127.0.0.1", "localhost", "[::1]")):
        sys.exit("refusing: the local S3 endpoint is not loopback")
    return replace(cfg, bucket=BUCKET)


def s3_client():
    import boto3

    cfg = s3_config()
    return boto3.client(
        "s3",
        endpoint_url=cfg.endpoint,
        region_name=cfg.region,
        aws_access_key_id=cfg.access_key_id,
        aws_secret_access_key=cfg.secret_access_key,
    )


def empty_and_remove_bucket() -> int:
    c = s3_client()
    removed = 0
    try:
        for page in c.get_paginator("list_object_versions").paginate(Bucket=BUCKET):
            objs = [
                {"Key": v["Key"], "VersionId": v["VersionId"]}
                for v in page.get("Versions", []) + page.get("DeleteMarkers", [])
            ]
            if objs:
                c.delete_objects(Bucket=BUCKET, Delete={"Objects": objs, "Quiet": True})
                removed += len(objs)
        c.delete_bucket(Bucket=BUCKET)
    except Exception as exc:  # noqa: BLE001 - e.g. the bucket was never created
        print(f"bucket cleanup note: {type(exc).__name__}", file=sys.stderr)
    return removed


def db_admin():
    from sqlalchemy import create_engine
    from sqlalchemy.engine import make_url

    from app.config import get_settings

    base = make_url(get_settings().database_url)
    return base, create_engine(base.set(database="postgres"), isolation_level="AUTOCOMMIT")


def recreate_db() -> str:
    from alembic.config import Config
    from sqlalchemy import text

    from alembic import command

    base, admin = db_admin()
    with admin.connect() as c:
        c.execute(text(f'DROP DATABASE IF EXISTS "{DB}" WITH (FORCE)'))
        c.execute(text(f'CREATE DATABASE "{DB}"'))
    admin.dispose()
    url = base.set(database=DB).render_as_string(hide_password=False)
    cfg = Config(str(BACKEND / "alembic.ini"))
    cfg.set_main_option("sqlalchemy.url", url.replace("%", "%%"))
    command.upgrade(cfg, "head")
    return url


def drop_db() -> None:
    from sqlalchemy import text

    _, admin = db_admin()
    with admin.connect() as c:
        c.execute(text(f'DROP DATABASE IF EXISTS "{DB}" WITH (FORCE)'))
    admin.dispose()


# ---- resource sampling ---------------------------------------------------------------------------
class Sampler(threading.Thread):
    """Every 100 ms: RSS of each process tree, and the byte size of the private scratch directory."""

    def __init__(self, procs: dict[str, psutil.Process], scratch: Path):
        super().__init__(daemon=True)
        self.procs, self.scratch = procs, scratch
        self.stop_flag = threading.Event()
        self.peak_rss = {k: 0 for k in procs}
        self.peak_scratch = 0
        self.peak_scratch_files = 0
        self.samples = 0

    @staticmethod
    def tree_rss(p: psutil.Process) -> int:
        total = 0
        try:
            for q in [p, *p.children(recursive=True)]:
                try:
                    total += q.memory_info().rss
                except psutil.Error:
                    pass
        except psutil.Error:
            pass
        return total

    def run(self) -> None:
        while not self.stop_flag.is_set():
            for k, p in self.procs.items():
                self.peak_rss[k] = max(self.peak_rss[k], self.tree_rss(p))
            size, n = 0, 0
            try:
                for f in self.scratch.iterdir():
                    try:
                        size += f.stat().st_size
                        n += 1
                    except OSError:
                        pass
            except OSError:
                pass
            self.peak_scratch = max(self.peak_scratch, size)
            self.peak_scratch_files = max(self.peak_scratch_files, n)
            self.samples += 1
            time.sleep(0.1)


def cpu_seconds(p: psutil.Process) -> float:
    total = 0.0
    try:
        for q in [p, *p.children(recursive=True)]:
            try:
                t = q.cpu_times()
                total += t.user + t.system
            except psutil.Error:
                pass
    except psutil.Error:
        pass
    return total


# ---- the run ------------------------------------------------------------------------------------
def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--mode", choices=["classic", "direct"], required=True)
    ap.add_argument("--provider", choices=["local", "local_s3"], required=True)
    ap.add_argument("--count", type=int, default=10)
    ap.add_argument("--size-class", choices=list(SIZE_CLASSES), default="12mp")
    ap.add_argument("--concurrency", type=int, default=2)
    ap.add_argument("--label", default="run")
    ap.add_argument("--face-search", action="store_true")
    ap.add_argument("--out", type=Path)
    ap.add_argument(
        "--keep-logs",
        type=Path,
        default=None,
        help="copy the raw per-request profile logs of this run into this folder",
    )
    ap.add_argument(
        "--image-cache",
        type=Path,
        default=Path(tempfile.gettempdir()) / "afm-p65-image-cache",
        help="synthetic photographs are generated once per size class and reused (not deleted)",
    )
    args = ap.parse_args()

    work = Path(tempfile.mkdtemp(prefix="afm-p65-"))
    scratch, storage_root = work / "tmp", work / "storage"
    images = args.image_cache / args.size_class
    for d in (scratch, storage_root, images):
        d.mkdir(parents=True, exist_ok=True)
    procs: list[subprocess.Popen] = []
    result: dict = {"label": args.label, "mode": args.mode, "provider": args.provider}
    try:
        t = time.perf_counter()
        sizes = [
            make_photo(images / f"p{i:04d}.jpg", args.size_class, 1000 + i)
            for i in range(args.count)
        ]
        result["generate_seconds"] = round(time.perf_counter() - t, 2)
        result["input"] = {
            "count": args.count,
            "size_class": args.size_class,
            "bytes_total": sum(sizes),
            "bytes_mean": round(statistics.fmean(sizes)),
            "bytes_min": min(sizes),
            "bytes_max": max(sizes),
        }

        url = recreate_db()
        env = {
            **os.environ,
            "AFM_DATABASE_URL": url,
            "AFM_STORAGE_ROOT": str(storage_root),
            "AFM_PROFILE": "1",
            "AFM_STORAGE_DEFAULT_PROVIDER": args.provider,
            "TMP": str(scratch),
            "TEMP": str(scratch),
            "AFM_ENV": "dev",
        }
        if args.provider == "local_s3":
            s3_config()
            s3_client().create_bucket(Bucket=BUCKET)
            env["AFM_STORAGE_LOCAL_S3_BUCKET"] = BUCKET
        py = sys.executable
        api_log, worker_log = work / "api.jsonl", work / "worker.jsonl"
        api = subprocess.Popen(
            [
                py,
                "-m",
                "uvicorn",
                "app.main:app",
                "--host",
                "127.0.0.1",
                "--port",
                str(PORT),
                "--log-level",
                "warning",
            ],
            cwd=BACKEND,
            env={**env, "AFM_PROFILE_LOG": str(api_log)},
        )
        worker = subprocess.Popen(
            [py, "-m", "app.worker"],
            cwd=BACKEND,
            env={**env, "AFM_PROFILE_LOG": str(worker_log)},
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        procs += [api, worker]
        base = f"http://127.0.0.1:{PORT}"
        for _ in range(100):
            try:
                if httpx.get(base + "/healthz", timeout=2).status_code == 200:
                    break
            except httpx.HTTPError:
                time.sleep(0.2)
        client = httpx.Client(base_url=base, timeout=300)
        client.post(
            "/api/auth/register",
            json={
                "email": f"perf-{secrets.token_hex(4)}@example.com",
                "password": secrets.token_urlsafe(14) + "Aa1!",
                "display_name": "Perf",
            },
        ).raise_for_status()
        event = client.post("/api/events", json={"name": "Perf event"}).json()
        if args.face_search:
            client.patch(f"/api/events/{event['id']}", json={"face_search_enabled": True})
        time.sleep(1.0)  # let both processes finish importing before the baseline reading

        ps = {"api": psutil.Process(api.pid), "worker": psutil.Process(worker.pid)}
        base_rss = {k: Sampler.tree_rss(p) for k, p in ps.items()}
        cpu0 = {k: cpu_seconds(p) for k, p in ps.items()}
        sampler = Sampler(ps, scratch)
        sampler.start()

        files = [images / f"p{i:04d}.jpg" for i in range(args.count)]
        per_file: list[dict] = []

        def classic(path: Path) -> dict:
            data = path.read_bytes()
            t0 = time.perf_counter()
            r = client.post(
                f"/api/events/{event['id']}/assets", files={"file": (path.name, data, "image/jpeg")}
            )
            r.raise_for_status()
            return {"post_seconds": time.perf_counter() - t0, "bytes": len(data)}

        def direct(path: Path) -> dict:
            data = path.read_bytes()
            t0 = time.perf_counter()
            r = client.post(
                f"/api/events/{event['id']}/uploads",
                json={"filename": path.name, "size": len(data), "content_type": "image/jpeg"},
                headers={"Idempotency-Key": secrets.token_hex(12)},
            )
            r.raise_for_status()
            sess = r.json()
            t1 = time.perf_counter()
            parts = 0
            if sess["mode"] == "single":
                u = sess["uploads"][0]
                httpx.put(
                    u["url"], content=data, headers=u["headers"], timeout=300
                ).raise_for_status()
                parts = 1
            else:
                part, count, per = sess["part_size"], sess["part_count"], sess["max_part_urls"]
                numbers = list(range(1, count + 1))
                for i in range(0, len(numbers), per):
                    urls = client.post(
                        f"/api/uploads/{sess['id']}/urls", json={"parts": numbers[i : i + per]}
                    )
                    urls.raise_for_status()
                    for u in urls.json()["uploads"]:
                        lo = (u["number"] - 1) * part
                        httpx.put(
                            u["url"],
                            content=data[lo : lo + u["size"]],
                            headers=u["headers"],
                            timeout=300,
                        ).raise_for_status()
                        parts += 1
            t2 = time.perf_counter()
            client.post(f"/api/uploads/{sess['id']}/complete").raise_for_status()
            t3 = time.perf_counter()
            return {
                "initiate_seconds": t1 - t0,
                "transfer_to_storage_seconds": t2 - t1,
                "complete_seconds": t3 - t2,
                "total_seconds": t3 - t0,
                "bytes": len(data),
                "parts": parts,
            }

        run = classic if args.mode == "classic" else direct
        t_start = time.perf_counter()
        with ThreadPoolExecutor(args.concurrency) as ex:
            per_file = list(ex.map(run, files))
        upload_wall = time.perf_counter() - t_start

        # wait for the worker
        t_proc = time.perf_counter()
        ready = 0
        deadline = time.time() + 1800
        while time.time() < deadline:
            counts = client.get(f"/api/events/{event['id']}/processing").json()["assets"]
            ready = counts.get("ready", 0)
            if ready + counts.get("failed", 0) + counts.get("quarantined", 0) >= args.count:
                break
            time.sleep(0.25)
        processing_wall = time.perf_counter() - t_proc
        time.sleep(0.5)
        sampler.stop_flag.set()
        sampler.join()
        cpu1 = {k: cpu_seconds(p) for k, p in ps.items()}

        # ---- server-side records -------------------------------------------------------------
        def load(path: Path) -> list[dict]:
            if not path.exists():
                return []
            return [
                json.loads(line)
                for line in path.read_text(encoding="utf-8").splitlines()
                if line.strip()
            ]

        def summarize(recs: list[dict]) -> dict:
            out: dict = {"records": len(recs)}
            stages: dict[str, list[float]] = {}
            counters: dict[str, list[float]] = {}
            for r in recs:
                for k, v in r["stages"].items():
                    stages.setdefault(k, []).append(v)
                for k, v in r["counters"].items():
                    counters.setdefault(k, []).append(v)
            out["total_seconds"] = stats([r["total_seconds"] for r in recs])
            out["thread_cpu_seconds"] = stats([r["thread_cpu_seconds"] for r in recs])
            out["stage_seconds"] = {k: stats(v) for k, v in sorted(stages.items())}
            out["counters_sum"] = {k: sum(v) for k, v in sorted(counters.items())}
            out["counters_per_record_mean"] = (
                {k: round(sum(v) / len(recs), 2) for k, v in sorted(counters.items())}
                if recs
                else {}
            )
            return out

        if args.keep_logs:
            args.keep_logs.mkdir(parents=True, exist_ok=True)
            for f in (api_log, worker_log):
                if f.exists():
                    shutil.copy(f, args.keep_logs / f"{args.label}-{f.name}")
        api_recs = load(api_log)
        worker_recs = [
            r
            for r in load(worker_log)
            if r["kind"] == "worker_job" and r["tags"].get("job_kind") == "process_asset"
        ]
        kind = "classic_upload" if args.mode == "classic" else "direct_finalize"
        result["server"] = {
            kind: summarize([r for r in api_recs if r["kind"] == kind]),
            "worker_process_asset": summarize(worker_recs),
        }
        total_in = sum(f["bytes"] for f in per_file)
        result["client"] = {
            "upload_wall_seconds": round(upload_wall, 3),
            "files_per_second": round(args.count / upload_wall, 3),
            "megabytes_per_second": round(total_in / upload_wall / 1e6, 3),
            "processing_wall_seconds_after_upload": round(processing_wall, 3),
            "photos_ready": ready,
            "end_to_end_seconds": round(upload_wall + processing_wall, 3),
            "per_request_seconds": {
                k: stats([f[k] for f in per_file]) for k in per_file[0] if k.endswith("seconds")
            },
        }
        result["resources"] = {
            "cpu_seconds": {k: round(cpu1[k] - cpu0[k], 2) for k in ps},
            "cpu_seconds_per_photo": {k: round((cpu1[k] - cpu0[k]) / args.count, 3) for k in ps},
            "peak_rss_mb": {k: round(v / 2**20, 1) for k, v in sampler.peak_rss.items()},
            "baseline_rss_mb": {k: round(v / 2**20, 1) for k, v in base_rss.items()},
            "peak_scratch_dir_mb": round(sampler.peak_scratch / 2**20, 1),
            "peak_scratch_files": sampler.peak_scratch_files,
            "sampler_samples": sampler.samples,
        }
        usage = client.get("/api/account/usage").json()["organizations"][0]
        result["stored_bytes"] = {
            k: usage[k]
            for k in ("original_bytes", "preview_bytes", "thumbnail_bytes", "photo_count")
        }
        result["note"] = (
            "Stages overlap: 'db' is the sum of SQL time and is also counted inside other stages. "
            "S3 request counts include only requests the application issued (not the browser/client PUT)."
        )
        print(json.dumps(result, indent=2))
        if args.out:
            args.out.write_text(json.dumps(result, indent=2), encoding="utf-8")
        return 0
    finally:
        for p in procs:  # only the processes THIS script started
            try:
                parent = psutil.Process(p.pid)
                for q in parent.children(recursive=True):
                    q.terminate()
                parent.terminate()
            except psutil.Error:
                pass
        time.sleep(1.0)
        try:
            drop_db()
        except Exception as exc:  # noqa: BLE001
            print("could not drop the database:", exc, file=sys.stderr)
        if args.provider == "local_s3":
            n = empty_and_remove_bucket()
            print(f"removed {n} object versions and the bucket {BUCKET}", file=sys.stderr)
        shutil.rmtree(work, ignore_errors=True)


if __name__ == "__main__":
    raise SystemExit(main())
