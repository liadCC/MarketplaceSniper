"""arq worker definition (ADR-0001: async-native scheduling plane).

Runs:
  - scrape_canonical_query: execute one marketplace scrape, emit raw listings to the
    pipeline stream, update query health/cadence.
  - scheduler_tick (cron): enqueue due canonical queries.
  - cleanup_stale_listings (cron): retire listings not seen recently.

The latency-critical detect->notify path is NOT here — it's the Redis Streams pipeline.
"""
from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal, InvalidOperation

from arq import cron
from arq.connections import RedisSettings
from sqlalchemy import select, update

from app.core.config import settings
from app.core.database import AsyncSessionLocal
from app.core.logging import get_logger, setup_logging
from app.core.streams import StreamBus
from app.domain.dto import SearchQuery
from app.domain.enums import Condition, Marketplace
from app.models.canonical_query import CanonicalQuery
from app.models.listing import Listing
from app.scheduler.scheduler import enqueue_due
from app.scrapers.registry import build_scraper

logger = get_logger(__name__)


def _to_decimal(value) -> Decimal | None:  # type: ignore[no-untyped-def]
    if value in (None, ""):
        return None
    try:
        return Decimal(str(value))
    except (InvalidOperation, ValueError):
        return None


def _query_from_canonical(cq: CanonicalQuery, marketplace: Marketplace) -> SearchQuery:
    f = cq.filters or {}
    condition = None
    if f.get("condition"):
        try:
            condition = Condition(f["condition"])
        except ValueError:
            condition = None
    return SearchQuery(
        keywords=cq.normalized_keywords,
        marketplace=marketplace,
        min_price=_to_decimal(f.get("min_price")),
        max_price=_to_decimal(f.get("max_price")),
        location=f.get("location"),
        condition=condition,
        canonical_query_id=cq.id,
    )


async def scrape_canonical_query(ctx: dict, cq_id: int, marketplace: str) -> int:
    """Scrape one marketplace for a canonical query; emit raw listings to the pipeline."""
    try:
        mkt = Marketplace(marketplace)
    except ValueError:
        logger.warning("unknown_marketplace", marketplace=marketplace)
        return 0

    async with AsyncSessionLocal() as db:
        cq = await db.get(CanonicalQuery, cq_id)
        if cq is None or cq.subscriber_count <= 0:
            return 0
        query = _query_from_canonical(cq, mkt)

        scraper = build_scraper(mkt)
        try:
            result = await scraper.search(query)
        finally:
            await scraper.aclose()

        bus: StreamBus = ctx["stream_bus"]
        published = 0
        for raw in result.listings:
            raw.canonical_query_id = cq.id
            await bus.publish(settings.STREAM_RAW_LISTINGS, {"data": raw.model_dump_json()})
            published += 1

        # Update health + adaptive-cadence inputs.
        health = dict(cq.health or {})
        health["last_count"] = published
        health["consecutive_empty"] = (
            0 if published else int(health.get("consecutive_empty", 0)) + 1
        )
        if not result.success:
            health["last_error"] = result.error
            health["blocked"] = result.blocked
        per_mkt = dict(health.get("marketplaces", {}))
        per_mkt[marketplace] = {"success": result.success, "count": published}
        health["marketplaces"] = per_mkt
        cq.health = health
        cq.last_scraped_at = datetime.now(UTC)
        await db.commit()

    logger.info(
        "scrape_complete",
        cq_id=cq_id,
        marketplace=marketplace,
        published=published,
        success=result.success,
    )
    return published


async def scheduler_tick(ctx: dict) -> int:
    async with AsyncSessionLocal() as db:
        return await enqueue_due(db, ctx["redis"])


async def cleanup_stale_listings(ctx: dict) -> int:
    """Mark listings inactive if not re-seen within the retention window."""
    cutoff = datetime.now(UTC) - timedelta(days=7)
    async with AsyncSessionLocal() as db:
        result = await db.execute(
            update(Listing)
            .where(Listing.is_active.is_(True), Listing.scraped_at < cutoff)
            .values(is_active=False)
        )
        await db.commit()
        count = result.rowcount or 0
    logger.info("cleanup_stale_listings", deactivated=count)
    return count


async def on_startup(ctx: dict) -> None:
    setup_logging()
    ctx["stream_bus"] = StreamBus()
    logger.info("arq_worker_started")


async def on_shutdown(ctx: dict) -> None:
    logger.info("arq_worker_stopping")


class WorkerSettings:
    """arq entrypoint: `arq app.workers.arq_worker.WorkerSettings`."""

    redis_settings = RedisSettings.from_dsn(settings.arq_redis_url)
    functions = [scrape_canonical_query]
    cron_jobs = [
        cron(scheduler_tick, second={0, 30}, run_at_startup=True),
        cron(cleanup_stale_listings, minute=0),
    ]
    on_startup = on_startup
    on_shutdown = on_shutdown
    max_jobs = settings.MAX_CONCURRENT_SCRAPERS
    job_timeout = settings.SCRAPER_TIMEOUT_SECONDS * 3
