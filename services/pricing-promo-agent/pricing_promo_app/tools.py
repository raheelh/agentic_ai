"""Tool implementations exposed by the Pricing & Promotions Agent: live
pricing (peak surge + active markdowns), promotion creation, and a
waste-risk evaluation that reaches across to Kitchen Ops for near-expiry
inventory -- a direct domain-agent-to-domain-agent call, not routed through
the Orchestrator, which is the pattern this agent demonstrates.
"""

from __future__ import annotations

import structlog
from savora_common.guardrails.policy import GuardrailEngine
from savora_common.http.service_client import ServiceClient
from savora_common.http.tool_registry import ToolRegistry
from savora_common.models import ToolResult

from pricing_promo_app.pricing_engine import compute_multiplier
from pricing_promo_app.promotions import PromotionStore

logger = structlog.get_logger(__name__)

# Modest default markdown for a single at-risk item; large enough to move
# units, small enough to stay inside the guardrail band on its own.
WASTE_MARKDOWN_DISCOUNT_PCT = 20.0


def build_tool_registry(
    promotion_store: PromotionStore,
    kitchen_ops_client: ServiceClient | None,
    guardrails: GuardrailEngine | None = None,
) -> ToolRegistry:
    guardrails = guardrails or GuardrailEngine()
    registry = ToolRegistry()

    @registry.register(
        name="get_price",
        description=(
            "Get the live price for a given base amount at a store, after peak-hour "
            "surge and any active markdown promotions are applied."
        ),
        input_schema={
            "type": "object",
            "properties": {"store_id": {"type": "string"}, "base_amount": {"type": "number"}},
            "required": ["store_id", "base_amount"],
        },
    )
    async def get_price(payload: dict) -> ToolResult:
        pricing = await compute_multiplier(payload["store_id"], promotion_store)
        base_amount = float(payload["base_amount"])
        final_amount = round(base_amount * pricing["multiplier"], 2)
        return ToolResult(
            ok=True,
            data={
                **pricing,
                "base_amount": base_amount,
                "final_amount": final_amount,
                "discount_amount": round(base_amount - final_amount, 2),
            },
        )

    @registry.register(
        name="create_promotion",
        description="Create a markdown promotion for a store (optionally scoped to one menu item).",
        input_schema={
            "type": "object",
            "properties": {
                "store_id": {"type": "string"},
                "description": {"type": "string"},
                "discount_pct": {"type": "number", "minimum": 0, "maximum": 100},
                "reason": {"type": "string"},
                "menu_item_id": {"type": "string"},
                "expires_in_hours": {"type": "number", "minimum": 1, "default": 24},
            },
            "required": ["store_id", "description", "discount_pct", "reason"],
        },
    )
    async def create_promotion(payload: dict) -> ToolResult:
        return await _create_promotion(payload, promotion_store, guardrails)

    @registry.register(
        name="list_active_promotions",
        description="List currently active (unexpired) promotions for a store.",
        input_schema={
            "type": "object",
            "properties": {"store_id": {"type": "string"}},
            "required": ["store_id"],
        },
    )
    async def list_active_promotions(payload: dict) -> ToolResult:
        promotions = await promotion_store.list_active(payload["store_id"])
        return ToolResult(ok=True, data={"promotions": promotions})

    @registry.register(
        name="evaluate_waste_risk",
        description=(
            "Check Kitchen Ops for inventory nearing its use-by date at a store and, "
            "where a markdown promotion would plausibly move it in time, create one."
        ),
        input_schema={
            "type": "object",
            "properties": {"store_id": {"type": "string"}, "auto_create_promotions": {"type": "boolean"}},
            "required": ["store_id"],
        },
    )
    async def evaluate_waste_risk(payload: dict) -> ToolResult:
        if kitchen_ops_client is None:
            return ToolResult(ok=True, data={"at_risk_items": [], "promotions_created": []})

        store_id = payload["store_id"]
        auto_create = payload.get("auto_create_promotions", True)

        response = await kitchen_ops_client.post_tool(
            "/tools/list_near_expiry", {"store_id": store_id, "within_days": 3}
        )
        items = response.get("data", {}).get("items", [])

        promotions_created = []
        if auto_create:
            for item in items:
                if float(item.get("qty_on_hand", 0)) <= 0:
                    continue
                result = await _create_promotion(
                    {
                        "store_id": store_id,
                        "description": f"{WASTE_MARKDOWN_DISCOUNT_PCT:.0f}% off {item['name']} -- while supplies last",
                        "discount_pct": WASTE_MARKDOWN_DISCOUNT_PCT,
                        "reason": f"waste-risk markdown: {item['sku']} nears use-by {item.get('use_by_date')}",
                        "expires_in_hours": 12,
                    },
                    promotion_store,
                    guardrails,
                )
                if result.ok:
                    promotions_created.append(result.data)

        return ToolResult(ok=True, data={"at_risk_items": items, "promotions_created": promotions_created})

    return registry


async def _create_promotion(
    payload: dict, promotion_store: PromotionStore, guardrails: GuardrailEngine
) -> ToolResult:
    discount_pct = float(payload["discount_pct"])
    implied_multiplier = 1 - discount_pct / 100
    decision = guardrails.check_price_multiplier(multiplier=implied_multiplier)
    if not decision.allowed:
        return ToolResult(
            ok=False, requires_human=True, human_reason=decision.reason, data={"reason": decision.reason}
        )

    promotion = await promotion_store.create(
        store_id=payload["store_id"],
        description=payload["description"],
        discount_pct=discount_pct,
        reason=payload["reason"],
        menu_item_id=payload.get("menu_item_id"),
        expires_in_hours=float(payload.get("expires_in_hours", 24)),
    )
    return ToolResult(ok=True, data=promotion)
