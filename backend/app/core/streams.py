"""Redis Streams + pub/sub helpers — the low-latency hot path (ADR-0001).

Why Streams (not the task queue) for the pipeline: ordered, replayable, at-least-once
delivery with consumer groups and backpressure, and no broker round-trip between stages.
Why pub/sub for SSE: ephemeral fan-out to whichever API node holds a client's connection.
"""
from __future__ import annotations

from collections.abc import AsyncIterator
from typing import Any

import redis.asyncio as aioredis
import structlog

from app.core.config import settings
from app.core.redis import get_redis

logger = structlog.get_logger(__name__)


class StreamBus:
    """Thin wrapper over Redis Streams with consumer-group semantics."""

    def __init__(self, redis: aioredis.Redis | None = None) -> None:
        self._redis = redis or get_redis()

    async def publish(self, stream: str, payload: dict[str, Any]) -> str:
        """XADD a payload. Values must be str/bytes/int/float; callers pre-serialize
        complex fields to JSON. MAXLEN caps memory (approximate trimming)."""
        return await self._redis.xadd(
            stream, payload, maxlen=settings.STREAM_MAX_LEN, approximate=True
        )

    async def ensure_group(self, stream: str, group: str) -> None:
        """Create the consumer group, tolerating 'already exists'. mkstream=True so the
        group can be created before the first message is produced."""
        try:
            await self._redis.xgroup_create(stream, group, id="0", mkstream=True)
        except aioredis.ResponseError as exc:  # BUSYGROUP if it already exists
            if "BUSYGROUP" not in str(exc):
                raise

    async def consume(
        self,
        stream: str,
        group: str,
        consumer: str,
        *,
        count: int = 16,
        block_ms: int = 5000,
    ) -> AsyncIterator[tuple[str, dict[str, Any]]]:
        """Yield (message_id, fields) for new messages. Caller MUST ``ack`` after
        successful processing; unacked messages remain pending for reclaim."""
        await self.ensure_group(stream, group)
        while True:
            resp = await self._redis.xreadgroup(
                group, consumer, {stream: ">"}, count=count, block=block_ms
            )
            if not resp:
                continue
            for _stream_name, messages in resp:
                for message_id, fields in messages:
                    yield message_id, fields

    async def ack(self, stream: str, group: str, message_id: str) -> None:
        await self._redis.xack(stream, group, message_id)

    async def reclaim_stale(
        self,
        stream: str,
        group: str,
        consumer: str,
        *,
        min_idle_ms: int = 60_000,
        count: int = 32,
    ) -> list[tuple[str, dict[str, Any]]]:
        """Claim messages stuck pending on dead consumers (crash recovery).
        Uses XAUTOCLAIM so a restarted worker doesn't strand in-flight messages."""
        _cursor, claimed, _deleted = await self._redis.xautoclaim(
            stream, group, consumer, min_idle_time=min_idle_ms, count=count
        )
        return claimed


class PubSubBus:
    """Pub/sub backplane so any API node can push deal events to its SSE clients."""

    def __init__(self, redis: aioredis.Redis | None = None) -> None:
        self._redis = redis or get_redis()

    async def publish(self, channel: str, message: str) -> None:
        await self._redis.publish(channel, message)

    async def subscribe(self, channel: str) -> AsyncIterator[str]:
        pubsub = self._redis.pubsub()
        await pubsub.subscribe(channel)
        try:
            async for msg in pubsub.listen():
                if msg.get("type") == "message":
                    yield msg["data"]
        finally:
            await pubsub.unsubscribe(channel)
            await pubsub.aclose()
