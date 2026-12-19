"""Async inventory reservation ledger with per-SKU lock safety."""

from __future__ import annotations

import asyncio

from fulfillment.cache import InventoryCache


class OutOfStockError(Exception):
    """Raised when requested quantity exceeds available inventory."""


class InventoryLedger:
    """Thread/coroutine-safe inventory ledger backed by an availability cache."""

    def __init__(self, initial_stock: dict[tuple[str, str], int]) -> None:
        self._stock: dict[tuple[str, str], int] = dict(initial_stock)
        self._locks: dict[tuple[str, str], asyncio.Lock] = {}
        self.cache = InventoryCache()

    def _lock_for(self, warehouse_id: str, sku: str) -> asyncio.Lock:
        key = (warehouse_id, sku)
        if key not in self._locks:
            self._locks[key] = asyncio.Lock()
        return self._locks[key]

    async def get_available(self, warehouse_id: str, sku: str) -> int:
        cached = self.cache.get(warehouse_id, sku)
        if cached is not None:
            return cached
        qty = self._stock.get((warehouse_id, sku), 0)
        self.cache.set(warehouse_id, sku, qty)
        return qty

    async def reserve(self, warehouse_id: str, sku: str, qty: int) -> int:
        if qty <= 0:
            raise ValueError("Quantity must be positive")
        async with self._lock_for(warehouse_id, sku):
            current = self._stock.get((warehouse_id, sku), 0)
            # Simulate async ledger I/O boundary
            await asyncio.sleep(0)
            if current < qty:
                raise OutOfStockError(f"Insufficient stock for {sku} in {warehouse_id}")
            remaining = current - qty
            self._stock[(warehouse_id, sku)] = remaining
            self.cache.invalidate(warehouse_id, sku)
            return remaining

    async def release(self, warehouse_id: str, sku: str, qty: int) -> int:
        if qty <= 0:
            raise ValueError("Quantity must be positive")
        async with self._lock_for(warehouse_id, sku):
            current = self._stock.get((warehouse_id, sku), 0)
            updated = current + qty
            self._stock[(warehouse_id, sku)] = updated
            self.cache.invalidate(warehouse_id, sku)
            return updated
