"""End-to-end choreography test: a guest places an order through the Guest
Experience Agent's `place_order` tool, and -- via a single shared
(in-memory) event bus standing in for Kafka -- that cascades through Kitchen
Ops (inventory decrement, forecast update, ready transition) and Logistics
(courier assignment) with no direct calls between those services' code.
This is the behavior the architecture diagram in docs/ARCHITECTURE.md
describes; this test proves the wiring actually produces it.
"""

from __future__ import annotations

import fakeredis.aioredis
import pytest
from ge_fakes import FakePricingClient, InMemoryMenuRepository
from guest_experience_app.tools import build_tool_registry as build_guest_experience_registry
from kitchen_ops_app.consumers import build_order_created_handler
from kitchen_ops_app.forecasting import DemandForecastStore
from ko_fakes import InMemoryInventoryRepository
from lg_fakes import InMemoryDeliveryRepository
from logistics_app.consumers import build_order_ready_handler
from savora_common.events.bus import InMemoryEventBus
from savora_common.guardrails.policy import GuardrailEngine


def make_forecast_store() -> DemandForecastStore:
    fake = fakeredis.aioredis.FakeRedis(decode_responses=True)
    return DemandForecastStore(redis_url="redis://unused", redis_client=fake)


@pytest.mark.asyncio
async def test_order_flows_through_kitchen_ops_to_logistics():
    bus = InMemoryEventBus()
    guardrails = GuardrailEngine()

    # -- Guest Experience: menu + place_order --
    menu_repo = InMemoryMenuRepository()
    menu_repo.seed_menu_item(
        {
            "id": "item-1",
            "store_id": "store-1",
            "name": "Margherita Pizza",
            "description": "Tomato, mozzarella, basil",
            "base_price": 14.0,
            "allergens": ["gluten", "dairy"],
            "calories": 780,
            "is_available": True,
        }
    )
    guest_experience_tools = build_guest_experience_registry(menu_repo, bus, FakePricingClient())

    # -- Kitchen Ops: inventory for that same dish, wired to react to orders.events --
    inventory_repo = InMemoryInventoryRepository()
    inventory_repo.seed(
        {
            "id": "inv-1",
            "store_id": "store-1",
            "sku": "margherita_pizza",
            "name": "Margherita Pizza",
            "qty_on_hand": 5,
            "reorder_point": 10,
            "reorder_qty": 50,
            "use_by_date": None,
        }
    )
    order_created_handler = build_order_created_handler(
        inventory_repo, make_forecast_store(), bus, guardrails, prep_seconds=0
    )

    async def kitchen_ops_dispatch(payload: dict) -> None:
        if payload.get("event_type") == "order.created":
            await order_created_handler(payload)

    await bus.subscribe(["orders.events"], group_id="kitchen-ops-agent", handler=kitchen_ops_dispatch)

    # -- Logistics: wired to react to the order.ready that Kitchen Ops produces --
    delivery_repo = InMemoryDeliveryRepository()
    order_ready_handler = build_order_ready_handler(delivery_repo, bus)

    async def logistics_dispatch(payload: dict) -> None:
        if payload.get("event_type") == "order.ready":
            await order_ready_handler(payload)

    await bus.subscribe(["orders.events"], group_id="logistics-agent", handler=logistics_dispatch)

    # -- Act: place the order (this is the only direct call in the test) --
    result = await guest_experience_tools.get("place_order").handler(
        {
            "store_id": "store-1",
            "customer_id": "cust-1",
            "channel": "web",
            "delivery_address": "12 Elm St",
            "items": [{"menu_item_id": "item-1", "quantity": 2}],
        }
    )

    # -- Assert: the whole chain ran off of that one call --
    assert result.ok
    order_id = result.data["order_id"]

    # Kitchen Ops: inventory decremented by 2, crossed the reorder point (5 -> 3),
    # triggering a low-inventory event and an auto-approved supplier reorder.
    assert inventory_repo.items["inv-1"]["qty_on_hand"] == 3
    assert len(inventory_repo.supplier_orders) == 1

    # Logistics: courier assigned off the order.ready Kitchen Ops published.
    delivery = delivery_repo.deliveries[order_id]
    assert delivery["status"] == "assigned"
    assert delivery["courier_id"] is not None

    topics_in_order = [topic for topic, _ in bus.published]
    assert topics_in_order[0] == "orders.events"  # order.created
    event_types = [payload["event_type"] for _, payload in bus.published]
    assert event_types == [
        "order.created",
        "inventory.low",
        "supplier_order.placed",
        "order.ready",
        "delivery.assigned",
    ]


@pytest.mark.asyncio
async def test_pickup_order_skips_courier_assignment():
    bus = InMemoryEventBus()
    guardrails = GuardrailEngine()

    menu_repo = InMemoryMenuRepository()
    menu_repo.seed_menu_item(
        {
            "id": "item-1",
            "store_id": "store-1",
            "name": "Pad Thai",
            "description": "Rice noodles, peanuts",
            "base_price": 13.5,
            "allergens": ["peanut"],
            "calories": 640,
            "is_available": True,
        }
    )
    guest_experience_tools = build_guest_experience_registry(menu_repo, bus, FakePricingClient())

    inventory_repo = InMemoryInventoryRepository()
    inventory_repo.seed(
        {
            "id": "inv-1",
            "store_id": "store-1",
            "sku": "pad_thai",
            "name": "Pad Thai",
            "qty_on_hand": 40,
            "reorder_point": 10,
            "reorder_qty": 50,
            "use_by_date": None,
        }
    )
    order_created_handler = build_order_created_handler(
        inventory_repo, make_forecast_store(), bus, guardrails, prep_seconds=0
    )

    async def kitchen_ops_dispatch(payload: dict) -> None:
        if payload.get("event_type") == "order.created":
            await order_created_handler(payload)

    await bus.subscribe(["orders.events"], group_id="kitchen-ops-agent", handler=kitchen_ops_dispatch)

    delivery_repo = InMemoryDeliveryRepository()
    order_ready_handler = build_order_ready_handler(delivery_repo, bus)

    async def logistics_dispatch(payload: dict) -> None:
        if payload.get("event_type") == "order.ready":
            await order_ready_handler(payload)

    await bus.subscribe(["orders.events"], group_id="logistics-agent", handler=logistics_dispatch)

    result = await guest_experience_tools.get("place_order").handler(
        {
            "store_id": "store-1",
            "channel": "pos",  # in-store order, no delivery_address
            "items": [{"menu_item_id": "item-1", "quantity": 1}],
        }
    )

    assert result.ok
    order_id = result.data["order_id"]
    delivery = delivery_repo.deliveries[order_id]
    assert delivery["status"] == "ready_for_pickup"
    assert delivery["courier_id"] is None
