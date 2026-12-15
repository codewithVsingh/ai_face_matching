"""Optional stage timing for performance investigations (Phase 6.5).

**Off unless the process is started with `AFM_PROFILE=1`.** When it is off every helper here is a
no-op (one boolean test), nothing is logged and no hook is installed, so production behaviour is
unchanged. When it is on, a *record* is opened around one unit of work (a classic upload, a direct
upload's `complete`, one worker job). Inside it:

* `stage("name")` accumulates wall-clock seconds per stage (`hash`, `decode`, `canonical_put`, ...);
* every SQL statement adds to `db_statements` / `db_seconds` (SQLAlchemy cursor hooks);
* every S3 request adds to `s3_requests` / `s3_<Operation>` and, where the size is known, to
  `s3_bytes_out` (request bodies) and `s3_bytes_in` (response bodies);
* `add_bytes("name", n)` counts bytes the application itself moved (e.g. the scratch file).

When the record closes it is written as ONE JSON line to the `afm.profile` logger (the profiling
harness points it at a file with `AFM_PROFILE_LOG`). Nothing in a record is user data: only the
record kind, a short tag, counters and timings.
"""

from __future__ import annotations

import contextvars
import json
import logging
import os
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

ENABLED = os.environ.get("AFM_PROFILE") == "1"
log = logging.getLogger("afm.profile")
_current: contextvars.ContextVar[dict[str, Any] | None] = contextvars.ContextVar(
    "afm_profile_record", default=None
)
_write_lock = threading.Lock()
_sink: logging.Handler | None = None


def _ensure_sink() -> None:
    global _sink
    path = os.environ.get("AFM_PROFILE_LOG")
    if _sink is not None or not path:
        return
    with _write_lock:  # two first requests in two threads must not each add a handler
        if _sink is not None:
            return
        handler = logging.FileHandler(path, encoding="utf-8")
        handler.setFormatter(logging.Formatter("%(message)s"))
        log.addHandler(handler)
        log.setLevel(logging.INFO)
        log.propagate = False
        _sink = handler


@contextmanager
def record(kind: str, **tags: Any) -> Iterator[dict[str, Any] | None]:
    """Open a record for one unit of work. Nested calls join the outer record."""
    if not ENABLED or _current.get() is not None:
        yield _current.get() if ENABLED else None
        return
    _ensure_sink()
    rec: dict[str, Any] = {"kind": kind, "tags": tags, "stages": {}, "counters": {}}
    token = _current.set(rec)
    t0 = time.perf_counter()
    cpu0 = time.thread_time()
    try:
        yield rec
    finally:
        rec["total_seconds"] = round(time.perf_counter() - t0, 6)
        rec["thread_cpu_seconds"] = round(time.thread_time() - cpu0, 6)
        _current.reset(token)
        rec["stages"] = {k: round(v, 6) for k, v in rec["stages"].items()}
        with _write_lock:
            log.info(json.dumps(rec, separators=(",", ":")))


@contextmanager
def stage(name: str) -> Iterator[None]:
    rec = _current.get() if ENABLED else None
    if rec is None:
        yield
        return
    t = time.perf_counter()
    try:
        yield
    finally:
        rec["stages"][name] = rec["stages"].get(name, 0.0) + (time.perf_counter() - t)


def lap() -> float:
    """A timestamp for `lap_to` (0.0 and free when profiling is off)."""
    return time.perf_counter() if ENABLED else 0.0


def lap_to(name: str, since: float) -> float:
    """Add the time since `since` to stage `name`; returns a fresh timestamp for the next stage.
    Lets straight-line code be measured without re-indenting it."""
    if not ENABLED:
        return 0.0
    now = time.perf_counter()
    add_seconds(name, now - since)
    return now


def add_seconds(name: str, seconds: float) -> None:
    """Accumulate time measured by the caller (for a stage that is interleaved with others)."""
    rec = _current.get() if ENABLED else None
    if rec is not None:
        rec["stages"][name] = rec["stages"].get(name, 0.0) + seconds


def add_bytes(name: str, n: int) -> None:
    count(name, n)


def count(name: str, n: int = 1) -> None:
    rec = _current.get() if ENABLED else None
    if rec is not None:
        rec["counters"][name] = rec["counters"].get(name, 0) + n


# ---- hooks (installed once, only when enabled) --------------------------------------------------
def _install_db_hooks() -> None:
    from sqlalchemy import event
    from sqlalchemy.engine import Engine

    @event.listens_for(Engine, "before_cursor_execute")
    def _before(conn, cursor, statement, parameters, context, executemany):
        context._afm_t0 = time.perf_counter()

    @event.listens_for(Engine, "after_cursor_execute")
    def _after(conn, cursor, statement, parameters, context, executemany):
        rec = _current.get()
        if rec is not None:
            c = rec["counters"]
            c["db_statements"] = c.get("db_statements", 0) + 1
            rec["stages"]["db"] = rec["stages"].get("db", 0.0) + (
                time.perf_counter() - getattr(context, "_afm_t0", time.perf_counter())
            )


def hook_s3_client(client: Any) -> None:
    """Count the requests a boto3 client makes and the bytes it sends/receives (no-op when off)."""
    if not ENABLED:
        return

    def before(model, params, **_kw):
        rec = _current.get()
        if rec is None:
            return
        c = rec["counters"]
        c["s3_requests"] = c.get("s3_requests", 0) + 1
        key = f"s3_{model.name}"
        c[key] = c.get(key, 0) + 1
        size = 0
        try:
            size = int(params.get("headers", {}).get("Content-Length") or 0)
            if not size:
                body = params.get("body")
                size = len(body) if body is not None and hasattr(body, "__len__") else 0
        except (TypeError, ValueError):
            size = 0
        if size:
            c["s3_bytes_out"] = c.get("s3_bytes_out", 0) + size

    def after(model, parsed, **_kw):
        rec = _current.get()
        if rec is None or not isinstance(parsed, dict):
            return
        n = parsed.get("ContentLength") if model.name == "GetObject" else 0
        if n:
            rec["counters"]["s3_bytes_in"] = rec["counters"].get("s3_bytes_in", 0) + int(n)

    client.meta.events.register("before-call.s3", before)
    client.meta.events.register("after-call.s3", after)


if ENABLED:
    _install_db_hooks()
