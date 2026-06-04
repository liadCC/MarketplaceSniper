"""Redis client and helper utilities."""
from __future__ import annotations

import json
from typing import Any

import redis.asyncio as aioredis

from app.core.config import settings

_redis_pool: aioredis.ConnectionPool | None = None
_redis_client: aioredis.Redis | None = None


def get_redis_pool() -> aioredis.ConnectionPool:
    global _redis_pool
    if _redis_pool is None:
        _redis_pool = aioredis.ConnectionPool.from_url(
            settings.REDIS_URL,
            encoding="utf-8",
            decode_responses=True,
            max_connections=20,
        )
    return _redis_pool


def get_redis() -> aioredis.Redis:
    """Return a Redis client backed by the shared connection pool."""
    global _redis_client
    if _redis_client is None:
        _redis_client = aioredis.Redis(connection_pool=get_redis_pool())
    return _redis_client


async def close_redis() -> None:
    """Close the Redis connection pool gracefully."""
    global _redis_client, _redis_pool
    if _redis_client:
        await _redis_client.aclose()
        _redis_client = None
    if _redis_pool:
        await _redis_pool.aclose()
        _redis_pool = None


class RedisCache:
    """High-level cache helper with JSON serialization."""

    def __init__(self, prefix: str = "msniper") -> None:
        self.prefix = prefix
        self._redis = get_redis()

    def _key(self, key: str) -> str:
        return f"{self.prefix}:{key}"

    async def get(self, key: str) -> Any | None:
        raw = await self._redis.get(self._key(key))
        if raw is None:
            return None
        return json.loads(raw)

    async def set(self, key: str, value: Any, ttl: int = 300) -> None:
        serialized = json.dumps(value, default=str)
        await self._redis.setex(self._key(key), ttl, serialized)

    async def delete(self, key: str) -> None:
        await self._redis.delete(self._key(key))

    async def exists(self, key: str) -> bool:
        return bool(await self._redis.exists(self._key(key)))

    async def increment(self, key: str, amount: int = 1) -> int:
        return await self._redis.incrby(self._key(key), amount)

    async def expire(self, key: str, ttl: int) -> None:
        await self._redis.expire(self._key(key), ttl)

    async def get_many(self, keys: list[str]) -> list[Any | None]:
        full_keys = [self._key(k) for k in keys]
        values = await self._redis.mget(*full_keys)
        return [json.loads(v) if v is not None else None for v in values]

    async def set_many(self, mapping: dict[str, Any], ttl: int = 300) -> None:
        pipe = self._redis.pipeline()
        for key, value in mapping.items():
            pipe.setex(self._key(key), ttl, json.dumps(value, default=str))
        await pipe.execute()


class RateLimiter:
    """Sliding-window rate limiter backed by Redis."""

    def __init__(self, key: str, limit: int, window_seconds: int = 60) -> None:
        self.key = f"ratelimit:{key}"
        self.limit = limit
        self.window = window_seconds
        self._redis = get_redis()

    async def is_allowed(self) -> bool:
        """Return True if request is within rate limit."""
        current = await self._redis.incr(self.key)
        if current == 1:
            await self._redis.expire(self.key, self.window)
        return current <= self.limit

    async def remaining(self) -> int:
        current = int(await self._redis.get(self.key) or 0)
        return max(0, self.limit - current)
