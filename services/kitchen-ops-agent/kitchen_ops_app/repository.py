"""Data access for the Kitchen Ops Agent: inventory levels and supplier
orders. `InventoryRepository` is a Protocol so tests use an in-memory fake
(services/kitchen-ops-agent/tests/ko_fakes.py) instead of a real Postgres.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Protocol

from savora_common.db.session import session_scope
from sqlalchemy import text


def _to_jsonable(row: dict) -> dict:
    out = {}
    for key, value in row.items():
        if isinstance(value, Decimal):
            out[key] = float(value)
        elif hasattr(value, "isoformat"):
            out[key] = value.isoformat()
        else:
            out[key] = value
    return out


class InventoryRepository(Protocol):
    async def get_inventory_item(self, store_id: str, sku: str) -> dict | None: ...
    async def get_inventory_item_by_id(self, item_id: str) -> dict | None: ...
    async def adjust_quantity(self, item_id: str, delta: float) -> dict: ...
    async def create_supplier_order(
        self, *, inventory_item_id: str, qty: float, cost: float, status: str, created_by: str
    ) -> str: ...
    async def list_near_expiry(self, store_id: str, within_days: int = 3) -> list[dict]: ...
    async def list_store_ids(self) -> list[str]: ...


class PostgresInventoryRepository:
    async def get_inventory_item(self, store_id: str, sku: str) -> dict | None:
        async with session_scope() as session:
            result = await session.execute(
                text("""
                    SELECT id, store_id, sku, name, qty_on_hand, reorder_point, reorder_qty, use_by_date
                    FROM inventory_items WHERE store_id = :store_id AND sku = :sku
                    """),
                {"store_id": store_id, "sku": sku},
            )
            row = result.first()
            return _to_jsonable(dict(row._mapping)) if row else None

    async def get_inventory_item_by_id(self, item_id: str) -> dict | None:
        async with session_scope() as session:
            result = await session.execute(
                text("""
                    SELECT id, store_id, sku, name, qty_on_hand, reorder_point, reorder_qty, use_by_date
                    FROM inventory_items WHERE id = :id
                    """),
                {"id": item_id},
            )
            row = result.first()
            return _to_jsonable(dict(row._mapping)) if row else None

    async def adjust_quantity(self, item_id: str, delta: float) -> dict:
        async with session_scope() as session:
            result = await session.execute(
                text("""
                    UPDATE inventory_items
                    SET qty_on_hand = GREATEST(qty_on_hand + :delta, 0)
                    WHERE id = :id
                    RETURNING id, store_id, sku, name, qty_on_hand, reorder_point, reorder_qty, use_by_date
                    """),
                {"id": item_id, "delta": delta},
            )
            row = result.first()
            return _to_jsonable(dict(row._mapping))

    async def create_supplier_order(
        self, *, inventory_item_id: str, qty: float, cost: float, status: str, created_by: str
    ) -> str:
        async with session_scope() as session:
            supplier_order_id = (
                await session.execute(
                    text("""
                        INSERT INTO supplier_orders (inventory_item_id, qty, cost, status, created_by)
                        VALUES (:inventory_item_id, :qty, :cost, :status, :created_by)
                        RETURNING id
                        """),
                    {
                        "inventory_item_id": inventory_item_id,
                        "qty": qty,
                        "cost": cost,
                        "status": status,
                        "created_by": created_by,
                    },
                )
            ).scalar_one()
            return str(supplier_order_id)

    async def list_near_expiry(self, store_id: str, within_days: int = 3) -> list[dict]:
        async with session_scope() as session:
            result = await session.execute(
                text("""
                    SELECT id, store_id, sku, name, qty_on_hand, reorder_point, reorder_qty, use_by_date
                    FROM inventory_items
                    WHERE store_id = :store_id
                      AND use_by_date IS NOT NULL
                      AND use_by_date <= CURRENT_DATE + (:within_days || ' days')::interval
                    ORDER BY use_by_date ASC
                    """),
                {"store_id": store_id, "within_days": within_days},
            )
            return [_to_jsonable(dict(row._mapping)) for row in result]

    async def list_store_ids(self) -> list[str]:
        async with session_scope() as session:
            result = await session.execute(text("SELECT id FROM stores"))
            return [str(row[0]) for row in result]
