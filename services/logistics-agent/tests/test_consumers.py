import pytest
from lg_fakes import InMemoryDeliveryRepository
from logistics_app.consumers import build_order_ready_handler
from savora_common.events.bus import InMemoryEventBus


@pytest.mark.asyncio
async def test_order_ready_with_delivery_address_assigns_courier():
    repo = InMemoryDeliveryRepository()
    bus = InMemoryEventBus()
    handler = build_order_ready_handler(repo, bus)

    await handler({"store_id": "store-1", "order_id": "order-1", "delivery_address": "12 Elm St"})

    assert repo.deliveries["order-1"]["status"] == "assigned"
    assert repo.deliveries["order-1"]["courier_id"] is not None
    topic, payload = bus.published[0]
    assert topic == "delivery.events"
    assert payload["event_type"] == "delivery.assigned"


@pytest.mark.asyncio
async def test_order_ready_without_delivery_address_marks_ready_for_pickup():
    repo = InMemoryDeliveryRepository()
    bus = InMemoryEventBus()
    handler = build_order_ready_handler(repo, bus)

    await handler({"store_id": "store-1", "order_id": "order-2", "delivery_address": None})

    assert repo.deliveries["order-2"]["status"] == "ready_for_pickup"
    assert repo.deliveries["order-2"]["courier_id"] is None
    topic, payload = bus.published[0]
    assert topic == "delivery.events"
    assert payload["event_type"] == "delivery.status_changed"
    assert payload["status"] == "ready_for_pickup"
