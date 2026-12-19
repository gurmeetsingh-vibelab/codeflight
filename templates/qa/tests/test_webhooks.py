"""Baseline webhook test suite covering idempotency and boundary validation."""

from __future__ import annotations

import pytest

from payments.processor import InvalidAmountError, PaymentWebhookProcessor, WebhookEvent


@pytest.mark.asyncio
async def test_duplicate_webhook_is_ignored(processor: PaymentWebhookProcessor) -> None:
    evt = WebhookEvent(event_id="evt_100", customer_id="cus_1", amount_cents=5000)
    assert await processor.handle_webhook(evt) is True
    assert await processor.handle_webhook(evt) is False
    assert len(processor.ledger) == 1


@pytest.mark.asyncio
async def test_non_positive_amount_rejected(processor: PaymentWebhookProcessor) -> None:
    evt = WebhookEvent(event_id="evt_101", customer_id="cus_1", amount_cents=0)
    with pytest.raises(InvalidAmountError):
        await processor.handle_webhook(evt)
