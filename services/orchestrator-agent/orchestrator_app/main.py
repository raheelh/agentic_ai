from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI
from savora_common.config import settings
from savora_common.http import ServiceClient, create_app
from savora_common.observability.tracing import current_trace_id

from orchestrator_app.catalog import build_tool_catalog
from orchestrator_app.routes import router
from orchestrator_app.session_store import SessionStore

AGENT_URLS = {
    "guest-experience": settings.guest_experience_url,
    "kitchen-ops": settings.kitchen_ops_url,
    "pricing-promo": settings.pricing_promo_url,
    "guest-care": settings.guest_care_url,
    "logistics": settings.logistics_url,
}


@asynccontextmanager
async def lifespan(app: FastAPI):
    clients = {name: ServiceClient(url) for name, url in AGENT_URLS.items()}
    app.state.clients = clients
    app.state.session_store = SessionStore(settings.redis_url)
    app.state.tools = await build_tool_catalog(clients, trace_id_getter=current_trace_id)
    yield
    for client in clients.values():
        await client.aclose()
    await app.state.session_store.aclose()


app = create_app("orchestrator-agent", lifespan=lifespan)
app.include_router(router)
