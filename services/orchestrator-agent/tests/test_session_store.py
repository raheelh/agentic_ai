import fakeredis.aioredis
import pytest
from orchestrator_app.session_store import SessionStore


@pytest.fixture
def store() -> SessionStore:
    fake = fakeredis.aioredis.FakeRedis(decode_responses=True)
    return SessionStore(redis_url="redis://unused", redis_client=fake)


@pytest.mark.asyncio
async def test_load_new_session_returns_empty_state(store: SessionStore):
    state = await store.load("session-1", channel="web", store_id="store-1")
    assert state.session_id == "session-1"
    assert state.store_id == "store-1"
    assert state.history == []


@pytest.mark.asyncio
async def test_save_then_load_round_trips_history(store: SessionStore):
    state = await store.load("session-2", channel="chat")
    state.append("user", "hi there")
    state.append("assistant", "hello! how can I help?")
    await store.save(state)

    reloaded = await store.load("session-2", channel="chat")
    assert reloaded.history == [
        {"role": "user", "content": "hi there"},
        {"role": "assistant", "content": "hello! how can I help?"},
    ]


@pytest.mark.asyncio
async def test_history_window_is_bounded(store: SessionStore):
    state = await store.load("session-3", channel="web")
    for i in range(30):
        state.append("user", f"message {i}")
    assert len(state.history) == 20
    assert state.history[0]["content"] == "message 10"
    assert state.history[-1]["content"] == "message 29"
