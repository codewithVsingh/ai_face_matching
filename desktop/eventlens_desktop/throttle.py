"""Bandwidth control and active hours."""

from __future__ import annotations

import threading
import time
from collections.abc import Callable
from datetime import datetime


class Throttle:
    """A token bucket. `rate_kbps` is kilobytes per second (0 = unlimited); the burst is one second."""

    def __init__(
        self,
        rate_kbps: int = 0,
        *,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
    ):
        self._clock, self._sleep = clock, sleep
        self._lock = threading.Lock()
        self._rate = max(0, int(rate_kbps)) * 1024
        self._tokens = float(self._rate)
        self._last = clock()

    @property
    def rate_kbps(self) -> int:
        return self._rate // 1024

    def set_rate(self, rate_kbps: int) -> None:
        with self._lock:
            self._rate = max(0, int(rate_kbps)) * 1024
            self._tokens = min(self._tokens, float(self._rate))
            self._last = self._clock()

    def acquire(self, n: int, should_stop: Callable[[], bool] = lambda: False) -> None:
        """Block until `n` bytes may be sent. Returns early (without spending) when told to stop."""
        while not should_stop():
            with self._lock:
                rate = self._rate
                if rate == 0:
                    return
                now = self._clock()
                self._tokens = min(float(rate), self._tokens + (now - self._last) * rate)
                self._last = now
                need = min(n, rate)  # one chunk can never need more than a second's worth
                if self._tokens >= need:
                    self._tokens -= need
                    return
                wait = (need - self._tokens) / rate
            self._sleep(max(0.002, min(wait, 0.25)))


def parse_hhmm(text: str) -> int:
    h, m = text.split(":")
    return int(h) * 60 + int(m)


def within_active_hours(cfg: dict | None, now: datetime | None = None) -> bool:
    """cfg = {"enabled": bool, "start": "HH:MM", "end": "HH:MM"}. A window may cross midnight."""
    if not cfg or not cfg.get("enabled"):
        return True
    now = now or datetime.now()
    cur = now.hour * 60 + now.minute
    start, end = parse_hhmm(cfg["start"]), parse_hhmm(cfg["end"])
    if start == end:
        return True
    return start <= cur < end if start < end else (cur >= start or cur < end)
