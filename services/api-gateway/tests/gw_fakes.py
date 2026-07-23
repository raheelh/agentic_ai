"""Fake stand-in for the Orchestrator HTTP client."""

from __future__ import annotations


class FakeOrchestratorClient:
    def __init__(self, response: dict | None = None, raise_error: bool = False) -> None:
        self.response = response or {
            "reply": "ok",
            "escalated": False,
            "escalation_reason": None,
            "used_fallback": False,
        }
        self.raise_error = raise_error
        self.calls: list[tuple[str, dict]] = []

    async def post_tool(self, path: str, payload: dict, trace_id: str | None = None) -> dict:
        self.calls.append((path, payload))
        if self.raise_error:
            raise ConnectionError("orchestrator down")
        return self.response
