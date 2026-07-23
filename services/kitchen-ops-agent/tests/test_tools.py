import fakeredis.aioredis
import pytest
from kitchen_ops_app.forecasting import DemandForecastStore
from kitchen_ops_app.tools import build_tool_registry
from ko_fakes import InMemoryInventoryRepository
from savora_common.events.bus import InMemoryEventBus


def make_repo() -> InMemoryInventoryRepository:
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
    return repo


def make_forecast_store() -> DemandForecastStore:
    fake = fakeredis.aioredis.FakeRedis(decode_responses=True)
    return DemandForecastStore(redis_url="redis://unused", redis_client=fake)


@pytest.mark.asyncio
async def test_check_inventory_returns_item():
    registry = build_tool_registry(make_repo(), make_forecast_store(), InMemoryEventBus())
    result = await registry.get("check_inventory").handler({"store_id": "store-1", "sku": "margherita_pizza"})
    assert result.ok
    assert result.data["qty_on_hand"] == 40


@pytest.mark.asyncio
async def test_check_inventory_missing_item():
    registry = build_tool_registry(make_repo(), make_forecast_store(), InMemoryEventBus())
    result = await registry.get("check_inventory").handler({"store_id": "store-1", "sku": "does-not-exist"})
    assert not result.ok


@pytest.mark.asyncio
async def test_forecast_demand_with_no_history_is_zero():
    registry = build_tool_registry(make_repo(), make_forecast_store(), InMemoryEventBus())
    result = await registry.get("forecast_demand").handler({"store_id": "store-1", "menu_item_id": "item-1"})
    assert result.ok
    assert result.data["expected_quantity"] == 0.0
    assert result.data["confidence"] == "none"


@pytest.mark.asyncio
async def test_forecast_demand_reflects_recorded_orders():
    forecast_store = make_forecast_store()
    for _ in range(5):
        await forecast_store.record_order("store-1", "item-1", 4)

    registry = build_tool_registry(make_repo(), forecast_store, InMemoryEventBus())
    result = await registry.get("forecast_demand").handler({"store_id": "store-1", "menu_item_id": "item-1"})
    assert result.ok
    assert result.data["expected_quantity"] > 0


@pytest.mark.asyncio
async def test_create_supplier_order_below_limit_auto_approved_and_publishes_event():
    bus = InMemoryEventBus()
    repo = make_repo()
    repo.items["inv-1"]["qty_on_hand"] = 5  # below reorder_point of 10
    registry = build_tool_registry(repo, make_forecast_store(), bus)

    result = await registry.get("create_supplier_order").handler(
        {"store_id": "store-1", "inventory_item_id": "inv-1", "qty": 50, "cost": 200.0}
    )
    assert result.ok
    assert not result.requires_human
    assert result.data["status"] == "submitted"
    assert len(bus.published) == 1
    assert bus.published[0][1]["event_type"] == "supplier_order.placed"


@pytest.mark.asyncio
async def test_create_supplier_order_above_limit_when_not_below_reorder_point_needs_human():
    repo = make_repo()
    repo.items["inv-1"]["qty_on_hand"] = 100  # well above reorder_point of 10
    registry = build_tool_registry(repo, make_forecast_store(), InMemoryEventBus())

    result = await registry.get("create_supplier_order").handler(
        {"store_id": "store-1", "inventory_item_id": "inv-1", "qty": 50, "cost": 200.0}
    )
    assert not result.ok
    assert result.requires_human
    assert result.data["status"] == "pending_approval"


@pytest.mark.asyncio
async def test_create_supplier_order_unknown_item():
    registry = build_tool_registry(make_repo(), make_forecast_store(), InMemoryEventBus())
    result = await registry.get("create_supplier_order").handler(
        {"store_id": "store-1", "inventory_item_id": "nope", "qty": 1, "cost": 1.0}
    )
    assert not result.ok
