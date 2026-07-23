"""Kafka consumer wiring: reacts to `orders.events` (specifically
`order.created`) to update the demand forecast and decrement prepared-item
inventory, auto-reordering from the supplier the moment a decrement crosses
the reorder point. This is the asynchronous half of Kitchen Ops -- the sync
half (tools.py) is what the Orchestrator/other agents call directly.

Inventory rows are matched to order line items by a SKU derived from the
menu item's name (see `sku_for`), matching how scripts/seed_db.py seeds
`inventory_items.sku`. A real deployment would carry a `menu_item_id` FK on
`inventory_items` directly; this stand-in avoids a schema/seed change for
this build-out and is called out here so it isn't mistaken for the intended
long-term design.
"""

from __future__ import annotations

import asyncio

import structlog
from savora_common.events.bus import EventBus
from savora_common.events.schemas import InventoryLow, OrderReady
from savora_common.guardrails.policy import GuardrailEngine

from kitchen_ops_app.forecasting import DemandForecastStore
from kitchen_ops_app.repository import InventoryRepository
from kitchen_ops_app.tools import build_tool_registry

logger = structlog.get_logger(__name__)

# A real system prices reorders from a live supplier catalog; this is a
# placeholder unit-cost so the auto-reorder guardrail has a dollar amount to
# evaluate against.
PLACEHOLDER_UNIT_COST = 3.0

# Kitchen Ops owns the created -> ready transition. A real kitchen display
# system would report "ready" when staff mark it so; this fixed delay
# simulates prep time for the demo/local build-out.
DEFAULT_PREP_SECONDS = 2.0


def sku_for(name: str) -> str:
    return name.lower().replace(" ", "_")


def build_order_created_handler(
    repo: InventoryRepository,
    forecast_store: DemandForecastStore,
    event_bus: EventBus,
    guardrails: GuardrailEngine,
    prep_seconds: float = DEFAULT_PREP_SECONDS,
):
    tools = build_tool_registry(repo, forecast_store, event_bus, guardrails)
    create_supplier_order = tools.get("create_supplier_order").handler

    async def handle(payload: dict) -> None:
        store_id = payload["store_id"]
        for item in payload.get("items", []):
            menu_item_id = item.get("menu_item_id")
            name = item.get("name", "")
            quantity = int(item.get("quantity", 1))

            if menu_item_id:
                await forecast_store.record_order(store_id, menu_item_id, quantity)

            inventory_item = await repo.get_inventory_item(store_id, sku_for(name))
            if inventory_item is None:
                logger.info("no_inventory_mapping_for_item", store_id=store_id, name=name)
                continue

            updated = await repo.adjust_quantity(inventory_item["id"], -quantity)
            logger.info(
                "inventory_decremented",
                store_id=store_id,
                sku=updated["sku"],
                qty_on_hand=updated["qty_on_hand"],
                reorder_point=updated["reorder_point"],
            )

            if float(updated["qty_on_hand"]) > float(updated["reorder_point"]):
                continue

            await event_bus.publish(
                "inventory.events",
                InventoryLow(
                    store_id=store_id,
                    inventory_item_id=updated["id"],
                    sku=updated["sku"],
                    qty_on_hand=float(updated["qty_on_hand"]),
                    reorder_point=float(updated["reorder_point"]),
                ),
            )

            reorder_qty = float(updated["reorder_qty"])
            result = await create_supplier_order(
                {
                    "store_id": store_id,
                    "inventory_item_id": updated["id"],
                    "qty": reorder_qty,
                    "cost": reorder_qty * PLACEHOLDER_UNIT_COST,
                }
            )
            logger.info(
                "auto_reorder_evaluated",
                store_id=store_id,
                inventory_item_id=updated["id"],
                allowed=result.ok,
                requires_human=result.requires_human,
            )

        if prep_seconds > 0:
            await asyncio.sleep(prep_seconds)

        await event_bus.publish(
            "orders.events",
            OrderReady(
                store_id=store_id,
                order_id=payload["order_id"],
                delivery_address=payload.get("delivery_address"),
            ),
        )
        logger.info("order_marked_ready", store_id=store_id, order_id=payload["order_id"])

    return handle
