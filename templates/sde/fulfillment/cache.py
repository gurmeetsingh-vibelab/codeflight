"""In-memory TTL availability cache keyed by (warehouse_id, sku)."""

from __future__ import annotations


class InventoryCache:
    """Caches available stock counts per warehouse and SKU."""

    def __init__(self) -> None:
        self._store: dict[str, int] = {}

    @staticmethod
    def _key(warehouse_id: str, sku: str) -> str:
        return f"{warehouse_id}:{sku}"

    def get(self, warehouse_id: str, sku: str) -> int | None:
        return self._store.get(self._key(warehouse_id, sku))

    def set(self, warehouse_id: str, sku: str, available: int) -> None:
        self._store[self._key(warehouse_id, sku)] = available

    def invalidate(self, warehouse_id: str, sku: str) -> None:
        self._store.pop(self._key(warehouse_id, sku), None)
