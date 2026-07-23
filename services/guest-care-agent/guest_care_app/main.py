from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI
from savora_common.config import settings
from savora_common.events.bus import EventBus
from savora_common.guardrails.policy import GuardrailEngine
from savora_common.http import create_app
from savora_common.llm.client import LLMClient

from guest_care_app.consumers import build_feedback_received_handler
from guest_care_app.repository import PostgresGuestCareRepository
from guest_care_app.tools import build_tool_registry


@asynccontextmanager
async def lifespan(app: FastAPI):
    event_bus = EventBus()
    await event_bus.start()

    repo = PostgresGuestCareRepository()
    llm_client = LLMClient()
    guardrails = GuardrailEngine()

    registry = build_tool_registry(repo, llm_client, guardrails, settings)
    registry.mount(app, "guest-care-agent")

    feedback_handler = build_feedback_received_handler(repo, llm_client, settings)

    async def dispatch(payload: dict) -> None:
        if payload.get("event_type") == "feedback.received":
            await feedback_handler(payload)

    await event_bus.subscribe(["feedback.events"], group_id="guest-care-agent", handler=dispatch)

    app.state.event_bus = event_bus

    yield

    await event_bus.stop()


app = create_app("guest-care-agent", lifespan=lifespan)
