from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI
from savora_common.config import settings
from savora_common.events.bus import EventBus
from savora_common.http import ServiceClient, create_app

from guest_experience_app.repository import PostgresMenuRepository
from guest_experience_app.tools import build_tool_registry


@asynccontextmanager
async def lifespan(app: FastAPI):
    event_bus = EventBus()
    await event_bus.start()

    pricing_client = ServiceClient(settings.pricing_promo_url)
    repo = PostgresMenuRepository()

    registry = build_tool_registry(repo, event_bus, pricing_client)
    registry.mount(app, "guest-experience-agent")

    app.state.event_bus = event_bus
    app.state.pricing_client = pricing_client

    yield

    await pricing_client.aclose()
    await event_bus.stop()


app = create_app("guest-experience-agent", lifespan=lifespan)
