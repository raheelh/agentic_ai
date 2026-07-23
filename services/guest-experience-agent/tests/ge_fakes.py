"""In-memory stand-ins for the Postgres-backed repository and the
Pricing & Promotions HTTP client, used so tool-logic tests don't need a real
database or a second service running.
"""

from __future__ import annotations

from datetime import datetime


class InMemoryMenuRepository:
    def __init__(self) -> None:
        self.menu_items: dict[str, dict] = {}
        self.customers: dict[str, dict] = {}
        self.orders: list[dict] = []
        self.reservations: list[dict] = []

    def seed_menu_item(self, item: dict) -> None:
        self.menu_items[item["id"]] = item

    def seed_customer(self, customer: dict) -> None:
        self.customers[customer["id"]] = customer

    async def search_menu(self, store_id: str, query: str, limit: int = 5) -> list[dict]:
        query_lower = query.lower()
        return [
            item
            for item in self.menu_items.values()
            if item["store_id"] == store_id
            and item.get("is_available", True)
            and (query_lower in item["name"].lower() or query_lower in item["description"].lower())
        ][:limit]

    async def get_menu_item(self, item_id: str) -> dict | None:
        return self.menu_items.get(item_id)

    async def get_customer(self, customer_id: str) -> dict | None:
        return self.customers.get(customer_id)

    async def create_order(
        self,
        *,
        store_id: str,
        customer_id: str | None,
        channel: str,
        lines: list[dict],
        subtotal: float,
        discount_total: float,
        total: float,
        delivery_address: str | None,
    ) -> str:
        order_id = f"order-{len(self.orders) + 1}"
        self.orders.append(
            {
                "id": order_id,
                "store_id": store_id,
                "customer_id": customer_id,
                "channel": channel,
                "lines": lines,
                "subtotal": subtotal,
                "discount_total": discount_total,
                "total": total,
                "delivery_address": delivery_address,
            }
        )
        return order_id

    async def create_reservation(
        self, *, store_id: str, customer_id: str, party_time: datetime, party_size: int
    ) -> str:
        reservation_id = f"reservation-{len(self.reservations) + 1}"
        self.reservations.append(
            {
                "id": reservation_id,
                "store_id": store_id,
                "customer_id": customer_id,
                "party_time": party_time,
                "party_size": party_size,
            }
        )
        return reservation_id

    async def list_menu_for_store(self, store_id: str, exclude_ids: list[str], limit: int = 5) -> list[dict]:
        return [
            item
            for item in self.menu_items.values()
            if item["store_id"] == store_id and item["id"] not in exclude_ids
        ][:limit]


class FakePricingClient:
    """Stands in for savora_common.http.service_client.ServiceClient pointed
    at pricing-promo-agent."""

    def __init__(self, discount_amount: float = 0.0, promotions: list[dict] | None = None) -> None:
        self.discount_amount = discount_amount
        self.promotions = promotions or []
        self.calls: list[tuple[str, dict]] = []

    async def post_tool(self, tool_path: str, payload: dict, trace_id: str | None = None) -> dict:
        self.calls.append((tool_path, payload))
        if tool_path == "/tools/get_price":
            return {"ok": True, "data": {"discount_amount": self.discount_amount}}
        if tool_path == "/tools/list_active_promotions":
            return {"ok": True, "data": {"promotions": self.promotions}}
        return {"ok": False, "data": {"error": f"unhandled tool {tool_path}"}}
