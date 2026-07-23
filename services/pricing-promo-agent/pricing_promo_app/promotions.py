"""Promotion storage: promotions are inherently time-bound, so they live in
Redis with a TTL matching their expiry rather than in Postgres -- once a
promotion's TTL lapses it simply stops showing up in `list_active`, with no
cleanup job required.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import redis.asyncio as redis


class PromotionStore:
    def __init__(self, redis_url: str, redis_client: redis.Redis | None = None) -> None:
        self._redis = redis_client or redis.from_url(redis_url, decode_responses=True)

    def _key(self, store_id: str, promotion_id: str) -> str:
        return f"savora:promotion:{store_id}:{promotion_id}"

    async def create(
        self,
        *,
        store_id: str,
        description: str,
        discount_pct: float,
        reason: str,
        menu_item_id: str | None = None,
        expires_in_hours: float = 24.0,
    ) -> dict:
        promotion_id = str(uuid4())
        expires_at = datetime.now(UTC) + timedelta(hours=expires_in_hours)
        promotion = {
            "id": promotion_id,
            "store_id": store_id,
            "menu_item_id": menu_item_id,
            "description": description,
            "discount_pct": discount_pct,
            "reason": reason,
            "expires_at": expires_at.isoformat(),
        }
        ttl_seconds = max(int(expires_in_hours * 3600), 1)
        await self._redis.set(self._key(store_id, promotion_id), json.dumps(promotion), ex=ttl_seconds)
        return promotion

    async def list_active(self, store_id: str) -> list[dict]:
        pattern = self._key(store_id, "*")
        promotions = []
        async for key in self._redis.scan_iter(match=pattern):
            raw = await self._redis.get(key)
            if raw:
                promotions.append(json.loads(raw))
        return promotions

    async def aclose(self) -> None:
        await self._redis.aclose()
