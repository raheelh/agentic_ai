"""Data access for the Logistics Agent: the `deliveries` table."""

from __future__ import annotations

from datetime import datetime
from typing import Protocol

from savora_common.db.session import session_scope
from sqlalchemy import text


class DeliveryRepository(Protocol):
    async def create_delivery(
        self, *, order_id: str, courier_id: str | None, status: str, eta: datetime | None
    ) -> str: ...
    async def update_status(self, order_id: str, status: str) -> dict | None: ...
    async def get_delivery(self, order_id: str) -> dict | None: ...


class PostgresDeliveryRepository:
    async def create_delivery(
        self, *, order_id: str, courier_id: str | None, status: str, eta: datetime | None
    ) -> str:
        async with session_scope() as session:
            delivery_id = (
                await session.execute(
                    text("""
                        INSERT INTO deliveries (order_id, courier_id, status, eta)
                        VALUES (:order_id, :courier_id, :status, :eta)
                        RETURNING id
                        """),
                    {"order_id": order_id, "courier_id": courier_id, "status": status, "eta": eta},
                )
            ).scalar_one()
            return str(delivery_id)

    async def update_status(self, order_id: str, status: str) -> dict | None:
        async with session_scope() as session:
            result = await session.execute(
                text("""
                    UPDATE deliveries SET status = :status
                    WHERE order_id = :order_id
                    RETURNING id, order_id, courier_id, status, eta
                    """),
                {"order_id": order_id, "status": status},
            )
            row = result.first()
            return dict(row._mapping) if row else None

    async def get_delivery(self, order_id: str) -> dict | None:
        async with session_scope() as session:
            result = await session.execute(
                text(
                    "SELECT id, order_id, courier_id, status, eta FROM deliveries WHERE order_id = :order_id"
                ),
                {"order_id": order_id},
            )
            row = result.first()
            return dict(row._mapping) if row else None
