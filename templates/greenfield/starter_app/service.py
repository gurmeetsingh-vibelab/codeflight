"""Deterministic per-client sliding-window API rate limiter."""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass


@dataclass(frozen=True)
class RateLimitDecision:
    """Outcome of a single rate-limit evaluation."""

    allowed: bool
    remaining: int
    reset_after_sec: float


class RateLimiter:
    """Enforces at most `max_requests` per `window_seconds` for each client_id."""

    def __init__(self, max_requests: int, window_seconds: float) -> None:
        if max_requests <= 0:
            raise ValueError("max_requests must be greater than zero")
        if window_seconds <= 0:
            raise ValueError("window_seconds must be greater than zero")
        self.max_requests = int(max_requests)
        self.window_seconds = float(window_seconds)
        self._history: dict[str, deque[float]] = {}

    def check(self, client_id: str, now_sec: float) -> RateLimitDecision:
        """Evaluate whether `client_id` is allowed to make a request at `now_sec`."""
        now = float(now_sec)
        cutoff = now - self.window_seconds
        timestamps = self._history.setdefault(client_id, deque())
        while timestamps and timestamps[0] <= cutoff:
            timestamps.popleft()

        if len(timestamps) < self.max_requests:
            timestamps.append(now)
            return RateLimitDecision(
                allowed=True,
                remaining=self.max_requests - len(timestamps),
                reset_after_sec=0.0,
            )

        reset_after = max(0.0, (timestamps[0] + self.window_seconds) - now)
        return RateLimitDecision(
            allowed=False,
            remaining=0,
            reset_after_sec=reset_after,
        )

    def reset(self, client_id: str) -> None:
        """Clear stored request timestamps for `client_id`."""
        self._history.pop(client_id, None)
