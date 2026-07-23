"""Lightweight demand forecasting: an exponentially-weighted moving average
per (store, menu item), blended with a day-of-week-specific EWMA so a busy
Friday doesn't get diluted by a quiet Tuesday. Deliberately simple and
swappable -- `record_order`/`forecast` is the whole interface kitchen-ops
depends on, so replacing this with a real ML model later is a one-file
change.

State lives in Redis, not process memory, because this service runs as
multiple horizontally-scaled pods (see deploy/helm values.yaml) and forecast
state must survive a pod restart and be shared across replicas.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime

import redis.asyncio as redis

ALPHA = 0.3  # weight given to the newest observation


class DemandForecastStore:
    def __init__(self, redis_url: str, redis_client: redis.Redis | None = None) -> None:
        self._redis = redis_client or redis.from_url(redis_url, decode_responses=True)

    def _key(self, store_id: str, menu_item_id: str) -> str:
        return f"savora:forecast:{store_id}:{menu_item_id}"

    async def record_order(self, store_id: str, menu_item_id: str, quantity: int) -> None:
        key = self._key(store_id, menu_item_id)
        raw = await self._redis.get(key)
        day_of_week = str(datetime.now(UTC).weekday())

        if raw is None:
            state = {"ewma": float(quantity), "by_dow": {day_of_week: float(quantity)}, "samples": 1}
        else:
            state = json.loads(raw)
            state["ewma"] = ALPHA * quantity + (1 - ALPHA) * state["ewma"]
            prev_dow = state["by_dow"].get(day_of_week, state["ewma"])
            state["by_dow"][day_of_week] = ALPHA * quantity + (1 - ALPHA) * prev_dow
            state["samples"] = state.get("samples", 0) + 1

        await self._redis.set(key, json.dumps(state))

    async def forecast(self, store_id: str, menu_item_id: str, for_day_of_week: int | None = None) -> dict:
        key = self._key(store_id, menu_item_id)
        raw = await self._redis.get(key)
        if raw is None:
            return {"expected_quantity": 0.0, "samples": 0, "confidence": "none"}

        state = json.loads(raw)
        dow = str(for_day_of_week if for_day_of_week is not None else datetime.now(UTC).weekday())
        dow_value = state["by_dow"].get(dow, state["ewma"])
        # Blend the day-of-week estimate with the overall EWMA so a thin
        # history for a given weekday doesn't produce a wild outlier.
        expected = 0.6 * dow_value + 0.4 * state["ewma"]
        samples = state.get("samples", 0)
        confidence = "low" if samples < 5 else "medium" if samples < 20 else "high"
        return {"expected_quantity": round(expected, 2), "samples": samples, "confidence": confidence}

    async def aclose(self) -> None:
        await self._redis.aclose()
