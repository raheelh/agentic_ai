"""Prometheus metrics shared across services.

Scraped by the Prometheus that also feeds the Argo Rollouts AnalysisTemplate
(deploy/helm/savora-agent/templates/analysistemplate.yaml) — the same error
rate/latency numbers that page a human are what gate an automated blue/green
promotion.
"""

from __future__ import annotations

import time

from fastapi import FastAPI, Request
from prometheus_client import CONTENT_TYPE_LATEST, Counter, Histogram, generate_latest
from starlette.responses import Response

REQUEST_LATENCY = Histogram(
    "savora_http_request_duration_seconds",
    "HTTP request latency",
    ["service", "route", "method", "status"],
)
REQUEST_COUNT = Counter(
    "savora_http_requests_total",
    "HTTP requests",
    ["service", "route", "method", "status"],
)
TOOL_CALL_ERRORS = Counter(
    "savora_tool_call_errors_total",
    "Tool invocation errors",
    ["service", "tool_name"],
)
GUARDRAIL_REJECTIONS = Counter(
    "savora_guardrail_rejections_total",
    "Guardrail decisions that required a human",
    ["service", "action"],
)
LLM_TOKENS = Counter(
    "savora_llm_tokens_total",
    "LLM tokens consumed",
    ["service", "direction"],  # direction: input|output
)


def mount_metrics(app: FastAPI, service_name: str) -> None:
    @app.middleware("http")
    async def _metrics_middleware(request: Request, call_next):
        start = time.perf_counter()
        response = await call_next(request)
        duration = time.perf_counter() - start
        route = request.scope.get("route")
        route_path = route.path if route else request.url.path
        labels = dict(
            service=service_name, route=route_path, method=request.method, status=str(response.status_code)
        )
        REQUEST_LATENCY.labels(**labels).observe(duration)
        REQUEST_COUNT.labels(**labels).inc()
        return response

    @app.get("/metrics", include_in_schema=False)
    async def metrics() -> Response:
        return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)
