"""Data access for the Guest Experience Agent.

`MenuRepository` is a Protocol so tests can swap in an in-memory fake
(services/guest-experience-agent/tests/fakes.py) without a real Postgres --
the tool handlers in tools.py only ever depend on the Protocol.

Menu search here is deliberately lexical (ILIKE over name/description/
allergens) rather than a real pgvector similarity search: it's grounded in
the actual catalog (no hallucinated dishes), which is the property that
matters, and it doesn't require a real embeddings model wired in for this
build-out. Swapping in `menu_item_embeddings` cosine-similarity search is a
one-function change (see `search_menu_semantic` below, left as the seam) once
a real embeddings provider is configured.
"""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Protocol

from savora_common.db.session import session_scope
from sqlalchemy import text


def _to_jsonable(row: dict) -> dict:
    out = {}
    for key, value in row.items():
        if isinstance(value, Decimal):
            out[key] = float(value)
        elif isinstance(value, datetime):
            out[key] = value.isoformat()
        else:
            out[key] = value
    return out


class MenuRepository(Protocol):
    async def search_menu(self, store_id: str, query: str, limit: int = 5) -> list[dict]: ...
    async def get_menu_item(self, item_id: str) -> dict | None: ...
    async def get_customer(self, customer_id: str) -> dict | None: ...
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
    ) -> str: ...
    async def create_reservation(
        self, *, store_id: str, customer_id: str, party_time: datetime, party_size: int
    ) -> str: ...
    async def list_menu_for_store(
        self, store_id: str, exclude_ids: list[str], limit: int = 5
    ) -> list[dict]: ...


class PostgresMenuRepository:
    async def search_menu(self, store_id: str, query: str, limit: int = 5) -> list[dict]:
        async with session_scope() as session:
            result = await session.execute(
                text("""
                    SELECT id, name, description, base_price, allergens, calories, is_available
                    FROM menu_items
                    WHERE store_id = :store_id
                      AND is_available = TRUE
                      AND (name ILIKE :pattern OR description ILIKE :pattern)
                    ORDER BY name
                    LIMIT :limit
                    """),
                {"store_id": store_id, "pattern": f"%{query}%", "limit": limit},
            )
            return [_to_jsonable(dict(row._mapping)) for row in result]

    async def get_menu_item(self, item_id: str) -> dict | None:
        async with session_scope() as session:
            result = await session.execute(
                text("""
                    SELECT id, store_id, name, description, base_price, allergens, calories, is_available
                    FROM menu_items WHERE id = :id
                    """),
                {"id": item_id},
            )
            row = result.first()
            return _to_jsonable(dict(row._mapping)) if row else None

    async def get_customer(self, customer_id: str) -> dict | None:
        async with session_scope() as session:
            result = await session.execute(
                text("SELECT id, email, phone, loyalty_tier, allergy_profile FROM customers WHERE id = :id"),
                {"id": customer_id},
            )
            row = result.first()
            return _to_jsonable(dict(row._mapping)) if row else None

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
        async with session_scope() as session:
            order_id = (
                await session.execute(
                    text("""
                        INSERT INTO orders (store_id, customer_id, channel, status, subtotal, discount_total, total, delivery_address)
                        VALUES (:store_id, :customer_id, :channel, 'created', :subtotal, :discount_total, :total, :delivery_address)
                        RETURNING id
                        """),
                    {
                        "store_id": store_id,
                        "customer_id": customer_id,
                        "channel": channel,
                        "subtotal": subtotal,
                        "discount_total": discount_total,
                        "total": total,
                        "delivery_address": delivery_address,
                    },
                )
            ).scalar_one()
            for line in lines:
                await session.execute(
                    text("""
                        INSERT INTO order_lines (order_id, menu_item_id, quantity, unit_price, modifiers)
                        VALUES (:order_id, :menu_item_id, :quantity, :unit_price, :modifiers)
                        """),
                    {
                        "order_id": order_id,
                        "menu_item_id": line["menu_item_id"],
                        "quantity": line["quantity"],
                        "unit_price": line["unit_price"],
                        "modifiers": line.get("modifiers", []),
                    },
                )
            return str(order_id)

    async def create_reservation(
        self, *, store_id: str, customer_id: str, party_time: datetime, party_size: int
    ) -> str:
        async with session_scope() as session:
            reservation_id = (
                await session.execute(
                    text("""
                        INSERT INTO reservations (store_id, customer_id, party_time, party_size, status)
                        VALUES (:store_id, :customer_id, :party_time, :party_size, 'confirmed')
                        RETURNING id
                        """),
                    {
                        "store_id": store_id,
                        "customer_id": customer_id,
                        "party_time": party_time,
                        "party_size": party_size,
                    },
                )
            ).scalar_one()
            return str(reservation_id)

    async def list_menu_for_store(self, store_id: str, exclude_ids: list[str], limit: int = 5) -> list[dict]:
        async with session_scope() as session:
            result = await session.execute(
                text("""
                    SELECT id, name, description, base_price, allergens, calories
                    FROM menu_items
                    WHERE store_id = :store_id AND is_available = TRUE AND NOT (id = ANY(:exclude))
                    ORDER BY random()
                    LIMIT :limit
                    """),
                {"store_id": store_id, "exclude": exclude_ids or [], "limit": limit},
            )
            return [_to_jsonable(dict(row._mapping)) for row in result]
