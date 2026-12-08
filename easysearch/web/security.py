"""Small, process-local sliding-window rate limiter."""
from __future__ import annotations

import math
import threading
import time
from collections import OrderedDict, deque


class SlidingWindowRateLimiter:
    """Thread-safe limiter with bounded client state and monotonic time."""

    def __init__(self, max_clients: int = 10_000) -> None:
        self.max_clients = max(1, int(max_clients))
        self._buckets: OrderedDict[str, deque[float]] = OrderedDict()
        self._lock = threading.Lock()

    def check(
        self,
        key: str,
        *,
        limit: int,
        window_seconds: int,
        now: float | None = None,
    ) -> tuple[bool, int, int]:
        """Return (allowed, remaining, retry_after_seconds)."""
        limit = max(1, int(limit))
        window = max(1, int(window_seconds))
        current = time.monotonic() if now is None else float(now)
        cutoff = current - window
        with self._lock:
            bucket = self._buckets.pop(key, deque())
            while bucket and bucket[0] <= cutoff:
                bucket.popleft()
            if len(bucket) >= limit:
                retry_after = max(1, math.ceil(bucket[0] + window - current))
                self._buckets[key] = bucket
                return False, 0, retry_after
            bucket.append(current)
            self._buckets[key] = bucket
            while len(self._buckets) > self.max_clients:
                self._buckets.popitem(last=False)
            return True, max(0, limit - len(bucket)), 0
