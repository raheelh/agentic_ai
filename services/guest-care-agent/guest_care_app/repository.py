"""Data access for the Guest Care Agent: refunds, escalations, and feedback
records. `GuestCareRepository` is a Protocol so tests use an in-memory fake
(services/guest-care-agent/tests/gc_fakes.py) instead of a real Postgres.
"""

from __future__ import annotations

from typing import Protocol

from savora_common.db.session import session_scope
from sqlalchemy import text


class GuestCareRepository(Protocol):
    async def get_order_total(self, order_id: str) -> float | None: ...
    async def get_customer_id_for_order(self, order_id: str) -> str | None: ...
    async def count_recent_refunds(self, customer_id: str, days: int) -> int: ...
    async def create_refund(self, *, order_id: str, amount: float, reason: str, decided_by: str) -> str: ...
    async def create_escalation(
        self, *, order_id: str | None, store_id: str | None, customer_id: str | None, reason: str
    ) -> str: ...
    async def create_feedback_record(
        self, *, order_id: str | None, channel: str, raw_text: str, sentiment_score: float, category: str
    ) -> str: ...


class PostgresGuestCareRepository:
    async def get_order_total(self, order_id: str) -> float | None:
        async with session_scope() as session:
            result = await session.execute(text("SELECT total FROM orders WHERE id = :id"), {"id": order_id})
            row = result.first()
            return float(row[0]) if row else None

    async def get_customer_id_for_order(self, order_id: str) -> str | None:
        async with session_scope() as session:
            result = await session.execute(
                text("SELECT customer_id FROM orders WHERE id = :id"), {"id": order_id}
            )
            row = result.first()
            return str(row[0]) if row and row[0] else None

    async def count_recent_refunds(self, customer_id: str, days: int) -> int:
        async with session_scope() as session:
            result = await session.execute(
                text("""
                    SELECT COUNT(*) FROM refunds r
                    JOIN orders o ON o.id = r.order_id
                    WHERE o.customer_id = :customer_id
                      AND r.created_at >= now() - (:days || ' days')::interval
                    """),
                {"customer_id": customer_id, "days": days},
            )
            return int(result.scalar_one())

    async def create_refund(self, *, order_id: str, amount: float, reason: str, decided_by: str) -> str:
        async with session_scope() as session:
            refund_id = (
                await session.execute(
                    text("""
                        INSERT INTO refunds (order_id, amount, reason, decided_by)
                        VALUES (:order_id, :amount, :reason, :decided_by)
                        RETURNING id
                        """),
                    {"order_id": order_id, "amount": amount, "reason": reason, "decided_by": decided_by},
                )
            ).scalar_one()
            return str(refund_id)

    async def create_escalation(
        self, *, order_id: str | None, store_id: str | None, customer_id: str | None, reason: str
    ) -> str:
        async with session_scope() as session:
            escalation_id = (
                await session.execute(
                    text("""
                        INSERT INTO escalations (order_id, store_id, customer_id, reason, status)
                        VALUES (:order_id, :store_id, :customer_id, :reason, 'open')
                        RETURNING id
                        """),
                    {
                        "order_id": order_id,
                        "store_id": store_id,
                        "customer_id": customer_id,
                        "reason": reason,
                    },
                )
            ).scalar_one()
            return str(escalation_id)

    async def create_feedback_record(
        self, *, order_id: str | None, channel: str, raw_text: str, sentiment_score: float, category: str
    ) -> str:
        async with session_scope() as session:
            feedback_id = (
                await session.execute(
                    text("""
                        INSERT INTO feedback (order_id, channel, raw_text, sentiment_score, category)
                        VALUES (:order_id, :channel, :raw_text, :sentiment_score, :category)
                        RETURNING id
                        """),
                    {
                        "order_id": order_id,
                        "channel": channel,
                        "raw_text": raw_text,
                        "sentiment_score": sentiment_score,
                        "category": category,
                    },
                )
            ).scalar_one()
            return str(feedback_id)
