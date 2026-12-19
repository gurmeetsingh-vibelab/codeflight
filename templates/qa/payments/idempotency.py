"""Idempotency store preventing duplicate payment webhook charges."""

from __future__ import annotations


class IdempotencyStore:
    """Tracks processed webhook event IDs."""

    def __init__(self) -> None:
        self._seen: set[str] = set()

    def is_duplicate(self, event_id: str) -> bool:
        return event_id in self._seen

    def mark_processed(self, event_id: str) -> None:
        self._seen.add(event_id)
