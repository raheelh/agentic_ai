"""OpenTelemetry tracing setup, shared by every service.

`trace_id` from the propagated context is what lets a single guest turn be
followed across the API Gateway -> Orchestrator -> domain agent -> Kafka
event -> another domain agent, which is the backbone of the "did the fix
actually work" story during an incident (see docs/RUNBOOK.md).
"""

from __future__ import annotations

from fastapi import FastAPI
from opentelemetry import trace
from opentelemetry.exporter.otlp.proto.grpc.trace_exporter import OTLPSpanExporter
from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
from opentelemetry.sdk.resources import SERVICE_NAME, Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor

from savora_common.config import Settings
from savora_common.config import settings as default_settings


def configure_tracing(app: FastAPI, service_name: str, settings: Settings | None = None) -> trace.Tracer:
    settings = settings or default_settings
    resource = Resource.create({SERVICE_NAME: service_name, "deployment.environment": settings.savora_env})
    provider = TracerProvider(resource=resource)
    exporter = OTLPSpanExporter(endpoint=settings.otel_exporter_otlp_endpoint, insecure=True)
    provider.add_span_processor(BatchSpanProcessor(exporter))
    trace.set_tracer_provider(provider)

    FastAPIInstrumentor.instrument_app(app)

    return trace.get_tracer(service_name)


def current_trace_id() -> str | None:
    span = trace.get_current_span()
    ctx = span.get_span_context()
    if ctx is None or ctx.trace_id == 0:
        return None
    return format(ctx.trace_id, "032x")
