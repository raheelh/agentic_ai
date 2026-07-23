import fakeredis.aioredis
import pytest
from pricing_promo_app.consumers import build_inventory_near_expiry_handler
from pricing_promo_app.promotions import PromotionStore
from savora_common.guardrails.policy import GuardrailEngine


def make_promotion_store() -> PromotionStore:
    fake = fakeredis.aioredis.FakeRedis(decode_responses=True)
    return PromotionStore(redis_url="redis://unused", redis_client=fake)


@pytest.mark.asyncio
async def test_near_expiry_event_creates_promotion():
    promotion_store = make_promotion_store()
    handler = build_inventory_near_expiry_handler(promotion_store, GuardrailEngine())

    await handler(
        {
            "store_id": "store-1",
            "inventory_item_id": "inv-1",
            "sku": "salmon",
            "qty_on_hand": 5.0,
            "use_by_date": "2026-07-25",
        }
    )

    active = await promotion_store.list_active("store-1")
    assert len(active) == 1
    assert "salmon" in active[0]["description"]


@pytest.mark.asyncio
async def test_near_expiry_event_with_zero_stock_is_ignored():
    promotion_store = make_promotion_store()
    handler = build_inventory_near_expiry_handler(promotion_store, GuardrailEngine())

    await handler({"store_id": "store-1", "inventory_item_id": "inv-1", "sku": "salmon", "qty_on_hand": 0})

    active = await promotion_store.list_active("store-1")
    assert active == []
