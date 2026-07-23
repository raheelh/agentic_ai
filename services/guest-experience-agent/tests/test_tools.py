import pytest
from ge_fakes import FakePricingClient, InMemoryMenuRepository
from guest_experience_app.tools import build_tool_registry
from savora_common.events.bus import InMemoryEventBus


def make_repo() -> InMemoryMenuRepository:
    repo = InMemoryMenuRepository()
    repo.seed_menu_item(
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
    repo.seed_menu_item(
        {
            "id": "item-2",
            "store_id": "store-1",
            "name": "Pad Thai",
            "description": "Rice noodles, peanuts, tofu",
            "base_price": 13.5,
            "allergens": ["peanut", "egg", "soy"],
            "calories": 640,
            "is_available": True,
        }
    )
    repo.seed_customer(
        {"id": "cust-1", "email": "a@example.com", "loyalty_tier": "gold", "allergy_profile": ["peanut"]}
    )
    repo.seed_customer(
        {"id": "cust-2", "email": "b@example.com", "loyalty_tier": "standard", "allergy_profile": []}
    )
    return repo


@pytest.mark.asyncio
async def test_search_menu_finds_matching_item():
    registry = build_tool_registry(make_repo(), InMemoryEventBus(), FakePricingClient())
    result = await registry.get("search_menu").handler({"store_id": "store-1", "query": "pizza"})
    assert result.ok
    assert result.data["items"][0]["name"] == "Margherita Pizza"


@pytest.mark.asyncio
async def test_place_order_happy_path_publishes_event_and_computes_total():
    bus = InMemoryEventBus()
    registry = build_tool_registry(make_repo(), bus, FakePricingClient(discount_amount=2.0))

    result = await registry.get("place_order").handler(
        {
            "store_id": "store-1",
            "customer_id": "cust-2",
            "channel": "web",
            "items": [{"menu_item_id": "item-1", "quantity": 2}],
        }
    )
    assert result.ok
    assert result.data["subtotal"] == 28.0
    assert result.data["discount_total"] == 2.0
    assert result.data["total"] == 26.0
    assert len(bus.published) == 1
    topic, payload = bus.published[0]
    assert topic == "orders.events"
    assert payload["event_type"] == "order.created"
    assert payload["total"] == 26.0


@pytest.mark.asyncio
async def test_place_order_with_unconfirmed_allergen_conflict_requires_human():
    registry = build_tool_registry(make_repo(), InMemoryEventBus(), FakePricingClient())

    result = await registry.get("place_order").handler(
        {
            "store_id": "store-1",
            "customer_id": "cust-1",  # allergic to peanut
            "channel": "web",
            "items": [{"menu_item_id": "item-2", "quantity": 1}],  # Pad Thai contains peanut
        }
    )
    assert not result.ok
    assert result.requires_human


@pytest.mark.asyncio
async def test_place_order_with_confirmed_allergen_conflict_succeeds():
    registry = build_tool_registry(make_repo(), InMemoryEventBus(), FakePricingClient())

    result = await registry.get("place_order").handler(
        {
            "store_id": "store-1",
            "customer_id": "cust-1",
            "channel": "web",
            "items": [{"menu_item_id": "item-2", "quantity": 1}],
            "guest_confirmed_allergens": True,
        }
    )
    assert result.ok
    assert not result.requires_human


@pytest.mark.asyncio
async def test_place_order_rejects_unknown_item():
    registry = build_tool_registry(make_repo(), InMemoryEventBus(), FakePricingClient())
    result = await registry.get("place_order").handler(
        {
            "store_id": "store-1",
            "channel": "web",
            "items": [{"menu_item_id": "does-not-exist", "quantity": 1}],
        }
    )
    assert not result.ok
    assert "not found" in result.data["error"]


@pytest.mark.asyncio
async def test_make_reservation_creates_confirmed_reservation():
    registry = build_tool_registry(make_repo(), InMemoryEventBus(), FakePricingClient())
    result = await registry.get("make_reservation").handler(
        {"store_id": "store-1", "customer_id": "cust-2", "party_time": "2026-08-01T19:00:00", "party_size": 4}
    )
    assert result.ok
    assert result.data["status"] == "confirmed"


@pytest.mark.asyncio
async def test_get_active_promos_forwards_to_pricing_client():
    pricing = FakePricingClient(promotions=[{"description": "10% off pizzas after 8pm"}])
    registry = build_tool_registry(make_repo(), InMemoryEventBus(), pricing)
    result = await registry.get("get_active_promos").handler({"store_id": "store-1"})
    assert result.ok
    assert result.data["promotions"][0]["description"] == "10% off pizzas after 8pm"
    assert pricing.calls[0][0] == "/tools/list_active_promotions"


@pytest.mark.asyncio
async def test_suggest_upsell_excludes_current_items():
    registry = build_tool_registry(make_repo(), InMemoryEventBus(), FakePricingClient())
    result = await registry.get("suggest_upsell").handler(
        {"store_id": "store-1", "current_item_ids": ["item-1"]}
    )
    assert result.ok
    ids = [s["id"] for s in result.data["suggestions"]]
    assert "item-1" not in ids
    assert "item-2" in ids
