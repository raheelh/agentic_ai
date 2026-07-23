"""In-memory stand-in for the Postgres-backed inventory repository."""

from __future__ import annotations


class InMemoryInventoryRepository:
    def __init__(self) -> None:
        self.items: dict[str, dict] = {}
        self.supplier_orders: list[dict] = []
        self._next_id = 1

    def seed(self, item: dict) -> None:
        self.items[item["id"]] = item

    async def get_inventory_item(self, store_id: str, sku: str) -> dict | None:
        for item in self.items.values():
            if item["store_id"] == store_id and item["sku"] == sku:
                return dict(item)
        return None

    async def get_inventory_item_by_id(self, item_id: str) -> dict | None:
        item = self.items.get(item_id)
        return dict(item) if item else None

    async def adjust_quantity(self, item_id: str, delta: float) -> dict:
        item = self.items[item_id]
        item["qty_on_hand"] = max(item["qty_on_hand"] + delta, 0)
        return dict(item)

    async def create_supplier_order(
        self, *, inventory_item_id: str, qty: float, cost: float, status: str, created_by: str
    ) -> str:
        order_id = f"supplier-order-{self._next_id}"
        self._next_id += 1
        self.supplier_orders.append(
            {
                "id": order_id,
                "inventory_item_id": inventory_item_id,
                "qty": qty,
                "cost": cost,
                "status": status,
                "created_by": created_by,
            }
        )
        return order_id

    async def list_near_expiry(self, store_id: str, within_days: int = 3) -> list[dict]:
        return [item for item in self.items.values() if item["store_id"] == store_id]

    async def list_store_ids(self) -> list[str]:
        return sorted({item["store_id"] for item in self.items.values()})
