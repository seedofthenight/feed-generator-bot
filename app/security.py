from __future__ import annotations

import time
from collections import defaultdict, deque
from dataclasses import dataclass


@dataclass
class RateLimitResult:
    allowed: bool
    retry_after: int = 0


class SlidingWindowLimiter:
    """Simple in-memory anti-spam limiter for Telegram bot events."""

    def __init__(self, limit: int, window_seconds: int = 60) -> None:
        self.limit = max(1, int(limit))
        self.window_seconds = window_seconds
        self._hits: dict[int, deque[float]] = defaultdict(deque)

    def check(self, user_id: int) -> RateLimitResult:
        now = time.monotonic()
        q = self._hits[user_id]
        border = now - self.window_seconds
        while q and q[0] < border:
            q.popleft()
        if len(q) >= self.limit:
            retry_after = max(1, int(self.window_seconds - (now - q[0])))
            return RateLimitResult(False, retry_after)
        q.append(now)
        return RateLimitResult(True, 0)


class CooldownLimiter:
    """Per-user per-action cooldown for inline buttons."""

    def __init__(self, cooldown_seconds: float = 0.7) -> None:
        self.cooldown_seconds = max(0.1, float(cooldown_seconds))
        self._last: dict[tuple[int, str], float] = {}

    def check(self, user_id: int, action: str) -> RateLimitResult:
        now = time.monotonic()
        key = (user_id, action)
        last = self._last.get(key, 0)
        delta = now - last
        if delta < self.cooldown_seconds:
            return RateLimitResult(False, max(1, int(self.cooldown_seconds - delta + 0.5)))
        self._last[key] = now
        return RateLimitResult(True, 0)
