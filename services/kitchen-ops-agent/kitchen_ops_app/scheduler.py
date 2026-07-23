"""Background loop that periodically scans every store's inventory for
items nearing their use-by date and publishes `inventory.near_expiry` so
Pricing & Promotions can react with a markdown before the stock is wasted.

A real deployment would likely run this as a Kubernetes CronJob hitting a
dedicated endpoint rather than an in-process asyncio loop, so it doesn't
duplicate work across horizontally-scaled replicas; kept as a lightweight
in-process loop here to keep the local/demo footprint to one moving part.
See docs/RUNBOOK.md for the tradeoff.
"""

from __future__ import annotations

import asyncio

import structlog
from savora_common.events.bus import EventBus
from savora_common.events.schemas import InventoryNearExpiry

from kitchen_ops_app.repository import InventoryRepository

logger = structlog.get_logger(__name__)


async def near_expiry_scan_loop(
    repo: InventoryRepository, event_bus: EventBus, interval_seconds: int = 3600
) -> None:
    while True:
        try:
            await _scan_once(repo, event_bus)
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("near_expiry_scan_failed")
        await asyncio.sleep(interval_seconds)


async def _scan_once(repo: InventoryRepository, event_bus: EventBus) -> None:
    store_ids = await repo.list_store_ids()
    for store_id in store_ids:
        items = await repo.list_near_expiry(store_id, within_days=3)
        for item in items:
            if float(item["qty_on_hand"]) <= 0:
                continue
            await event_bus.publish(
                "inventory.events",
                InventoryNearExpiry(
                    store_id=store_id,
                    inventory_item_id=item["id"],
                    sku=item["sku"],
                    qty_on_hand=float(item["qty_on_hand"]),
                    use_by_date=str(item["use_by_date"]),
                ),
            )
        if items:
            logger.info("near_expiry_scan", store_id=store_id, item_count=len(items))
