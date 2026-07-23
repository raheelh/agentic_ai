"""Redis-backed conversation/session state for the Orchestrator.

Kept intentionally small: conversation history (for the LLM), cart-in-
progress fields, and identity resolution (customer/store) once known. Nothing
here is a system of record — Postgres (via the domain agents) is — this is
just enough to keep one guest's multi-turn conversation coherent across
horizontally-scaled Orchestrator pods.
"""

from __future__ import annotations

import json

import redis.asyncio as redis
from pydantic import BaseModel, Field

SESSION_TTL_SECONDS = 60 * 60 * 2  # 2 hours of inactivity expires a session


class SessionState(BaseModel):
    session_id: str
    channel: str
    store_id: str | None = None
    customer_id: str | None = None
    history: list[dict] = Field(default_factory=list)

    def as_messages(self) -> list[dict]:
        return [{"role": m["role"], "content": m["content"]} for m in self.history]

    def append(self, role: str, content: str) -> None:
        self.history.append({"role": role, "content": content})
        # Bound the window so context doesn't grow unboundedly across a long
        # guest conversation; the last N turns are almost always sufficient.
        if len(self.history) > 20:
            self.history = self.history[-20:]


class SessionStore:
    def __init__(self, redis_url: str, redis_client: redis.Redis | None = None) -> None:
        # `redis_client` is injectable so tests can pass a fakeredis instance
        # instead of talking to a real server.
        self._redis = redis_client or redis.from_url(redis_url, decode_responses=True)

    def _key(self, session_id: str) -> str:
        return f"savora:session:{session_id}"

    async def load(self, session_id: str, channel: str, store_id: str | None = None) -> SessionState:
        raw = await self._redis.get(self._key(session_id))
        if raw is None:
            return SessionState(session_id=session_id, channel=channel, store_id=store_id)
        data = json.loads(raw)
        return SessionState(**data)

    async def save(self, state: SessionState) -> None:
        await self._redis.set(self._key(state.session_id), state.model_dump_json(), ex=SESSION_TTL_SECONDS)

    async def aclose(self) -> None:
        await self._redis.aclose()
