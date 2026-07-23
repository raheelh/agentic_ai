import pytest
from orchestrator_app.catalog import build_tool_catalog


class FakeServiceClient:
    def __init__(self, catalog: list[dict], tool_responses: dict[str, dict]):
        self._catalog = catalog
        self._tool_responses = tool_responses

    async def get_catalog(self):
        return self._catalog

    async def post_tool(self, tool_path: str, payload: dict, trace_id=None):
        tool_name = tool_path.rsplit("/", 1)[-1]
        return self._tool_responses[tool_name]


@pytest.mark.asyncio
async def test_build_tool_catalog_aggregates_across_agents():
    guest_experience = FakeServiceClient(
        catalog=[
            {"name": "search_menu", "description": "search the menu", "input_schema": {"type": "object"}},
        ],
        tool_responses={"search_menu": {"ok": True, "data": {"items": []}}},
    )
    kitchen_ops = FakeServiceClient(
        catalog=[
            {"name": "check_inventory", "description": "check stock", "input_schema": {"type": "object"}},
        ],
        tool_responses={"check_inventory": {"ok": True, "data": {"qty": 10}}},
    )

    tools = await build_tool_catalog(
        {"guest-experience": guest_experience, "kitchen-ops": kitchen_ops},
        trace_id_getter=lambda: None,
    )

    names = {t.name for t in tools}
    assert names == {"search_menu", "check_inventory"}


@pytest.mark.asyncio
async def test_tool_handler_forwards_to_owning_service_and_wraps_result():
    guest_experience = FakeServiceClient(
        catalog=[{"name": "search_menu", "description": "d", "input_schema": {}}],
        tool_responses={"search_menu": {"ok": True, "data": {"items": [{"name": "Pizza"}]}}},
    )
    tools = await build_tool_catalog({"guest-experience": guest_experience}, trace_id_getter=lambda: None)
    result = await tools[0].handler({"query": "pizza"})
    assert result.ok
    assert result.data["items"][0]["name"] == "Pizza"


@pytest.mark.asyncio
async def test_catalog_fetch_failure_is_skipped_not_fatal():
    class BrokenClient:
        async def get_catalog(self):
            raise ConnectionError("boom")

    tools = await build_tool_catalog({"flaky-agent": BrokenClient()}, trace_id_getter=lambda: None)
    assert tools == []
