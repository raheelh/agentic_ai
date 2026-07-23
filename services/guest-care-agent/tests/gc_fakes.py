"""In-memory stand-in for the Postgres-backed Guest Care repository."""

from __future__ import annotations


class InMemoryGuestCareRepository:
    def __init__(self) -> None:
        self.orders: dict[str, dict] = {}
        self.refunds: list[dict] = []
        self.escalations: list[dict] = []
        self.feedback: list[dict] = []
        self._next_id = 1

    def seed_order(self, order_id: str, total: float, customer_id: str | None = None) -> None:
        self.orders[order_id] = {"total": total, "customer_id": customer_id}

    def _new_id(self, prefix: str) -> str:
        value = f"{prefix}-{self._next_id}"
        self._next_id += 1
        return value

    async def get_order_total(self, order_id: str) -> float | None:
        order = self.orders.get(order_id)
        return order["total"] if order else None

    async def get_customer_id_for_order(self, order_id: str) -> str | None:
        order = self.orders.get(order_id)
        return order["customer_id"] if order else None

    async def count_recent_refunds(self, customer_id: str, days: int) -> int:
        return sum(1 for r in self.refunds if r["customer_id"] == customer_id)

    async def create_refund(self, *, order_id: str, amount: float, reason: str, decided_by: str) -> str:
        refund_id = self._new_id("refund")
        customer_id = self.orders.get(order_id, {}).get("customer_id")
        self.refunds.append(
            {
                "id": refund_id,
                "order_id": order_id,
                "amount": amount,
                "reason": reason,
                "decided_by": decided_by,
                "customer_id": customer_id,
            }
        )
        return refund_id

    async def create_escalation(
        self, *, order_id: str | None, store_id: str | None, customer_id: str | None, reason: str
    ) -> str:
        escalation_id = self._new_id("escalation")
        self.escalations.append(
            {
                "id": escalation_id,
                "order_id": order_id,
                "store_id": store_id,
                "customer_id": customer_id,
                "reason": reason,
                "status": "open",
            }
        )
        return escalation_id

    async def create_feedback_record(
        self, *, order_id: str | None, channel: str, raw_text: str, sentiment_score: float, category: str
    ) -> str:
        feedback_id = self._new_id("feedback")
        self.feedback.append(
            {
                "id": feedback_id,
                "order_id": order_id,
                "channel": channel,
                "raw_text": raw_text,
                "sentiment_score": sentiment_score,
                "category": category,
            }
        )
        return feedback_id
