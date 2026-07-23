"""Reacts to `order.ready` (published by Kitchen Ops once prep is done): for
delivery orders, assigns a courier and predicts an ETA; for pickup/dine-in
orders (no delivery address), just marks the order ready for pickup so the
guest can be notified without ever creating a phantom courier assignment.
"""

from __future__ import annotations

import structlog
from savora_common.events.bus import EventBus
from savora_common.events.schemas import DeliveryAssigned, DeliveryStatusChanged

from logistics_app.repository import DeliveryRepository
from logistics_app.tools import build_tool_registry

logger = structlog.get_logger(__name__)


def build_order_ready_handler(repo: DeliveryRepository, event_bus: EventBus):
    tools = build_tool_registry(repo)
    assign_courier = tools.get("assign_courier").handler

    async def handle(payload: dict) -> None:
        store_id = payload["store_id"]
        order_id = payload["order_id"]
        delivery_address = payload.get("delivery_address")

        if not delivery_address:
            await repo.create_delivery(
                order_id=order_id, courier_id=None, status="ready_for_pickup", eta=None
            )
            await event_bus.publish(
                "delivery.events",
                DeliveryStatusChanged(store_id=store_id, order_id=order_id, status="ready_for_pickup"),
            )
            logger.info("order_ready_for_pickup", order_id=order_id)
            return

        result = await assign_courier({"order_id": order_id, "delivery_address": delivery_address})
        if not result.ok:
            logger.warning("courier_assignment_failed", order_id=order_id, error=result.data.get("error"))
            return

        await event_bus.publish(
            "delivery.events",
            DeliveryAssigned(
                store_id=store_id,
                order_id=order_id,
                courier_id=result.data["courier_id"],
                eta_minutes=result.data["eta_minutes"],
            ),
        )
        logger.info(
            "courier_assigned",
            order_id=order_id,
            courier_id=result.data["courier_id"],
            eta_minutes=result.data["eta_minutes"],
        )

    return handle
