import fakeredis.aioredis
import pytest
from pp_fakes import FakeKitchenOpsClient
from pricing_promo_app.promotions import PromotionStore
from pricing_promo_app.tools import build_tool_registry


def make_promotion_store() -> PromotionStore:
    fake = fakeredis.aioredis.FakeRedis(decode_responses=True)
    return PromotionStore(redis_url="redis://unused", redis_client=fake)


@pytest.mark.asyncio
async def test_get_price_off_peak_no_promo_is_base_amount():
    registry = build_tool_registry(make_promotion_store(), FakeKitchenOpsClient())
    result = await registry.get("get_price").handler({"store_id": "store-1", "base_amount": 100.0})
    assert result.ok
    assert result.data["final_amount"] == 100.0
    assert result.data["discount_amount"] == 0.0


@pytest.mark.asyncio
async def test_create_promotion_within_band_succeeds():
    registry = build_tool_registry(make_promotion_store(), FakeKitchenOpsClient())
    result = await registry.get("create_promotion").handler(
        {"store_id": "store-1", "description": "10% off", "discount_pct": 10.0, "reason": "slow tuesday"}
    )
    assert result.ok
    assert result.data["discount_pct"] == 10.0


@pytest.mark.asyncio
async def test_create_promotion_outside_band_requires_human():
    registry = build_tool_registry(make_promotion_store(), FakeKitchenOpsClient())
    # 80% off => multiplier 0.2, outside the default [0.5, 1.3] band
    result = await registry.get("create_promotion").handler(
        {"store_id": "store-1", "description": "80% off", "discount_pct": 80.0, "reason": "clearing shelves"}
    )
    assert not result.ok
    assert result.requires_human


@pytest.mark.asyncio
async def test_list_active_promotions_reflects_created_promotion():
    promotion_store = make_promotion_store()
    registry = build_tool_registry(promotion_store, FakeKitchenOpsClient())
    await registry.get("create_promotion").handler(
        {"store_id": "store-1", "description": "10% off", "discount_pct": 10.0, "reason": "slow tuesday"}
    )
    result = await registry.get("list_active_promotions").handler({"store_id": "store-1"})
    assert result.ok
    assert len(result.data["promotions"]) == 1


@pytest.mark.asyncio
async def test_evaluate_waste_risk_creates_promotion_for_at_risk_item():
    kitchen_ops = FakeKitchenOpsClient(
        near_expiry_items=[
            {
                "id": "inv-1",
                "sku": "salmon",
                "name": "Grilled Salmon",
                "qty_on_hand": 5.0,
                "use_by_date": "2026-07-25",
            }
        ]
    )
    promotion_store = make_promotion_store()
    registry = build_tool_registry(promotion_store, kitchen_ops)

    result = await registry.get("evaluate_waste_risk").handler({"store_id": "store-1"})
    assert result.ok
    assert len(result.data["at_risk_items"]) == 1
    assert len(result.data["promotions_created"]) == 1

    active = await promotion_store.list_active("store-1")
    assert len(active) == 1
    assert "salmon" in active[0]["reason"]


@pytest.mark.asyncio
async def test_evaluate_waste_risk_skips_zero_stock_items():
    kitchen_ops = FakeKitchenOpsClient(
        near_expiry_items=[
            {
                "id": "inv-1",
                "sku": "salmon",
                "name": "Grilled Salmon",
                "qty_on_hand": 0.0,
                "use_by_date": "2026-07-25",
            }
        ]
    )
    registry = build_tool_registry(make_promotion_store(), kitchen_ops)
    result = await registry.get("evaluate_waste_risk").handler({"store_id": "store-1"})
    assert result.data["promotions_created"] == []
