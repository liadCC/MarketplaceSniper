"""Circuit breaker — shared across worker processes via Redis.

States:
  CLOSED   → normal operation, requests pass through
  OPEN     → tripped; requests are blocked until reset_seconds elapsed
  HALF_OPEN → trial request allowed; success → CLOSED, failure → OPEN again
"""
from __future__ import annotations

import time
from enum import Enum

import redis.asyncio as aioredis

from app.core.logging import get_logger
from app.core.redis import get_redis

logger = get_logger(__name__)

# Redis key layout (all per marketplace):
#   cb:{marketplace}:state          → "closed" | "open" | "half_open"
#   cb:{marketplace}:failures       → int (consecutive failures)
#   cb:{marketplace}:opened_at      → unix timestamp float (when it tripped OPEN)

_STATE_CLOSED = "closed"
_STATE_OPEN = "open"
_STATE_HALF_OPEN = "half_open"


class BreakerState(str, Enum):
    CLOSED = "closed"
    OPEN = "open"
    HALF_OPEN = "half_open"


class CircuitBreaker:
    """Per-marketplace circuit breaker with Redis-persisted state.

    Designed for use across multiple async worker processes sharing the same
    Redis instance — all state mutations go through Redis so they are visible
    cluster-wide.

    Parameters
    ----------
    marketplace:
        Logical name used as part of the Redis key (e.g. ``"ebay"``).
    threshold:
        Number of consecutive failures before the breaker trips OPEN.
    reset_seconds:
        How long the breaker stays OPEN before moving to HALF_OPEN for a trial.
    """

    def __init__(
        self,
        marketplace: str,
        *,
        threshold: int = 5,
        reset_seconds: int = 300,
    ) -> None:
        self._marketplace = marketplace
        self._threshold = threshold
        self._reset_seconds = reset_seconds
        self._redis: aioredis.Redis = get_redis()

        self._key_state = f"cb:{marketplace}:state"
        self._key_failures = f"cb:{marketplace}:failures"
        self._key_opened_at = f"cb:{marketplace}:opened_at"

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    async def allow(self) -> bool:
        """Return True if a request should be allowed through."""
        state = await self._get_state()

        if state == _STATE_CLOSED:
            return True

        if state == _STATE_OPEN:
            opened_at = await self._get_opened_at()
            elapsed = time.time() - opened_at
            if elapsed >= self._reset_seconds:
                # Transition to HALF_OPEN — allow a single trial request
                await self._set_state(_STATE_HALF_OPEN)
                logger.info(
                    "circuit_breaker.half_open",
                    marketplace=self._marketplace,
                    elapsed_s=int(elapsed),
                )
                return True
            # Still open
            logger.debug(
                "circuit_breaker.blocked",
                marketplace=self._marketplace,
                remaining_s=int(self._reset_seconds - elapsed),
            )
            return False

        # HALF_OPEN — allow the trial
        return True

    async def record_success(self) -> None:
        """Reset the breaker to CLOSED on success."""
        state = await self._get_state()
        if state != _STATE_CLOSED:
            logger.info(
                "circuit_breaker.closed",
                marketplace=self._marketplace,
                previous_state=state,
            )
        pipe = self._redis.pipeline()
        pipe.set(self._key_state, _STATE_CLOSED)
        pipe.delete(self._key_failures)
        pipe.delete(self._key_opened_at)
        await pipe.execute()

    async def record_failure(self, *, blocked: bool = False) -> None:
        """Increment the failure counter; trip OPEN if threshold exceeded.

        Parameters
        ----------
        blocked:
            True when the failure is a detection/ban signal (HTTP 429/403,
            CAPTCHA). Blocked failures count double toward the threshold.
        """
        increment = 2 if blocked else 1
        failures = await self._redis.incrby(self._key_failures, increment)

        logger.debug(
            "circuit_breaker.failure",
            marketplace=self._marketplace,
            failures=failures,
            threshold=self._threshold,
            blocked=blocked,
        )

        if failures >= self._threshold:
            state = await self._get_state()
            if state != _STATE_OPEN:
                await self._trip_open()

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    async def _get_state(self) -> str:
        raw = await self._redis.get(self._key_state)
        return raw if raw is not None else _STATE_CLOSED

    async def _get_opened_at(self) -> float:
        raw = await self._redis.get(self._key_opened_at)
        return float(raw) if raw is not None else 0.0

    async def _set_state(self, state: str) -> None:
        await self._redis.set(self._key_state, state)

    async def _trip_open(self) -> None:
        now = time.time()
        pipe = self._redis.pipeline()
        pipe.set(self._key_state, _STATE_OPEN)
        pipe.set(self._key_opened_at, now)
        await pipe.execute()
        logger.warning(
            "circuit_breaker.open",
            marketplace=self._marketplace,
            threshold=self._threshold,
            reset_in_s=self._reset_seconds,
        )
