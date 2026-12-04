"""In-memory sliding-window rate limiter (stage 1).

Per-process state, no external infrastructure — sufficient for the modular
monolith's single API process. Keys are arbitrary strings (e.g. `ip:action`);
the clock is injectable for tests.
"""

import time
from collections.abc import Callable


class RateLimiter:
    def __init__(
        self,
        limit: int,
        window_seconds: float,
        *,
        now: Callable[[], float] = time.monotonic,
    ) -> None:
        if limit < 1:
            raise ValueError("limit must be positive")
        if window_seconds <= 0:
            raise ValueError("window_seconds must be positive")
        self._limit = limit
        self._window = window_seconds
        self._now = now
        self._hits: dict[str, list[float]] = {}

    def allow(self, key: str) -> bool:
        """Record a hit and report whether it is within the limit."""
        current = self._now()
        cutoff = current - self._window
        hits = [ts for ts in self._hits.get(key, []) if ts > cutoff]
        if len(hits) >= self._limit:
            self._hits[key] = hits
            return False
        hits.append(current)
        self._hits[key] = hits
        return True

    def reset(self) -> None:
        self._hits.clear()
