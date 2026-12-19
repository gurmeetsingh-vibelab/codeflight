"""Async payment webhook processor."""

from __future__ import annotations

from dataclasses import dataclass

from payments.idempotency import IdempotencyStore


class InvalidAmountError(ValueError):
    """Raised when a webhook carries a non-positive charge/refund amount."""


@dataclass
class WebhookEvent:
    event_id: str
    customer_id: str
    amount_cents: int


class PaymentWebhookProcessor:
    """Processes incoming payment webhooks with idempotency and amount validation."""

    def __init__(self, store: IdempotencyStore) -> None:
        self.store = store
        self.ledger: list[tuple[str, int]] = []

    async def handle_webhook(self, event: WebhookEvent) -> bool:
        if event.amount_cents <= 0:
            raise InvalidAmountError("Webhook amount_cents must be positive")
        if self.store.is_duplicate(event.event_id):
            return False
        self.store.mark_processed(event.event_id)
        self.ledger.append((event.customer_id, event.amount_cents))
        return True
