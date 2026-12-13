"""Failed-login throttle (brute-force protection).

In-memory and per-process: fine for a single API process in development. For multiple API
processes or a real deployment move the counters to the database or a shared store (Phase 7).
"""

from __future__ import annotations

import threading
import time
from collections import defaultdict, deque


class FailureLimiter:
    def __init__(self, max_failures: int, window_seconds: int) -> None:
        self.max_failures = max_failures
        self.window = window_seconds
        self._hits: dict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def _prune(self, key: str, now: float) -> deque[float]:
        q = self._hits[key]
        while q and now - q[0] > self.window:
            q.popleft()
        return q

    def blocked(self, key: str) -> bool:
        with self._lock:
            return len(self._prune(key, time.monotonic())) >= self.max_failures

    def record_failure(self, key: str) -> None:
        with self._lock:
            now = time.monotonic()
            self._prune(key, now).append(now)

    def clear(self, key: str) -> None:
        with self._lock:
            self._hits.pop(key, None)

    def reset(self) -> None:
        with self._lock:
            self._hits.clear()


login_limiter = FailureLimiter(max_failures=5, window_seconds=15 * 60)
# Guest side. All are counters of events inside a sliding window ("failures" for entry, plain hits
# for searches), in memory and per process, like login_limiter.
guest_entry_limiter = FailureLimiter(max_failures=20, window_seconds=15 * 60)  # per client IP
grant_password_limiter = FailureLimiter(max_failures=10, window_seconds=15 * 60)  # per grant
search_limiter = FailureLimiter(max_failures=60, window_seconds=60 * 60)  # per client IP


def reset_all() -> None:
    for lim in (login_limiter, guest_entry_limiter, grant_password_limiter, search_limiter):
        lim.reset()
