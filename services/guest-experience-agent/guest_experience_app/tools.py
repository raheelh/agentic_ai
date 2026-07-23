"""Tool implementations exposed by the Guest Experience Agent: menu lookup,
ordering, reservations, promo lookup (via Pricing & Promotions), and a simple
upsell suggestion. Registered onto a ToolRegistry so they're reachable both
as Claude tools (through the Orchestrator's aggregated catalog) and as plain
HTTP endpoints other services can call directly.
"""

from __future__ import annotations

from datetime import datetime

import structlog
from savora_common.events.bus import EventBus
from savora_common.events.schemas import OrderCreated
from savora_common.guardrails.policy import GuardrailEngine
from savora_common.http.service_client import ServiceClient
from savora_common.http.tool_registry import ToolRegistry
from savora_common.models import ToolResult

from guest_experience_app.repository import MenuRepository

logger = structlog.get_logger(__name__)


def build_tool_registry(
    repo: MenuRepository,
    event_bus: EventBus,
    pricing_client: ServiceClient | None,
    guardrails: GuardrailEngine | None = None,
) -> ToolRegistry:
    guardrails = guardrails or GuardrailEngine()
    registry = ToolRegistry()

    @registry.register(
        name="search_menu",
        description="Search the store's menu by keyword (dish name or description). Always use this instead of guessing what's on the menu.",
        input_schema={
            "type": "object",
            "properties": {
                "store_id": {"type": "string"},
                "query": {"type": "string", "description": "Keyword to search for, e.g. 'pizza' or 'vegan'."},
            },
            "required": ["store_id", "query"],
        },
    )
    async def search_menu(payload: dict) -> ToolResult:
        items = await repo.search_menu(payload["store_id"], payload["query"])
        return ToolResult(ok=True, data={"items": items})

    @registry.register(
        name="get_item_detail",
        description="Get full detail (allergens, calories, price) for one menu item by id.",
        input_schema={
            "type": "object",
            "properties": {"item_id": {"type": "string"}},
            "required": ["item_id"],
        },
    )
    async def get_item_detail(payload: dict) -> ToolResult:
        item = await repo.get_menu_item(payload["item_id"])
        if item is None:
            return ToolResult(ok=False, data={"error": "item not found"})
        return ToolResult(ok=True, data={"item": item})

    @registry.register(
        name="get_active_promos",
        description="Get currently active promotions/discounts for a store from the Pricing & Promotions agent.",
        input_schema={
            "type": "object",
            "properties": {"store_id": {"type": "string"}},
            "required": ["store_id"],
        },
    )
    async def get_active_promos(payload: dict) -> ToolResult:
        if pricing_client is None:
            return ToolResult(ok=True, data={"promotions": []})
        try:
            response = await pricing_client.post_tool(
                "/tools/list_active_promotions", {"store_id": payload["store_id"]}
            )
            return ToolResult(**response)
        except Exception as exc:
            logger.warning("pricing_promo_unreachable", error=str(exc))
            return ToolResult(ok=True, data={"promotions": [], "note": "pricing service unavailable"})

    @registry.register(
        name="place_order",
        description=(
            "Place a food order for a guest. Always confirm allergen conflicts with the "
            "guest before setting guest_confirmed_allergens=true."
        ),
        input_schema={
            "type": "object",
            "properties": {
                "store_id": {"type": "string"},
                "customer_id": {"type": "string"},
                "channel": {"type": "string", "enum": ["web", "kiosk", "chat", "voice", "pos"]},
                "delivery_address": {"type": "string"},
                "guest_confirmed_allergens": {"type": "boolean"},
                "items": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "menu_item_id": {"type": "string"},
                            "quantity": {"type": "integer", "minimum": 1},
                            "modifiers": {"type": "array", "items": {"type": "string"}},
                        },
                        "required": ["menu_item_id", "quantity"],
                    },
                },
            },
            "required": ["store_id", "channel", "items"],
        },
    )
    async def place_order(payload: dict) -> ToolResult:
        return await _place_order(payload, repo, event_bus, pricing_client, guardrails)

    @registry.register(
        name="make_reservation",
        description="Book a table reservation for a guest.",
        input_schema={
            "type": "object",
            "properties": {
                "store_id": {"type": "string"},
                "customer_id": {"type": "string"},
                "party_time": {"type": "string", "description": "ISO-8601 datetime"},
                "party_size": {"type": "integer", "minimum": 1},
            },
            "required": ["store_id", "customer_id", "party_time", "party_size"],
        },
    )
    async def make_reservation(payload: dict) -> ToolResult:
        reservation_id = await repo.create_reservation(
            store_id=payload["store_id"],
            customer_id=payload["customer_id"],
            party_time=datetime.fromisoformat(payload["party_time"]),
            party_size=int(payload["party_size"]),
        )
        return ToolResult(ok=True, data={"reservation_id": reservation_id, "status": "confirmed"})

    @registry.register(
        name="suggest_upsell",
        description="Suggest a complementary menu item the guest hasn't already ordered (e.g. a dessert or drink).",
        input_schema={
            "type": "object",
            "properties": {
                "store_id": {"type": "string"},
                "current_item_ids": {"type": "array", "items": {"type": "string"}},
            },
            "required": ["store_id"],
        },
    )
    async def suggest_upsell(payload: dict) -> ToolResult:
        suggestions = await repo.list_menu_for_store(
            payload["store_id"], payload.get("current_item_ids", []), limit=2
        )
        return ToolResult(ok=True, data={"suggestions": suggestions})

    return registry


async def _place_order(
    payload: dict,
    repo: MenuRepository,
    event_bus: EventBus,
    pricing_client: ServiceClient | None,
    guardrails: GuardrailEngine,
) -> ToolResult:
    store_id = payload["store_id"]
    channel = payload.get("channel", "chat")
    customer_id = payload.get("customer_id")
    delivery_address = payload.get("delivery_address")
    guest_confirmed_allergens = bool(payload.get("guest_confirmed_allergens", False))

    lines: list[dict] = []
    all_allergens: set[str] = set()
    subtotal = 0.0

    for item_in in payload["items"]:
        menu_item = await repo.get_menu_item(item_in["menu_item_id"])
        if menu_item is None or not menu_item.get("is_available", False):
            return ToolResult(
                ok=False, data={"error": f"menu item {item_in['menu_item_id']} not found or unavailable"}
            )
        quantity = int(item_in.get("quantity", 1))
        unit_price = float(menu_item["base_price"])
        lines.append(
            {
                "menu_item_id": menu_item["id"],
                "name": menu_item["name"],
                "quantity": quantity,
                "unit_price": unit_price,
                "modifiers": item_in.get("modifiers", []),
            }
        )
        subtotal += unit_price * quantity
        all_allergens.update(menu_item.get("allergens", []))

    customer_allergy_profile: list[str] = []
    if customer_id:
        customer = await repo.get_customer(customer_id)
        if customer:
            customer_allergy_profile = customer.get("allergy_profile", [])

    allergen_decision = guardrails.check_order_allergens(
        ordered_allergens=list(all_allergens),
        customer_allergy_profile=customer_allergy_profile,
        guest_confirmed=guest_confirmed_allergens,
    )
    if not allergen_decision.allowed:
        return ToolResult(
            ok=False,
            requires_human=allergen_decision.requires_human,
            human_reason=allergen_decision.reason,
            data={"reason": allergen_decision.reason},
        )

    discount_total = 0.0
    if pricing_client is not None:
        try:
            promo_response = await pricing_client.post_tool(
                "/tools/get_price", {"store_id": store_id, "base_amount": subtotal}
            )
            discount_total = float(promo_response.get("data", {}).get("discount_amount", 0.0))
        except Exception as exc:
            logger.warning("pricing_lookup_failed", error=str(exc))

    total = max(subtotal - discount_total, 0.0)

    order_id = await repo.create_order(
        store_id=store_id,
        customer_id=customer_id,
        channel=channel,
        lines=lines,
        subtotal=subtotal,
        discount_total=discount_total,
        total=total,
        delivery_address=delivery_address,
    )

    await event_bus.publish(
        "orders.events",
        OrderCreated(
            store_id=store_id,
            order_id=order_id,
            customer_id=customer_id,
            channel=channel,
            items=[
                {"menu_item_id": line["menu_item_id"], "name": line["name"], "quantity": line["quantity"]}
                for line in lines
            ],
            total=total,
            delivery_address=delivery_address,
        ),
    )

    return ToolResult(
        ok=True,
        data={
            "order_id": order_id,
            "subtotal": round(subtotal, 2),
            "discount_total": round(discount_total, 2),
            "total": round(total, 2),
            "status": "created",
        },
    )
