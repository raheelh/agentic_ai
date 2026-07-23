import pytest
from savora_common.events.bus import InMemoryEventBus
from savora_common.events.schemas import OrderCreated


@pytest.mark.asyncio
async def test_in_memory_bus_publish_subscribe():
    bus = InMemoryEventBus()
    received = []

    async def handler(payload: dict) -> None:
        received.append(payload)

    await bus.subscribe(["orders.events"], group_id="kitchen-ops-test", handler=handler)

    event = OrderCreated(
        store_id="store-1",
        order_id="order-123",
        channel="web",
        items=[{"menu_item_id": "m1", "quantity": 2}],
        total=24.5,
    )
    await bus.publish("orders.events", event)

    assert len(received) == 1
    assert received[0]["order_id"] == "order-123"
    assert received[0]["event_type"] == "order.created"
    assert bus.published[0][0] == "orders.events"


@pytest.mark.asyncio
async def test_in_memory_bus_ignores_unsubscribed_topics():
    bus = InMemoryEventBus()
    received = []

    async def handler(payload: dict) -> None:
        received.append(payload)

    await bus.subscribe(["inventory.events"], group_id="g1", handler=handler)

    event = OrderCreated(store_id="store-1", order_id="o1", channel="pos", items=[], total=0)
    await bus.publish("orders.events", event)

    assert received == []


def test_event_schema_version_present():
    event = OrderCreated(store_id="s1", order_id="o1", channel="kiosk", items=[], total=10.0)
    assert event.schema_version == 1
    assert event.event_id
    assert event.occurred_at is not None
