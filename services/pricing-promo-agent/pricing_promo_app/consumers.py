"""Reacts to `inventory.near_expiry` (published by Kitchen Ops -- see
services/kitchen-ops-agent/kitchen_ops_app/scheduler.py) by creating a
markdown promotion for the specific at-risk item, without waiting for
anyone to ask via a tool call.
"""

from __future__ import annotations

import structlog
from savora_common.guardrails.policy import GuardrailEngine

from pricing_promo_app.promotions import PromotionStore
from pricing_promo_app.tools import WASTE_MARKDOWN_DISCOUNT_PCT, _create_promotion

logger = structlog.get_logger(__name__)


def build_inventory_near_expiry_handler(promotion_store: PromotionStore, guardrails: GuardrailEngine):
    async def handle(payload: dict) -> None:
        if float(payload.get("qty_on_hand", 0)) <= 0:
            return

        result = await _create_promotion(
            {
                "store_id": payload["store_id"],
                "description": f"{WASTE_MARKDOWN_DISCOUNT_PCT:.0f}% off {payload['sku']} -- while supplies last",
                "discount_pct": WASTE_MARKDOWN_DISCOUNT_PCT,
                "reason": f"waste-risk markdown: {payload['sku']} nears use-by {payload.get('use_by_date')}",
                "expires_in_hours": 12,
            },
            promotion_store,
            guardrails,
        )
        logger.info(
            "near_expiry_promo_evaluated",
            store_id=payload["store_id"],
            sku=payload["sku"],
            created=result.ok,
        )

    return handle
