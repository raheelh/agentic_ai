from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI
from savora_common.config import settings
from savora_common.events.bus import EventBus
from savora_common.http import ServiceClient, create_app

from gateway_app.routes import router


@asynccontextmanager
async def lifespan(app: FastAPI):
    event_bus = EventBus()
    await event_bus.start()

    orchestrator_client = ServiceClient(settings.orchestrator_url)

    app.state.event_bus = event_bus
    app.state.orchestrator_client = orchestrator_client

    yield

    await orchestrator_client.aclose()
    await event_bus.stop()


app = create_app("api-gateway", lifespan=lifespan)
app.include_router(router)
