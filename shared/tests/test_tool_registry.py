from fastapi import FastAPI
from fastapi.testclient import TestClient
from savora_common.http.tool_registry import ToolRegistry
from savora_common.models import ToolResult


def build_app() -> FastAPI:
    registry = ToolRegistry()

    @registry.register(
        name="ping",
        description="Replies pong.",
        input_schema={"type": "object", "properties": {}},
    )
    async def ping(_payload: dict) -> ToolResult:
        return ToolResult(ok=True, data={"pong": True})

    @registry.register(
        name="boom",
        description="Always raises.",
        input_schema={"type": "object", "properties": {}},
    )
    async def boom(_payload: dict) -> ToolResult:
        raise RuntimeError("kaboom")

    app = FastAPI()
    registry.mount(app, "test-service")
    return app


def test_catalog_lists_registered_tools():
    client = TestClient(build_app())
    response = client.get("/tools/catalog")
    assert response.status_code == 200
    names = {t["name"] for t in response.json()}
    assert names == {"ping", "boom"}


def test_invoke_known_tool_returns_result():
    client = TestClient(build_app())
    response = client.post("/tools/ping", json={})
    assert response.status_code == 200
    assert response.json() == {
        "ok": True,
        "data": {"pong": True},
        "requires_human": False,
        "human_reason": None,
    }


def test_invoke_unknown_tool_404s():
    client = TestClient(build_app())
    response = client.post("/tools/does-not-exist", json={})
    assert response.status_code == 404


def test_invoke_tool_that_raises_returns_ok_false_not_500():
    client = TestClient(build_app())
    response = client.post("/tools/boom", json={})
    assert response.status_code == 200
    body = response.json()
    assert body["ok"] is False
    assert "kaboom" in body["data"]["error"]
