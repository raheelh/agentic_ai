"""Fake stand-in for the Kitchen Ops HTTP client."""

from __future__ import annotations


class FakeKitchenOpsClient:
    def __init__(self, near_expiry_items: list[dict] | None = None) -> None:
        self.near_expiry_items = near_expiry_items or []
        self.calls: list[tuple[str, dict]] = []

    async def post_tool(self, tool_path: str, payload: dict, trace_id: str | None = None) -> dict:
        self.calls.append((tool_path, payload))
        if tool_path == "/tools/list_near_expiry":
            return {"ok": True, "data": {"items": self.near_expiry_items}}
        return {"ok": False, "data": {"error": f"unhandled tool {tool_path}"}}
