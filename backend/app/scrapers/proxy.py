"""Proxy provider implementations.

StaticProxyProvider — round-robin over a fixed list (no health tracking).
RedisProxyProvider  — sorted-set pool with health scoring and quarantine TTLs.
"""
from __future__ import annotations

import hashlib
import itertools
import time
from typing import Iterator

import redis.asyncio as aioredis

from app.core.config import settings
from app.core.logging import get_logger
from app.core.redis import get_redis
from app.ports.proxy import ProxyLease, ProxyProvider

logger = get_logger(__name__)

# Redis key layout for RedisProxyProvider:
#   proxy:pool                  → sorted set  score→health (higher = healthier)
#   proxy:quarantine:{proxy_id} → key exists  → proxy is quarantined (TTL key)

_POOL_KEY = "proxy:pool"
_QUARANTINE_PREFIX = "proxy:quarantine:"
_QUARANTINE_TTL_SECONDS = 600  # 10 min ban on detected blocks
_INITIAL_SCORE = 100.0
_SUCCESS_DELTA = 1.0
_FAILURE_DELTA = 10.0
_BLOCK_DELTA = 50.0


def _proxy_id(url: str) -> str:
    """Stable short ID for a proxy URL (used as Redis key suffix)."""
    return hashlib.md5(url.encode()).hexdigest()[:16]


# ---------------------------------------------------------------------------
# StaticProxyProvider
# ---------------------------------------------------------------------------


class StaticProxyProvider(ProxyProvider):
    """Round-robin rotation over a fixed proxy list from settings.

    Returns None if the pool is empty (callers then go direct).
    """

    def __init__(self, pool: list[str] | None = None) -> None:
        urls = pool if pool is not None else settings.proxy_pool_list
        self._pool: list[str] = urls
        self._cycle: Iterator[str] | None = (
            itertools.cycle(urls) if urls else None
        )

    async def acquire(self, marketplace: str) -> ProxyLease | None:
        if self._cycle is None:
            return None
        url = next(self._cycle)
        return ProxyLease(url=url, proxy_id=_proxy_id(url))

    async def report(
        self, proxy_id: str, *, success: bool, blocked: bool = False
    ) -> None:
        # StaticProxyProvider has no health state; silently accept reports.
        pass


# ---------------------------------------------------------------------------
# RedisProxyProvider
# ---------------------------------------------------------------------------


class RedisProxyProvider(ProxyProvider):
    """Health-scored proxy pool backed by a Redis sorted set.

    Score convention: higher score → healthier proxy.
    acquire() picks the highest-scored non-quarantined proxy.
    report() adjusts the score; blocked=True triggers a quarantine TTL key.

    On first call the sorted set is seeded from settings.proxy_pool_list so
    this works standalone even before any external pool management.
    """

    def __init__(self) -> None:
        self._redis: aioredis.Redis = get_redis()
        self._seeded = False

    # ------------------------------------------------------------------
    # Public API (ProxyProvider contract)
    # ------------------------------------------------------------------

    async def acquire(self, marketplace: str) -> ProxyLease | None:
        await self._ensure_seeded()

        # Walk the sorted set from highest score downward looking for a
        # non-quarantined proxy.
        candidates: list[tuple[str, float]] = await self._redis.zrevrangebyscore(
            _POOL_KEY, "+inf", "-inf", withscores=True, start=0, num=20
        )

        for url, _score in candidates:
            pid = _proxy_id(url)
            qkey = f"{_QUARANTINE_PREFIX}{pid}"
            if not await self._redis.exists(qkey):
                logger.debug(
                    "proxy.acquired",
                    proxy_id=pid,
                    score=_score,
                    marketplace=marketplace,
                )
                return ProxyLease(url=url, proxy_id=pid)

        # All proxies quarantined or pool empty → go direct
        logger.warning("proxy.pool_exhausted", marketplace=marketplace)
        return None

    async def report(
        self, proxy_id: str, *, success: bool, blocked: bool = False
    ) -> None:
        # Resolve the URL from the sorted set (we need the member string)
        url = await self._find_url_by_id(proxy_id)
        if url is None:
            logger.debug("proxy.report_unknown_id", proxy_id=proxy_id)
            return

        if blocked:
            # Quarantine the proxy and heavily penalise its score
            await self._quarantine(proxy_id, url)
        elif success:
            await self._redis.zincrby(_POOL_KEY, _SUCCESS_DELTA, url)
        else:
            # Non-blocked failure (timeout, connection error, etc.)
            await self._redis.zincrby(_POOL_KEY, -_FAILURE_DELTA, url)

    # ------------------------------------------------------------------
    # Internals
    # ------------------------------------------------------------------

    async def _ensure_seeded(self) -> None:
        """Seed the sorted set from settings.proxy_pool_list if empty."""
        if self._seeded:
            return
        self._seeded = True
        if await self._redis.exists(_POOL_KEY):
            return
        urls = settings.proxy_pool_list
        if not urls:
            return
        mapping = {url: _INITIAL_SCORE for url in urls}
        await self._redis.zadd(_POOL_KEY, mapping)
        logger.info("proxy.pool_seeded", count=len(urls))

    async def _quarantine(self, proxy_id: str, url: str) -> None:
        pipe = self._redis.pipeline()
        pipe.zincrby(_POOL_KEY, -_BLOCK_DELTA, url)
        pipe.set(
            f"{_QUARANTINE_PREFIX}{proxy_id}",
            "1",
            ex=_QUARANTINE_TTL_SECONDS,
        )
        await pipe.execute()
        logger.warning(
            "proxy.quarantined",
            proxy_id=proxy_id,
            ttl_s=_QUARANTINE_TTL_SECONDS,
        )

    async def _find_url_by_id(self, proxy_id: str) -> str | None:
        """Scan all pool members to find one whose md5 matches proxy_id."""
        members: list[str] = await self._redis.zrange(_POOL_KEY, 0, -1)
        for url in members:
            if _proxy_id(url) == proxy_id:
                return url
        return None
