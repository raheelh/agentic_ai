"""Shared domain models, used across services and as event payload fields.

These mirror the Postgres schema in db/init.sql but are intentionally kept as
plain Pydantic models (not ORM classes) so every service — regardless of
whether it touches the database directly — can import them for request/
response validation without pulling in SQLAlchemy.
"""

from __future__ import annotations

from datetime import UTC, date, datetime
from decimal import Decimal
from enum import StrEnum
from uuid import uuid4

from pydantic import BaseModel, Field


def new_id() -> str:
    return str(uuid4())


def utcnow() -> datetime:
    return datetime.now(UTC)


class OrderStatus(StrEnum):
    CREATED = "created"
    IN_KITCHEN = "in_kitchen"
    READY = "ready"
    OUT_FOR_DELIVERY = "out_for_delivery"
    DELIVERED = "delivered"
    CANCELLED = "cancelled"


class Channel(StrEnum):
    WEB = "web"
    KIOSK = "kiosk"
    CHAT = "chat"
    VOICE = "voice"
    POS = "pos"


class MenuItem(BaseModel):
    id: str
    store_id: str
    name: str
    description: str = ""
    base_price: Decimal
    allergens: list[str] = Field(default_factory=list)
    calories: int | None = None
    is_available: bool = True


class OrderLine(BaseModel):
    menu_item_id: str
    name: str
    quantity: int = Field(gt=0)
    unit_price: Decimal
    modifiers: list[str] = Field(default_factory=list)

    @property
    def line_total(self) -> Decimal:
        return self.unit_price * self.quantity


class Order(BaseModel):
    id: str = Field(default_factory=new_id)
    store_id: str
    customer_id: str | None = None
    channel: Channel
    status: OrderStatus = OrderStatus.CREATED
    lines: list[OrderLine]
    subtotal: Decimal
    discount_total: Decimal = Decimal("0")
    total: Decimal
    delivery_address: str | None = None
    created_at: datetime = Field(default_factory=utcnow)


class Customer(BaseModel):
    id: str
    email: str | None = None
    phone: str | None = None
    loyalty_tier: str = "standard"
    allergy_profile: list[str] = Field(default_factory=list)


class InventoryItem(BaseModel):
    id: str
    store_id: str
    sku: str
    name: str
    qty_on_hand: Decimal
    reorder_point: Decimal
    reorder_qty: Decimal
    use_by_date: date | None = None


class SupplierOrder(BaseModel):
    id: str = Field(default_factory=new_id)
    inventory_item_id: str
    qty: Decimal
    cost: Decimal
    status: str = "submitted"
    created_by: str = "agent:kitchen-ops"


class Reservation(BaseModel):
    id: str = Field(default_factory=new_id)
    store_id: str
    customer_id: str
    party_time: datetime
    party_size: int
    status: str = "confirmed"


class Promotion(BaseModel):
    id: str = Field(default_factory=new_id)
    store_id: str
    menu_item_id: str | None = None
    description: str
    discount_pct: float
    reason: str
    expires_at: datetime


class Refund(BaseModel):
    id: str = Field(default_factory=new_id)
    order_id: str
    amount: Decimal
    reason: str
    decided_by: str


class Escalation(BaseModel):
    id: str = Field(default_factory=new_id)
    order_id: str | None = None
    store_id: str | None = None
    customer_id: str | None = None
    reason: str
    status: str = "open"
    assigned_to: str | None = None
    created_at: datetime = Field(default_factory=utcnow)


class Delivery(BaseModel):
    id: str = Field(default_factory=new_id)
    order_id: str
    courier_id: str | None = None
    status: str = "pending"
    eta: datetime | None = None


class ToolResult(BaseModel):
    """Uniform envelope every domain-agent tool endpoint returns.

    The Orchestrator relies on `requires_human` to short-circuit the
    tool-calling loop regardless of which agent produced the result.
    """

    ok: bool
    data: dict = Field(default_factory=dict)
    requires_human: bool = False
    human_reason: str | None = None
