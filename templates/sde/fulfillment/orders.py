"""Order fulfillment service coordinating reservations and cancellations."""

from __future__ import annotations

from dataclasses import dataclass
from uuid import uuid4

from fulfillment.inventory import InventoryLedger


@dataclass
class Order:
    order_id: str
    warehouse_id: str
    sku: str
    qty: int
    status: str = "CONFIRMED"


class OrderService:
    """High-level order placement and cancellation workflow."""

    def __init__(self, ledger: InventoryLedger) -> None:
        self.ledger = ledger
        self.orders: dict[str, Order] = {}

    async def create_order(self, warehouse_id: str, sku: str, qty: int) -> Order:
        await self.ledger.reserve(warehouse_id, sku, qty)
        order = Order(order_id=str(uuid4()), warehouse_id=warehouse_id, sku=sku, qty=qty)
        self.orders[order.order_id] = order
        return order

    async def cancel_order(self, order_id: str) -> Order:
        order = self.orders[order_id]
        if order.status == "CANCELLED":
            return order
        await self.ledger.release(order.warehouse_id, order.sku, order.qty)
        order.status = "CANCELLED"
        return order
