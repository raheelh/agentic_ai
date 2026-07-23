"""Tool implementations exposed by the Kitchen Ops Agent: inventory lookup,
demand forecasting, and guardrail-checked supplier reordering.
"""

from __future__ import annotations

from savora_common.events.bus import EventBus
from savora_common.events.schemas import SupplierOrderPlaced
from savora_common.guardrails.policy import GuardrailEngine
from savora_common.http.tool_registry import ToolRegistry
from savora_common.models import ToolResult

from kitchen_ops_app.forecasting import DemandForecastStore
from kitchen_ops_app.repository import InventoryRepository


def build_tool_registry(
    repo: InventoryRepository,
    forecast_store: DemandForecastStore,
    event_bus: EventBus,
    guardrails: GuardrailEngine | None = None,
) -> ToolRegistry:
    guardrails = guardrails or GuardrailEngine()
    registry = ToolRegistry()

    @registry.register(
        name="check_inventory",
        description="Check current on-hand quantity and reorder point for an inventory item by store and SKU.",
        input_schema={
            "type": "object",
            "properties": {"store_id": {"type": "string"}, "sku": {"type": "string"}},
            "required": ["store_id", "sku"],
        },
    )
    async def check_inventory(payload: dict) -> ToolResult:
        item = await repo.get_inventory_item(payload["store_id"], payload["sku"])
        if item is None:
            return ToolResult(ok=False, data={"error": "inventory item not found"})
        return ToolResult(ok=True, data=item)

    @registry.register(
        name="list_near_expiry",
        description=(
            "List inventory items at a store that are within `within_days` of their "
            "use-by date. Used by Pricing & Promotions to decide where a markdown "
            "promotion could prevent waste."
        ),
        input_schema={
            "type": "object",
            "properties": {
                "store_id": {"type": "string"},
                "within_days": {"type": "integer", "minimum": 1, "default": 3},
            },
            "required": ["store_id"],
        },
    )
    async def list_near_expiry(payload: dict) -> ToolResult:
        items = await repo.list_near_expiry(payload["store_id"], payload.get("within_days", 3))
        return ToolResult(ok=True, data={"items": items})

    @registry.register(
        name="forecast_demand",
        description="Forecast expected near-term demand for a menu item at a store based on recent order history.",
        input_schema={
            "type": "object",
            "properties": {"store_id": {"type": "string"}, "menu_item_id": {"type": "string"}},
            "required": ["store_id", "menu_item_id"],
        },
    )
    async def forecast_demand(payload: dict) -> ToolResult:
        forecast = await forecast_store.forecast(payload["store_id"], payload["menu_item_id"])
        return ToolResult(ok=True, data=forecast)

    @registry.register(
        name="create_supplier_order",
        description=(
            "Submit a supplier reorder for an inventory item. Subject to a spend-limit "
            "guardrail: above the auto-submit limit it is queued for manager approval "
            "instead of rejected outright."
        ),
        input_schema={
            "type": "object",
            "properties": {
                "store_id": {"type": "string"},
                "inventory_item_id": {"type": "string"},
                "qty": {"type": "number"},
                "cost": {"type": "number"},
            },
            "required": ["store_id", "inventory_item_id", "qty", "cost"],
        },
    )
    async def create_supplier_order(payload: dict) -> ToolResult:
        item = await repo.get_inventory_item_by_id(payload["inventory_item_id"])
        if item is None:
            return ToolResult(ok=False, data={"error": "inventory item not found"})

        below_reorder_point = float(item["qty_on_hand"]) <= float(item["reorder_point"])
        decision = guardrails.check_supplier_order(
            cost=float(payload["cost"]),
            inventory_below_reorder_point=below_reorder_point,
            forecast_confirms_need=below_reorder_point,
        )
        status = "submitted" if decision.allowed else "pending_approval"
        supplier_order_id = await repo.create_supplier_order(
            inventory_item_id=item["id"],
            qty=float(payload["qty"]),
            cost=float(payload["cost"]),
            status=status,
            created_by="agent:kitchen-ops",
        )

        if decision.allowed:
            await event_bus.publish(
                "inventory.events",
                SupplierOrderPlaced(
                    store_id=payload["store_id"],
                    supplier_order_id=supplier_order_id,
                    inventory_item_id=item["id"],
                    qty=float(payload["qty"]),
                    cost=float(payload["cost"]),
                    auto_approved=True,
                ),
            )

        return ToolResult(
            ok=decision.allowed,
            requires_human=decision.requires_human,
            human_reason=decision.reason if not decision.allowed else None,
            data={"supplier_order_id": supplier_order_id, "status": status},
        )

    return registry
