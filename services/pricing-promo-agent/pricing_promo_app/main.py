from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI
from savora_common.config import settings
from savora_common.events.bus import EventBus
from savora_common.guardrails.policy import GuardrailEngine
from savora_common.http import ServiceClient, create_app

from pricing_promo_app.consumers import build_inventory_near_expiry_handler
from pricing_promo_app.promotions import PromotionStore
from pricing_promo_app.tools import build_tool_registry


@asynccontextmanager
async def lifespan(app: FastAPI):
    event_bus = EventBus()
    await event_bus.start()

    promotion_store = PromotionStore(settings.redis_url)
    kitchen_ops_client = ServiceClient(settings.kitchen_ops_url)
    guardrails = GuardrailEngine()

    registry = build_tool_registry(promotion_store, kitchen_ops_client, guardrails)
    registry.mount(app, "pricing-promo-agent")

    near_expiry_handler = build_inventory_near_expiry_handler(promotion_store, guardrails)

    async def dispatch(payload: dict) -> None:
        if payload.get("event_type") == "inventory.near_expiry":
            await near_expiry_handler(payload)

    await event_bus.subscribe(["inventory.events"], group_id="pricing-promo-agent", handler=dispatch)

    app.state.event_bus = event_bus
    app.state.promotion_store = promotion_store

    yield

    await kitchen_ops_client.aclose()
    await promotion_store.aclose()
    await event_bus.stop()


app = create_app("pricing-promo-agent", lifespan=lifespan)
