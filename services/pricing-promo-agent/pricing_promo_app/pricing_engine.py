"""Combines a peak-hour surge multiplier with any active waste-driven
markdown promotions into the single multiplier applied to an order. Kept as
plain, inspectable arithmetic (no ML) on purpose: pricing is one of the two
places (with refunds) where a guest can point at a receipt and ask "why",
and the answer needs to be a sentence, not a model weight.
"""

from __future__ import annotations

from datetime import UTC, datetime

from pricing_promo_app.promotions import PromotionStore

# (start_hour, end_hour, multiplier) in the store's local time; a real
# deployment would key this per store/timezone, kept global here for
# simplicity.
PEAK_WINDOWS: list[tuple[int, int, float]] = [
    (12, 14, 1.10),  # lunch rush
    (18, 20, 1.15),  # dinner rush
]
OFF_PEAK_MULTIPLIER = 1.0


def peak_multiplier(now: datetime | None = None) -> float:
    now = now or datetime.now(UTC)
    for start, end, multiplier in PEAK_WINDOWS:
        if start <= now.hour < end:
            return multiplier
    return OFF_PEAK_MULTIPLIER


async def compute_multiplier(
    store_id: str, promotion_store: PromotionStore, now: datetime | None = None
) -> dict:
    surge = peak_multiplier(now)
    promotions = await promotion_store.list_active(store_id)
    # Discounts stack additively (capped at 60%) rather than multiplicatively,
    # so three small promotions can't silently compound into a giveaway.
    total_discount_pct = min(sum(p["discount_pct"] for p in promotions), 60.0)

    net_multiplier = surge * (1 - total_discount_pct / 100)
    return {
        "multiplier": round(net_multiplier, 4),
        "surge_multiplier": surge,
        "discount_pct": total_discount_pct,
        "active_promotion_count": len(promotions),
    }
