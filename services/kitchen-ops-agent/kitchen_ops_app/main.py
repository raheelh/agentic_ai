from __future__ import annotations

import asyncio
import os
from contextlib import asynccontextmanager

import structlog
from fastapi import FastAPI
from savora_common.config import settings
from savora_common.events.bus import EventBus
from savora_common.guardrails.policy import GuardrailEngine
from savora_common.http import create_app

from kitchen_ops_app.consumers import DEFAULT_PREP_SECONDS, build_order_created_handler
from kitchen_ops_app.forecasting import DemandForecastStore
from kitchen_ops_app.repository import PostgresInventoryRepository
from kitchen_ops_app.scheduler import near_expiry_scan_loop
from kitchen_ops_app.tools import build_tool_registry

logger = structlog.get_logger(__name__)

NEAR_EXPIRY_SCAN_INTERVAL_SECONDS = int(os.environ.get("SAVORA_NEAR_EXPIRY_SCAN_SECONDS", "3600"))
PREP_SECONDS = float(os.environ.get("SAVORA_PREP_SECONDS", str(DEFAULT_PREP_SECONDS)))


@asynccontextmanager
async def lifespan(app: FastAPI):
    event_bus = EventBus()
    await event_bus.start()

    repo = PostgresInventoryRepository()
    forecast_store = DemandForecastStore(settings.redis_url)
    guardrails = GuardrailEngine()

    registry = build_tool_registry(repo, forecast_store, event_bus, guardrails)
    registry.mount(app, "kitchen-ops-agent")

    order_created_handler = build_order_created_handler(
        repo, forecast_store, event_bus, guardrails, prep_seconds=PREP_SECONDS
    )

    async def dispatch(payload: dict) -> None:
        if payload.get("event_type") == "order.created":
            await order_created_handler(payload)

    await event_bus.subscribe(["orders.events"], group_id="kitchen-ops-agent", handler=dispatch)

    scan_task = asyncio.create_task(near_expiry_scan_loop(repo, event_bus, NEAR_EXPIRY_SCAN_INTERVAL_SECONDS))

    app.state.event_bus = event_bus
    app.state.forecast_store = forecast_store

    yield

    scan_task.cancel()
    await forecast_store.aclose()
    await event_bus.stop()


app = create_app("kitchen-ops-agent", lifespan=lifespan)
