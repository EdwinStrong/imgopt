from __future__ import annotations

from threading import Lock
from time import time

from imgopt.application.ports import RateLimitDecision


class InMemoryRateLimiter:
    def __init__(self) -> None:
        self._windows: dict[str, tuple[int, int]] = {}
        self._lock = Lock()

    def hit(self, *, subject: str, limit: int, window_seconds: int) -> RateLimitDecision:
        now = int(time())
        window_start = now - (now % window_seconds)
        with self._lock:
            stored_start, count = self._windows.get(subject, (window_start, 0))
            if stored_start != window_start:
                stored_start, count = window_start, 0
            count += 1
            self._windows[subject] = (stored_start, count)
        return RateLimitDecision(
            allowed=count <= limit,
            remaining=max(limit - count, 0),
            retry_after=max(window_start + window_seconds - now, 1),
        )
