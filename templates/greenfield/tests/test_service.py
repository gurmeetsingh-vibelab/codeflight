"""Starter tests for the greenfield sliding-window RateLimiter."""

from __future__ import annotations

import pytest
from starter_app.service import RateLimiter


def test_rate_limiter_allows_within_quota_and_blocks_excess() -> None:
    limiter = RateLimiter(max_requests=2, window_seconds=10.0)
    d1 = limiter.check("client-a", now_sec=1.0)
    d2 = limiter.check("client-a", now_sec=2.0)
    d3 = limiter.check("client-a", now_sec=3.0)

    assert d1.allowed is True and d1.remaining == 1
    assert d2.allowed is True and d2.remaining == 0
    assert d3.allowed is False and d3.remaining == 0
    assert d3.reset_after_sec == pytest.approx(8.0)


def test_rate_limiter_recovers_after_window_and_reset() -> None:
    limiter = RateLimiter(max_requests=1, window_seconds=5.0)
    assert limiter.check("client-a", now_sec=0.0).allowed is True
    assert limiter.check("client-a", now_sec=2.0).allowed is False
    assert limiter.check("client-a", now_sec=5.0).allowed is True
    limiter.reset("client-a")
    assert limiter.check("client-a", now_sec=5.5).allowed is True
