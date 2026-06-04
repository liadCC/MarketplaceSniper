"""Scheduler: enqueue scrape jobs for due canonical queries; adapt cadence.

Operates on CANONICAL queries, not per-user searches — the coalescing payoff. Quiet
queries back off toward the max interval; active ones stay near their floor.
"""
from __future__ import annotations

from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.logging import get_logger
from app.models.canonical_query import CanonicalQuery

logger = get_logger(__name__)

# How many canonical queries to dispatch per tick (bounds burst load on marketplaces).
BATCH_SIZE = 100


def compute_next_interval(base_interval: int, consecutive_empty: int) -> int:
    """Back off geometrically when a query keeps returning nothing, clamped to bounds."""
    factor = 1.0 + 0.5 * min(consecutive_empty, 6)
    interval = int(base_interval * factor)
    return max(settings.SCRAPING_INTERVAL_MIN, min(interval, settings.SCRAPING_INTERVAL_MAX))


async def enqueue_due(db: AsyncSession, arq_redis) -> int:  # type: ignore[no-untyped-def]
    """Find due canonical queries and enqueue one scrape job per (query, marketplace).

    Sets next_due_at immediately so a query is not double-dispatched before its scrape
    completes; the scrape job refines health/cadence afterward.
    """
    now = datetime.now(UTC)
    rows = await db.execute(
        select(CanonicalQuery)
        .where(
            CanonicalQuery.subscriber_count > 0,
            (CanonicalQuery.next_due_at.is_(None)) | (CanonicalQuery.next_due_at <= now),
        )
        .order_by(CanonicalQuery.next_due_at.asc().nullsfirst())
        .limit(BATCH_SIZE)
        .with_for_update(skip_locked=True)
    )
    queries = list(rows.scalars().all())
    dispatched = 0
    for cq in queries:
        empty_streak = int((cq.health or {}).get("consecutive_empty", 0))
        interval = compute_next_interval(cq.scrape_interval_seconds, empty_streak)
        for marketplace in cq.marketplaces:
            await arq_redis.enqueue_job("scrape_canonical_query", cq.id, marketplace)
            dispatched += 1
        cq.next_due_at = now + timedelta(seconds=interval)
    await db.commit()
    if dispatched:
        logger.info("scheduler_dispatched", queries=len(queries), jobs=dispatched)
    return dispatched
