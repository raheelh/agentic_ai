from fastapi import FastAPI
from fastapi.testclient import TestClient
from gateway_app.routes import router
from gw_fakes import FakeOrchestratorClient
from savora_common.events.bus import InMemoryEventBus


def make_client(
    orchestrator=None, event_bus=None
) -> tuple[TestClient, InMemoryEventBus, FakeOrchestratorClient]:
    app = FastAPI()
    app.include_router(router)
    app.state.orchestrator_client = orchestrator or FakeOrchestratorClient()
    app.state.event_bus = event_bus or InMemoryEventBus()
    return TestClient(app), app.state.event_bus, app.state.orchestrator_client


def test_turns_forwards_to_orchestrator_and_returns_reply():
    orchestrator = FakeOrchestratorClient(
        response={
            "reply": "Here's the menu",
            "escalated": False,
            "escalation_reason": None,
            "used_fallback": False,
        }
    )
    client, _, _ = make_client(orchestrator=orchestrator)

    response = client.post(
        "/v1/turns",
        json={"session_id": "s1", "channel": "web", "message": "what's on the menu?"},
    )
    assert response.status_code == 200
    assert response.json()["reply"] == "Here's the menu"
    assert orchestrator.calls[0][0] == "/v1/turns"


def test_turns_returns_503_when_orchestrator_unreachable():
    client, _, _ = make_client(orchestrator=FakeOrchestratorClient(raise_error=True))
    response = client.post("/v1/turns", json={"session_id": "s1", "channel": "web", "message": "hi"})
    assert response.status_code == 503


def test_feedback_publishes_event():
    client, bus, _ = make_client()
    response = client.post(
        "/v1/feedback",
        json={"store_id": "store-1", "channel": "web", "text": "food was cold", "order_id": "order-1"},
    )
    assert response.status_code == 200
    assert response.json()["accepted"] is True
    assert len(bus.published) == 1
    topic, payload = bus.published[0]
    assert topic == "feedback.events"
    assert payload["event_type"] == "feedback.received"
    assert payload["raw_text"] == "food was cold"
