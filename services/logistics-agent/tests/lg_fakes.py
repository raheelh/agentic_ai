"""In-memory stand-in for the Postgres-backed delivery repository."""

from __future__ import annotations

from datetime import datetime


class InMemoryDeliveryRepository:
    def __init__(self) -> None:
        self.deliveries: dict[str, dict] = {}
        self._next_id = 1

    async def create_delivery(
        self, *, order_id: str, courier_id: str | None, status: str, eta: datetime | None
    ) -> str:
        delivery_id = f"delivery-{self._next_id}"
        self._next_id += 1
        self.deliveries[order_id] = {
            "id": delivery_id,
            "order_id": order_id,
            "courier_id": courier_id,
            "status": status,
            "eta": eta,
        }
        return delivery_id

    async def update_status(self, order_id: str, status: str) -> dict | None:
        delivery = self.deliveries.get(order_id)
        if delivery is None:
            return None
        delivery["status"] = status
        return dict(delivery)

    async def get_delivery(self, order_id: str) -> dict | None:
        delivery = self.deliveries.get(order_id)
        return dict(delivery) if delivery else None
