"""Thin HTTP client for agent-to-agent calls (e.g. Orchestrator invoking a
domain agent's tool endpoint, Guest Experience checking active promos with
Pricing & Promotions). Retries transient failures; does not retry 4xx since
those are guardrail/validation rejections, not transient errors.
"""

from __future__ import annotations

from typing import Any

import httpx
import structlog
from tenacity import retry, retry_if_exception_type, stop_after_attempt, wait_exponential

logger = structlog.get_logger(__name__)


class ServiceCallError(RuntimeError):
    pass


class ServiceClient:
    def __init__(self, base_url: str, timeout: float = 5.0) -> None:
        self.base_url = base_url.rstrip("/")
        self._client = httpx.AsyncClient(base_url=self.base_url, timeout=timeout)

    async def aclose(self) -> None:
        await self._client.aclose()

    @retry(
        reraise=True,
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=0.2, max=2),
        retry=retry_if_exception_type((httpx.ConnectError, httpx.ReadTimeout, httpx.RemoteProtocolError)),
    )
    async def post_tool(self, tool_path: str, payload: dict, trace_id: str | None = None) -> dict[str, Any]:
        headers = {"x-trace-id": trace_id} if trace_id else {}
        response = await self._client.post(tool_path, json=payload, headers=headers)
        if response.status_code >= 500:
            raise ServiceCallError(f"{self.base_url}{tool_path} returned {response.status_code}")
        response.raise_for_status()
        return response.json()

    @retry(
        reraise=True,
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=0.2, max=2),
        retry=retry_if_exception_type((httpx.ConnectError, httpx.ReadTimeout)),
    )
    async def get_catalog(self) -> list[dict[str, Any]]:
        response = await self._client.get("/tools/catalog")
        response.raise_for_status()
        return response.json()
