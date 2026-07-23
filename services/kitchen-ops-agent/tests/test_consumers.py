import fakeredis.aioredis
import pytest
from kitchen_ops_app.consumers import build_order_created_handler
from kitchen_ops_app.forecasting import DemandForecastStore
from ko_fakes import InMemoryInventoryRepository
from savora_common.events.bus import InMemoryEventBus
from savora_common.guardrails.policy import GuardrailEngine


def make_forecast_store() -> DemandForecastStore:
    fake = fakeredis.aioredis.FakeRedis(decode_responses=True)
    return DemandForecastStore(redis_url="redis://unused", redis_client=fake)


def event_types(bus: InMemoryEventBus) -> list[str]:
    return [payload["event_type"] for _, payload in bus.published]


@pytest.mark.asyncio
async def test_order_created_decrements_inventory_without_crossing_threshold():
    repo = InMemoryInventoryRepository()
    repo.seed(
        {
            "id": "inv-1",
            "store_id": "store-1",
            "sku": "margherita_pizza",
            "name": "Margherita Pizza",
            "qty_on_hand": 40,
            "reorder_point": 10,
            "reorder_qty": 50,
            "use_by_date": None,
        }
    )
    bus = InMemoryEventBus()
    handler = build_order_created_handler(repo, make_forecast_store(), bus, GuardrailEngine(), prep_seconds=0)

    await handler(
        {
            "store_id": "store-1",
            "order_id": "order-1",
            "items": [{"menu_item_id": "item-1", "name": "Margherita Pizza", "quantity": 2}],
        }
    )

    assert repo.items["inv-1"]["qty_on_hand"] == 38
    # still well above reorder point -- the only event is the ready transition
    assert event_types(bus) == ["order.ready"]


@pytest.mark.asyncio
async def test_order_created_crossing_reorder_point_triggers_low_inventory_and_auto_reorder():
    repo = InMemoryInventoryRepository()
    repo.seed(
        {
            "id": "inv-1",
            "store_id": "store-1",
            "sku": "margherita_pizza",
            "name": "Margherita Pizza",
            "qty_on_hand": 12,
            "reorder_point": 10,
            "reorder_qty": 50,
            "use_by_date": None,
        }
    )
    bus = InMemoryEventBus()
    handler = build_order_created_handler(repo, make_forecast_store(), bus, GuardrailEngine(), prep_seconds=0)

    await handler(
        {
            "store_id": "store-1",
            "order_id": "order-2",
            "items": [{"menu_item_id": "item-1", "name": "Margherita Pizza", "quantity": 5}],
        }
    )

    assert repo.items["inv-1"]["qty_on_hand"] == 7
    types = event_types(bus)
    assert "inventory.low" in types
    # 50 units * $3.00 placeholder cost = $150, under the $500 auto-submit limit
    assert "supplier_order.placed" in types
    assert "order.ready" in types
    assert len(repo.supplier_orders) == 1
    assert repo.supplier_orders[0]["status"] == "submitted"


@pytest.mark.asyncio
async def test_order_created_ignores_items_without_inventory_mapping_but_still_marks_ready():
    repo = InMemoryInventoryRepository()
    bus = InMemoryEventBus()
    handler = build_order_created_handler(repo, make_forecast_store(), bus, GuardrailEngine(), prep_seconds=0)

    await handler(
        {
            "store_id": "store-1",
            "order_id": "order-3",
            "items": [{"menu_item_id": "item-x", "name": "Unknown Dish", "quantity": 1}],
        }
    )

    assert event_types(bus) == ["order.ready"]


@pytest.mark.asyncio
async def test_order_ready_carries_delivery_address_through():
    repo = InMemoryInventoryRepository()
    bus = InMemoryEventBus()
    handler = build_order_created_handler(repo, make_forecast_store(), bus, GuardrailEngine(), prep_seconds=0)

    await handler(
        {
            "store_id": "store-1",
            "order_id": "order-4",
            "delivery_address": "12 Elm St",
            "items": [],
        }
    )

    _, payload = bus.published[0]
    assert payload["event_type"] == "order.ready"
    assert payload["delivery_address"] == "12 Elm St"
