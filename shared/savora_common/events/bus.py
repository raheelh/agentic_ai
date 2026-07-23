"""Event bus abstraction: aiokafka in every real deployment, an in-process
pub/sub for unit tests and offline scripts. Both implement the same tiny
interface so a domain agent's consumer code never has to know which one it's
talking to.
"""

from __future__ import annotations

import asyncio
import json
from collections.abc import Awaitable, Callable
from typing import Protocol

import structlog
from aiokafka import AIOKafkaConsumer, AIOKafkaProducer

from savora_common.config import Settings
from savora_common.config import settings as default_settings
from savora_common.events.schemas import BaseEvent

logger = structlog.get_logger(__name__)

EventHandler = Callable[[dict], Awaitable[None]]


class EventBusProtocol(Protocol):
    async def start(self) -> None: ...
    async def stop(self) -> None: ...
    async def publish(self, topic: str, event: BaseEvent) -> None: ...
    async def subscribe(self, topics: list[str], group_id: str, handler: EventHandler) -> None: ...


class EventBus:
    """Kafka/Redpanda-backed implementation used in every real deployment."""

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or default_settings
        self._producer: AIOKafkaProducer | None = None
        self._consumer_tasks: list[asyncio.Task] = []

    async def start(self) -> None:
        self._producer = AIOKafkaProducer(
            bootstrap_servers=self.settings.kafka_bootstrap_servers,
            security_protocol=self.settings.kafka_security_protocol,
            value_serializer=lambda v: json.dumps(v).encode("utf-8"),
        )
        await self._producer.start()

    async def stop(self) -> None:
        for task in self._consumer_tasks:
            task.cancel()
        self._consumer_tasks.clear()
        if self._producer is not None:
            await self._producer.stop()

    async def publish(self, topic: str, event: BaseEvent) -> None:
        if self._producer is None:
            raise RuntimeError("EventBus.start() must be called before publish()")
        payload = json.loads(event.model_dump_json())
        await self._producer.send_and_wait(topic, payload, key=event.store_id.encode("utf-8"))
        logger.info(
            "event_published",
            topic=topic,
            event_type=payload.get("event_type"),
            event_id=payload.get("event_id"),
        )

    async def subscribe(self, topics: list[str], group_id: str, handler: EventHandler) -> None:
        consumer = AIOKafkaConsumer(
            *topics,
            bootstrap_servers=self.settings.kafka_bootstrap_servers,
            security_protocol=self.settings.kafka_security_protocol,
            group_id=group_id,
            value_deserializer=lambda v: json.loads(v.decode("utf-8")),
            auto_offset_reset="earliest",
            enable_auto_commit=True,
        )
        await consumer.start()

        async def _run() -> None:
            try:
                async for msg in consumer:
                    try:
                        await handler(msg.value)
                    except Exception:
                        logger.exception("event_handler_failed", topic=msg.topic, value=msg.value)
            finally:
                await consumer.stop()

        task = asyncio.create_task(_run())
        self._consumer_tasks.append(task)


class InMemoryEventBus:
    """Same interface as EventBus, backed by plain Python dispatch. Used by
    unit tests and local one-off scripts so they don't need Redpanda running.
    """

    def __init__(self) -> None:
        self._subscribers: dict[str, list[EventHandler]] = {}
        self.published: list[tuple[str, dict]] = []

    async def start(self) -> None:
        return None

    async def stop(self) -> None:
        return None

    async def publish(self, topic: str, event: BaseEvent) -> None:
        payload = json.loads(event.model_dump_json())
        self.published.append((topic, payload))
        for handler in self._subscribers.get(topic, []):
            await handler(payload)

    async def subscribe(self, topics: list[str], group_id: str, handler: EventHandler) -> None:
        del group_id  # not meaningful without a real broker
        for topic in topics:
            self._subscribers.setdefault(topic, []).append(handler)
