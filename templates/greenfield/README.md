# Greenfield Project Scaffold — Sliding-Window Rate Limiter

Implement a deterministic, zero-dependency per-client sliding-window rate limiter in `starter_app/service.py` along with unit tests in `tests/`.

## Specification
1. Export `RateLimitDecision(allowed: bool, remaining: int, reset_after_sec: float)` and `RateLimiter(max_requests: int, window_seconds: float)` from `starter_app.service`.
2. `RateLimiter.__init__` must raise `ValueError` if `max_requests <= 0` or `window_seconds <= 0`.
3. `RateLimiter.check(client_id: str, now_sec: float) -> RateLimitDecision`:
   - Evict timestamps strictly outside the sliding window (`ts <= now_sec - window_seconds`).
   - If the client has fewer than `max_requests` recorded requests in the window, record `now_sec` and return `RateLimitDecision(allowed=True, remaining=max_requests - count, reset_after_sec=0.0)`.
   - Otherwise, do NOT record the rejected attempt and return `RateLimitDecision(allowed=False, remaining=0, reset_after_sec=max(0.0, (oldest_ts + window_seconds) - now_sec))`.
4. `RateLimiter.reset(client_id: str) -> None` clears recorded quota history for that client.
5. Add clean pytest tests under `tests/` validating quota enforcement, per-client isolation, window expiration, and invalid config handling.
