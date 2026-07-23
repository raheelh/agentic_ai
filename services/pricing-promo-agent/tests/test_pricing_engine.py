from datetime import UTC, datetime

import fakeredis.aioredis
import pytest
from pricing_promo_app.pricing_engine import compute_multiplier, peak_multiplier
from pricing_promo_app.promotions import PromotionStore


def make_store() -> PromotionStore:
    fake = fakeredis.aioredis.FakeRedis(decode_responses=True)
    return PromotionStore(redis_url="redis://unused", redis_client=fake)


def test_peak_multiplier_during_dinner_rush():
    dinner = datetime(2026, 7, 23, 19, 0, tzinfo=UTC)
    assert peak_multiplier(dinner) == 1.15


def test_peak_multiplier_off_peak():
    quiet = datetime(2026, 7, 23, 15, 0, tzinfo=UTC)
    assert peak_multiplier(quiet) == 1.0


@pytest.mark.asyncio
async def test_compute_multiplier_with_no_promotions_is_just_surge():
    store = make_store()
    off_peak = datetime(2026, 7, 23, 15, 0, tzinfo=UTC)
    result = await compute_multiplier("store-1", store, now=off_peak)
    assert result["multiplier"] == 1.0
    assert result["active_promotion_count"] == 0


@pytest.mark.asyncio
async def test_compute_multiplier_blends_surge_and_active_discount():
    store = make_store()
    await store.create(store_id="store-1", description="20% off", discount_pct=20.0, reason="waste")
    dinner = datetime(2026, 7, 23, 19, 0, tzinfo=UTC)

    result = await compute_multiplier("store-1", store, now=dinner)
    # 1.15 surge * (1 - 0.20) discount = 0.92
    assert result["multiplier"] == pytest.approx(0.92, abs=1e-6)
    assert result["active_promotion_count"] == 1


@pytest.mark.asyncio
async def test_compute_multiplier_caps_stacked_discounts_at_60_percent():
    store = make_store()
    for _ in range(4):
        await store.create(store_id="store-1", description="20% off", discount_pct=20.0, reason="waste")

    result = await compute_multiplier("store-1", store, now=datetime(2026, 7, 23, 15, 0, tzinfo=UTC))
    assert result["discount_pct"] == 60.0
