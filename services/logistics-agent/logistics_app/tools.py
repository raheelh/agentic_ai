"""Tool implementations exposed by the Logistics Agent: courier assignment,
ETA prediction, and delivery status updates.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from savora_common.http.tool_registry import ToolRegistry
from savora_common.models import ToolResult

from logistics_app.eta_model import assign_courier, predict_eta
from logistics_app.repository import DeliveryRepository


def build_tool_registry(repo: DeliveryRepository) -> ToolRegistry:
    registry = ToolRegistry()

    @registry.register(
        name="predict_eta",
        description="Predict delivery ETA (minutes) and estimated distance for a delivery address.",
        input_schema={
            "type": "object",
            "properties": {
                "delivery_address": {"type": "string"},
                "prep_time_minutes": {"type": "number", "default": 10},
            },
            "required": ["delivery_address"],
        },
    )
    async def predict_eta_tool(payload: dict) -> ToolResult:
        result = predict_eta(payload["delivery_address"], float(payload.get("prep_time_minutes", 10.0)))
        return ToolResult(ok=True, data=result)

    @registry.register(
        name="assign_courier",
        description=(
            "Assign a courier to a ready order for delivery and create the delivery "
            "record. Requires a non-empty delivery address -- defense in depth against "
            "assigning a courier to what turns out to be a pickup/dine-in order."
        ),
        input_schema={
            "type": "object",
            "properties": {
                "order_id": {"type": "string"},
                "delivery_address": {"type": "string"},
                "prep_time_minutes": {"type": "number", "default": 10},
            },
            "required": ["order_id", "delivery_address"],
        },
    )
    async def assign_courier_tool(payload: dict) -> ToolResult:
        delivery_address = payload.get("delivery_address") or ""
        if not delivery_address.strip():
            return ToolResult(
                ok=False, data={"error": "no delivery address on this order; nothing to assign"}
            )

        order_id = payload["order_id"]
        courier_id = assign_courier(order_id)
        eta = predict_eta(delivery_address, float(payload.get("prep_time_minutes", 10.0)))
        eta_at = datetime.now(UTC) + timedelta(minutes=eta["eta_minutes"])

        delivery_id = await repo.create_delivery(
            order_id=order_id, courier_id=courier_id, status="assigned", eta=eta_at
        )
        return ToolResult(
            ok=True,
            data={
                "delivery_id": delivery_id,
                "courier_id": courier_id,
                "eta_minutes": eta["eta_minutes"],
                "distance_km": eta["distance_km"],
                "status": "assigned",
            },
        )

    @registry.register(
        name="update_delivery_status",
        description="Update the status of an in-progress delivery (e.g. picked_up, delivered).",
        input_schema={
            "type": "object",
            "properties": {"order_id": {"type": "string"}, "status": {"type": "string"}},
            "required": ["order_id", "status"],
        },
    )
    async def update_delivery_status_tool(payload: dict) -> ToolResult:
        updated = await repo.update_status(payload["order_id"], payload["status"])
        if updated is None:
            return ToolResult(ok=False, data={"error": "no delivery found for this order"})
        return ToolResult(ok=True, data={"order_id": payload["order_id"], "status": payload["status"]})

    return registry
