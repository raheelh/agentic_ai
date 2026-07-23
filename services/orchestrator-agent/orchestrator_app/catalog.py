"""Aggregates every domain agent's tool catalog into the flat `ToolSpec` list
Claude sees. This is what makes the Orchestrator open/closed with respect to
the rest of the fleet: onboarding a new domain agent means adding one entry
to AGENT_URLS in app/main.py, not touching prompt or routing logic here.
"""

from __future__ import annotations

from collections.abc import Callable

import structlog
from savora_common.http.service_client import ServiceClient
from savora_common.llm.client import ToolSpec
from savora_common.models import ToolResult
from savora_common.observability.metrics import TOOL_CALL_ERRORS

logger = structlog.get_logger(__name__)

TraceIdGetter = Callable[[], str | None]


async def build_tool_catalog(
    clients: dict[str, ServiceClient], trace_id_getter: TraceIdGetter
) -> list[ToolSpec]:
    tools: list[ToolSpec] = []
    for agent_name, client in clients.items():
        try:
            catalog = await client.get_catalog()
        except Exception:
            logger.exception("tool_catalog_fetch_failed", agent=agent_name)
            continue
        for entry in catalog:
            tools.append(
                ToolSpec(
                    name=entry["name"],
                    description=entry["description"],
                    input_schema=entry["input_schema"],
                    handler=_make_handler(agent_name, entry["name"], client, trace_id_getter),
                )
            )
        logger.info("tool_catalog_loaded", agent=agent_name, tool_count=len(catalog))
    return tools


def _make_handler(agent_name: str, tool_name: str, client: ServiceClient, trace_id_getter: TraceIdGetter):
    async def _handler(tool_input: dict) -> ToolResult:
        try:
            response = await client.post_tool(f"/tools/{tool_name}", tool_input, trace_id=trace_id_getter())
            return ToolResult(**response)
        except Exception as exc:
            TOOL_CALL_ERRORS.labels(service="orchestrator-agent", tool_name=tool_name).inc()
            logger.exception("tool_call_failed", agent=agent_name, tool=tool_name)
            return ToolResult(ok=False, data={"error": str(exc)})

    return _handler
