"""Turns a domain agent's Python functions into the HTTP tool contract every
other service (chiefly the Orchestrator) expects: `GET /tools/catalog` to
discover what's available, `POST /tools/{name}` to invoke one.

Using this in every domain agent means the Orchestrator's tool-aggregation
code (services/orchestrator-agent/orchestrator_app/catalog.py) never needs
agent-specific logic -- and a tool registered here is *also* directly
invocable by another domain agent over plain HTTP (e.g. Guest Experience
calling Pricing & Promotions for a live price), not just by the LLM loop.
"""

from __future__ import annotations

import structlog
from fastapi import FastAPI, HTTPException, Request

from savora_common.llm.client import ToolHandler, ToolSpec
from savora_common.models import ToolResult
from savora_common.observability.metrics import TOOL_CALL_ERRORS

logger = structlog.get_logger(__name__)


class ToolRegistry:
    def __init__(self) -> None:
        self._tools: dict[str, ToolSpec] = {}

    def register(self, name: str, description: str, input_schema: dict):
        def decorator(fn: ToolHandler) -> ToolHandler:
            self._tools[name] = ToolSpec(
                name=name, description=description, input_schema=input_schema, handler=fn
            )
            return fn

        return decorator

    def as_list(self) -> list[ToolSpec]:
        return list(self._tools.values())

    def get(self, name: str) -> ToolSpec | None:
        return self._tools.get(name)

    def mount(self, app: FastAPI, service_name: str) -> None:
        @app.get("/tools/catalog", include_in_schema=False)
        async def catalog() -> list[dict]:
            return [
                {"name": t.name, "description": t.description, "input_schema": t.input_schema}
                for t in self._tools.values()
            ]

        @app.post("/tools/{tool_name}", include_in_schema=False)
        async def invoke(tool_name: str, payload: dict, request: Request) -> dict:
            spec = self._tools.get(tool_name)
            if spec is None:
                raise HTTPException(status_code=404, detail=f"unknown tool '{tool_name}'")
            trace_id = request.headers.get("x-trace-id")
            try:
                result: ToolResult = await spec.handler(payload)
            except Exception as exc:
                TOOL_CALL_ERRORS.labels(service=service_name, tool_name=tool_name).inc()
                logger.exception("tool_invocation_failed", tool=tool_name, trace_id=trace_id)
                result = ToolResult(ok=False, data={"error": str(exc)})
            return result.model_dump(mode="json")
