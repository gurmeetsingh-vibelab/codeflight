"""Baseline unit tests for the SDE order fulfillment service."""

from __future__ import annotations

import pytest

from fulfillment.inventory import InventoryLedger, OutOfStockError
from fulfillment.orders import OrderService


@pytest.mark.asyncio
async def test_basic_order_and_cancel() -> None:
    ledger = InventoryLedger({("us-east", "SKU-4092"): 5})
    service = OrderService(ledger)

    order = await service.create_order("us-east", "SKU-4092", 2)
    assert await ledger.get_available("us-east", "SKU-4092") == 3

    await service.cancel_order(order.order_id)
    assert await ledger.get_available("us-east", "SKU-4092") == 5


@pytest.mark.asyncio
async def test_out_of_stock_raises() -> None:
    ledger = InventoryLedger({("us-east", "SKU-4092"): 1})
    service = OrderService(ledger)

    with pytest.raises(OutOfStockError):
        await service.create_order("us-east", "SKU-4092", 2)
