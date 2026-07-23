"""Event payloads carried on the Kafka topics described in docs/DATA_MODEL.md.

Every event carries `schema_version` so a topic can evolve (new optional
fields) without a synchronized deploy of every producer/consumer, and a
`trace_id` so a single guest interaction can be followed across services in
the tracing backend (see savora_common.observability.tracing).
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Literal

from pydantic import BaseModel, Field

from savora_common.models import new_id


def utcnow() -> datetime:
    return datetime.now(UTC)


class BaseEvent(BaseModel):
    schema_version: int = 1
    event_id: str = Field(default_factory=new_id)
    occurred_at: datetime = Field(default_factory=utcnow)
    store_id: str
    trace_id: str | None = None


# ---- orders.events ----------------------------------------------------------


class OrderCreated(BaseEvent):
    event_type: Literal["order.created"] = "order.created"
    order_id: str
    customer_id: str | None = None
    channel: str
    items: list[dict]
    total: float
    delivery_address: str | None = None


class OrderReady(BaseEvent):
    event_type: Literal["order.ready"] = "order.ready"
    order_id: str
    delivery_address: str | None = None


class OrderCancelled(BaseEvent):
    event_type: Literal["order.cancelled"] = "order.cancelled"
    order_id: str
    reason: str


# ---- inventory.events --------------------------------------------------------


class InventoryLow(BaseEvent):
    event_type: Literal["inventory.low"] = "inventory.low"
    inventory_item_id: str
    sku: str
    qty_on_hand: float
    reorder_point: float


class InventoryNearExpiry(BaseEvent):
    event_type: Literal["inventory.near_expiry"] = "inventory.near_expiry"
    inventory_item_id: str
    sku: str
    qty_on_hand: float
    use_by_date: str


class SupplierOrderPlaced(BaseEvent):
    event_type: Literal["supplier_order.placed"] = "supplier_order.placed"
    supplier_order_id: str
    inventory_item_id: str
    qty: float
    cost: float
    auto_approved: bool


# ---- feedback.events -----------------------------------------------------------


class FeedbackReceived(BaseEvent):
    event_type: Literal["feedback.received"] = "feedback.received"
    order_id: str | None = None
    customer_id: str | None = None
    channel: str
    raw_text: str


# ---- delivery.events -----------------------------------------------------------


class DeliveryAssigned(BaseEvent):
    event_type: Literal["delivery.assigned"] = "delivery.assigned"
    order_id: str
    courier_id: str
    eta_minutes: int


class DeliveryStatusChanged(BaseEvent):
    event_type: Literal["delivery.status_changed"] = "delivery.status_changed"
    order_id: str
    status: str


# ---- promotions.events ----------------------------------------------------------


class PromotionCreated(BaseEvent):
    """No consumer today; kept as a seam for a future loyalty/marketing agent
    (see docs/AGENTS.md) rather than left undeclared."""

    event_type: Literal["promotion.created"] = "promotion.created"
    promotion_id: str
    menu_item_id: str | None = None
    discount_pct: float
    reason: str
