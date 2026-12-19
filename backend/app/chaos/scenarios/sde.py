"""SDE Chaos Scenario: async concurrency race condition + stale cache invalidation."""

from __future__ import annotations

from pathlib import Path

from app.chaos.base import ChaosInjectionOutput
from app.schemas.common import RoleTrack
from app.schemas.incident import (
    GroundTruthIncident,
    HiddenTestCommand,
    IncidentTicket,
    InjectedDefect,
    SocraticHintTier,
)

HIDDEN_SDE_TEST = '''"""Hidden Plane A verification suite for SDE track."""

from __future__ import annotations

import asyncio
import pytest

from fulfillment.inventory import InventoryLedger, OutOfStockError
from fulfillment.orders import OrderService


@pytest.mark.asyncio
async def test_concurrent_reservations_never_oversell() -> None:
    ledger = InventoryLedger({("us-east", "SKU-4092"): 5})
    service = OrderService(ledger)

    async def attempt() -> bool:
        try:
            await service.create_order("us-east", "SKU-4092", 1)
            return True
        except OutOfStockError:
            return False

    results = await asyncio.gather(*(attempt() for _ in range(25)))
    assert sum(results) == 5, f"Expected exactly 5 confirmed orders, got {sum(results)}"
    assert await ledger.get_available("us-east", "SKU-4092") == 0


@pytest.mark.asyncio
async def test_cache_invalidates_after_cancellation() -> None:
    ledger = InventoryLedger({("us-east", "SKU-4092"): 5})
    service = OrderService(ledger)

    assert await ledger.get_available("us-east", "SKU-4092") == 5
    order = await service.create_order("us-east", "SKU-4092", 3)
    assert await ledger.get_available("us-east", "SKU-4092") == 2
    await service.cancel_order(order.order_id)
    assert await ledger.get_available("us-east", "SKU-4092") == 5
'''


class SdeChaosScenario:
    """Injects check-then-act race condition and missing cache invalidation."""

    track: RoleTrack = "sde"

    def inject(self, session_id: str, repo_dir: Path) -> ChaosInjectionOutput:
        inv_path = repo_dir / "fulfillment" / "inventory.py"
        original = inv_path.read_text(encoding="utf-8")

        # Defect 1: Drop lock around check-then-act across await asyncio.sleep(0)
        mutated = original.replace(
            "        async with self._lock_for(warehouse_id, sku):\n"
            "            current = self._stock.get((warehouse_id, sku), 0)\n"
            "            # Simulate async ledger I/O boundary\n"
            "            await asyncio.sleep(0)\n"
            "            if current < qty:\n"
            "                raise OutOfStockError(f\"Insufficient stock for {sku} in {warehouse_id}\")\n"
            "            remaining = current - qty\n"
            "            self._stock[(warehouse_id, sku)] = remaining\n"
            "            self.cache.invalidate(warehouse_id, sku)\n"
            "            return remaining",
            "        current = self._stock.get((warehouse_id, sku), 0)\n"
            "        # Simulate async ledger I/O boundary\n"
            "        await asyncio.sleep(0)\n"
            "        if current < qty:\n"
            "            raise OutOfStockError(f\"Insufficient stock for {sku} in {warehouse_id}\")\n"
            "        remaining = current - qty\n"
            "        self._stock[(warehouse_id, sku)] = remaining\n"
            "        self.cache.invalidate(warehouse_id, sku)\n"
            "        return remaining",
        )
        # Defect 2: Omit cache invalidation on release()
        mutated = mutated.replace(
            "            self._stock[(warehouse_id, sku)] = updated\n"
            "            self.cache.invalidate(warehouse_id, sku)\n"
            "            return updated",
            "            self._stock[(warehouse_id, sku)] = updated\n"
            "            return updated",
        )
        inv_path.write_text(mutated, encoding="utf-8")

        ground_truth = GroundTruthIncident(
            session_id=session_id,
            role_track="sde",
            defect_count=2,
            defects=[
                InjectedDefect(
                    category="concurrency_race_condition",
                    affected_files=["fulfillment/inventory.py"],
                    affected_symbols=["InventoryLedger.reserve"],
                    symptom_description="Concurrent reservations read stale stock before awaiting I/O and oversell SKU.",
                    why_not_syntax_error="Valid async Python; passes sequential unit tests but fails under concurrent gather.",
                ),
                InjectedDefect(
                    category="stale_cache_invalidation",
                    affected_files=["fulfillment/inventory.py"],
                    affected_symbols=["InventoryLedger.release"],
                    symptom_description="Cancelled orders restore stock in _stock but leave stale cached availability.",
                    why_not_syntax_error="Valid Python; only fails when availability cache is warmed prior to cancel_order.",
                ),
            ],
            root_cause_summary=(
                "InventoryLedger.reserve performs a non-atomic check-then-act across an async yield "
                "without acquiring the per-(warehouse, sku) asyncio.Lock, allowing concurrent checkout "
                "requests to oversell. Additionally, InventoryLedger.release updates _stock without "
                "invalidating InventoryCache, returning stale stock counts after cancellations."
            ),
            expected_diagnostic_sequence=[
                "Run existing pytest suite and observe sequential tests pass.",
                "Inspect app/orders.py, app/inventory.py, and app/cache.py to trace reservation and cancellation flows.",
                "Write a concurrent reproduction test using asyncio.gather and warm-cache cancellation test.",
                "Restore per-SKU asyncio.Lock in reserve() and cache.invalidate() in release(), then re-verify.",
            ],
            canonical_fix_summary=(
                "Wrap the read-yield-write sequence in InventoryLedger.reserve with self._lock_for(warehouse_id, sku) "
                "and call self.cache.invalidate(warehouse_id, sku) inside InventoryLedger.release."
            ),
            hidden_verification_commands=[
                HiddenTestCommand(
                    test_id="sde_hidden_concurrency_and_cache",
                    description="Verify 25 concurrent reservations never oversell and cancellation invalidates cache.",
                    command=["python", "-m", "pytest", "-q", "hidden_verification_suite/test_hidden_sde.py"],
                    timeout_seconds=30,
                    weight=1.0,
                    must_pass=True,
                )
            ],
            socratic_hint_ladder=[
                SocraticHintTier(
                    level=1,
                    focus_area="Reproducing production load",
                    guidance="The baseline tests only run one order at a time. Think about what happens during a flash sale when 20+ coroutines call create_order simultaneously.",
                    guiding_questions=["What happens across an await boundary when multiple coroutines read the same dict entry?"],
                ),
                SocraticHintTier(
                    level=2,
                    focus_area="Locking & cache lifecycle",
                    guidance="Compare how reserve() and release() interact with both _locks and self.cache.",
                    guiding_questions=["Is _lock_for() actually being used in reserve()?", "What does get_available() return if the cache was populated before cancel_order()?"],
                ),
                SocraticHintTier(
                    level=3,
                    focus_area="Pinpointing the fix",
                    guidance="Ensure the entire check-yield-decrement critical section in reserve() is protected by the per-SKU lock, and invalidate the cache whenever stock changes in release().",
                    guiding_questions=["How can you write a test that proves both concurrency safety and cache freshness?"],
                ),
            ],
            incident_ticket=IncidentTicket(
                ticket_id="PD-4092",
                source="PAGERDUTY",
                severity="SEV1",
                title="Flash-sale oversold SKU-4092 by 14 units & stale availability after cancellations",
                environment="production-us-east",
                observed_symptoms=[
                    "During a 10-second flash sale burst, 19 orders were confirmed for SKU-4092 despite only 5 units in stock.",
                    "Customer support reports that cancelling an order does not restore available stock on the storefront API when recently queried.",
                ],
                reproduction_clues=[
                    "Single-request unit tests in tests/test_orders.py still pass.",
                    "Issue only reproduces under concurrent async checkout bursts and warmed cache reads.",
                ],
                acceptance_criteria=[
                    "Concurrent reservations must never exceed initial stock.",
                    "Cancelling an order must immediately reflect restored stock in get_available().",
                    "All baseline tests continue to pass.",
                ],
            ),
        )
        return ChaosInjectionOutput(
            ground_truth=ground_truth,
            hidden_suite_files={"test_hidden_sde.py": HIDDEN_SDE_TEST},
        )
