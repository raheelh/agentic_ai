"""Common FastAPI app construction: every service gets the same logging,
tracing, metrics, and health-check wiring so operational tooling (Grafana
dashboards, Argo Rollouts AnalysisTemplates, k8s probes) works identically
regardless of which agent it's pointed at.
"""

from __future__ import annotations

from collections.abc import Callable
from contextlib import AbstractAsyncContextManager

from fastapi import FastAPI

from savora_common.observability.logging import configure_logging
from savora_common.observability.metrics import mount_metrics
from savora_common.observability.tracing import configure_tracing

LifespanCM = Callable[[FastAPI], AbstractAsyncContextManager[None]]


def create_app(service_name: str, lifespan: LifespanCM | None = None) -> FastAPI:
    configure_logging(service_name)

    app = FastAPI(title=service_name, lifespan=lifespan)

    configure_tracing(app, service_name)
    mount_metrics(app, service_name)

    @app.get("/health", include_in_schema=False)
    async def health() -> dict:
        return {"status": "ok", "service": service_name}

    @app.get("/health/ready", include_in_schema=False)
    async def ready() -> dict:
        return {"status": "ready", "service": service_name}

    return app
