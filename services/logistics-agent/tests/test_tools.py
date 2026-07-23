import pytest
from lg_fakes import InMemoryDeliveryRepository
from logistics_app.tools import build_tool_registry


@pytest.mark.asyncio
async def test_predict_eta_tool():
    registry = build_tool_registry(InMemoryDeliveryRepository())
    result = await registry.get("predict_eta").handler({"delivery_address": "12 Elm St"})
    assert result.ok
    assert result.data["eta_minutes"] > 0


@pytest.mark.asyncio
async def test_assign_courier_creates_delivery_record():
    repo = InMemoryDeliveryRepository()
    registry = build_tool_registry(repo)
    result = await registry.get("assign_courier").handler(
        {"order_id": "order-1", "delivery_address": "12 Elm St"}
    )
    assert result.ok
    assert result.data["courier_id"].startswith("courier-")
    assert repo.deliveries["order-1"]["status"] == "assigned"


@pytest.mark.asyncio
async def test_assign_courier_rejects_empty_address():
    registry = build_tool_registry(InMemoryDeliveryRepository())
    result = await registry.get("assign_courier").handler({"order_id": "order-1", "delivery_address": ""})
    assert not result.ok


@pytest.mark.asyncio
async def test_update_delivery_status_happy_path():
    repo = InMemoryDeliveryRepository()
    registry = build_tool_registry(repo)
    await registry.get("assign_courier").handler({"order_id": "order-1", "delivery_address": "12 Elm St"})

    result = await registry.get("update_delivery_status").handler(
        {"order_id": "order-1", "status": "delivered"}
    )
    assert result.ok
    assert repo.deliveries["order-1"]["status"] == "delivered"


@pytest.mark.asyncio
async def test_update_delivery_status_unknown_order():
    registry = build_tool_registry(InMemoryDeliveryRepository())
    result = await registry.get("update_delivery_status").handler({"order_id": "nope", "status": "delivered"})
    assert not result.ok
