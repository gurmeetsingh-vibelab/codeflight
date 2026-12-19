"""Isolated pytest fixtures for payment webhook tests."""

from __future__ import annotations

import pytest

from payments.idempotency import IdempotencyStore
from payments.processor import PaymentWebhookProcessor


@pytest.fixture
def processor() -> PaymentWebhookProcessor:
    return PaymentWebhookProcessor(store=IdempotencyStore())
