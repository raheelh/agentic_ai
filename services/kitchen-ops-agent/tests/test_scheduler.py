import pytest
from kitchen_ops_app.scheduler import _scan_once
from ko_fakes import InMemoryInventoryRepository
from savora_common.events.bus import InMemoryEventBus


@pytest.mark.asyncio
async def test_scan_publishes_near_expiry_for_items_with_stock():
    repo = InMemoryInventoryRepository()
    repo.seed(
        {
            "id": "inv-1",
            "store_id": "store-1",
            "sku": "salmon",
            "name": "Grilled Salmon",
            "qty_on_hand": 10,
            "reorder_point": 5,
            "reorder_qty": 20,
            "use_by_date": "2026-07-25",
        }
    )
    bus = InMemoryEventBus()

    await _scan_once(repo, bus)

    assert len(bus.published) == 1
    topic, payload = bus.published[0]
    assert topic == "inventory.events"
    assert payload["event_type"] == "inventory.near_expiry"
    assert payload["sku"] == "salmon"


@pytest.mark.asyncio
async def test_scan_skips_items_with_zero_stock():
    repo = InMemoryInventoryRepository()
    repo.seed(
        {
            "id": "inv-1",
            "store_id": "store-1",
            "sku": "salmon",
            "name": "Grilled Salmon",
            "qty_on_hand": 0,
            "reorder_point": 5,
            "reorder_qty": 20,
            "use_by_date": "2026-07-25",
        }
    )
    bus = InMemoryEventBus()

    await _scan_once(repo, bus)

    assert bus.published == []
