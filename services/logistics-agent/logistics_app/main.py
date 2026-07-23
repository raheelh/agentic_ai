from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI
from savora_common.events.bus import EventBus
from savora_common.http import create_app

from logistics_app.consumers import build_order_ready_handler
from logistics_app.repository import PostgresDeliveryRepository
from logistics_app.tools import build_tool_registry


@asynccontextmanager
async def lifespan(app: FastAPI):
    event_bus = EventBus()
    await event_bus.start()

    repo = PostgresDeliveryRepository()

    registry = build_tool_registry(repo)
    registry.mount(app, "logistics-agent")

    order_ready_handler = build_order_ready_handler(repo, event_bus)

    async def dispatch(payload: dict) -> None:
        if payload.get("event_type") == "order.ready":
            await order_ready_handler(payload)

    await event_bus.subscribe(["orders.events"], group_id="logistics-agent", handler=dispatch)

    app.state.event_bus = event_bus

    yield

    await event_bus.stop()


app = create_app("logistics-agent", lifespan=lifespan)
