"""Saved-search use-cases, including CanonicalQuery coalescing (ARCHITECTURE §1.1).

Many SavedSearches that mean the same thing collapse onto one CanonicalQuery so we
scrape once and fan out — the core scalability lever.
"""
from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.logging import get_logger
from app.domain.enums import Marketplace, UserTier
from app.intelligence.search_engine import search_engine
from app.models.canonical_query import CanonicalQuery
from app.models.search import SavedSearch
from app.models.user import User
from app.schemas.search import SavedSearchCreate, SavedSearchUpdate

logger = get_logger(__name__)


class QuotaExceeded(Exception):
    def __init__(self, limit: int) -> None:
        super().__init__(f"Search quota exceeded (limit {limit})")
        self.limit = limit


def _quota_for(tier: str) -> int:
    if tier == UserTier.PRO.value:
        return settings.MAX_SEARCHES_PRO_TIER
    if tier == UserTier.ADMIN.value:
        return 10_000
    return settings.MAX_SEARCHES_FREE_TIER


def _normalized_filters(data: SavedSearchCreate) -> dict:
    """Filters that affect *what gets scraped* (so they belong in the canonical key)."""
    f: dict = {}
    if data.min_price is not None:
        f["min_price"] = str(data.min_price)
    if data.max_price is not None:
        f["max_price"] = str(data.max_price)
    if data.location:
        f["location"] = data.location.strip().lower()
    if data.condition:
        f["condition"] = data.condition.value
    return f


async def get_or_create_canonical_query(
    db: AsyncSession,
    *,
    raw_query: str,
    marketplaces: list[Marketplace],
    filters: dict,
    interval_seconds: int,
) -> CanonicalQuery:
    normalized = search_engine.canonical_keywords(raw_query)
    mkts = sorted(m.value for m in marketplaces)
    fingerprint = search_engine.fingerprint(normalized, mkts, filters)

    existing = await db.execute(
        select(CanonicalQuery).where(CanonicalQuery.fingerprint == fingerprint)
    )
    cq = existing.scalar_one_or_none()
    if cq is not None:
        # Tighten cadence toward the most-eager subscriber.
        cq.scrape_interval_seconds = min(cq.scrape_interval_seconds, interval_seconds)
        cq.subscriber_count += 1
        return cq

    cq = CanonicalQuery(
        fingerprint=fingerprint,
        normalized_keywords=normalized,
        marketplaces=mkts,
        filters=filters,
        scrape_interval_seconds=interval_seconds,
        next_due_at=datetime.now(UTC),  # scrape ASAP on first subscription
        subscriber_count=1,
    )
    db.add(cq)
    await db.flush()
    logger.info("canonical_query_created", id=cq.id, fingerprint=fingerprint[:12])
    return cq


async def create_search(
    db: AsyncSession, user: User, data: SavedSearchCreate
) -> SavedSearch:
    count = await db.scalar(
        select(func.count())
        .select_from(SavedSearch)
        .where(SavedSearch.user_id == user.id, SavedSearch.is_active.is_(True))
    )
    limit = _quota_for(user.tier)
    if (count or 0) >= limit:
        raise QuotaExceeded(limit)

    filters = _normalized_filters(data)
    cq = await get_or_create_canonical_query(
        db,
        raw_query=data.raw_query,
        marketplaces=data.marketplaces,
        filters=filters,
        interval_seconds=data.interval_seconds,
    )

    search = SavedSearch(
        user_id=user.id,
        name=data.name,
        raw_query=data.raw_query,
        filters=filters,
        min_price=data.min_price,
        max_price=data.max_price,
        location=data.location,
        condition=data.condition.value if data.condition else None,
        canonical_query_id=cq.id,
        deal_score_threshold=data.deal_score_threshold,
        scam_max_threshold=data.scam_max_threshold,
        notify_channels=[c.value for c in data.notify_channels],
        is_active=True,
    )
    db.add(search)
    await db.flush()
    logger.info("search_created", search_id=search.id, user_id=user.id, cq_id=cq.id)
    return search


async def list_searches(db: AsyncSession, user: User) -> list[SavedSearch]:
    result = await db.execute(
        select(SavedSearch)
        .where(SavedSearch.user_id == user.id)
        .order_by(SavedSearch.created_at.desc())
    )
    return list(result.scalars().all())


async def get_search(db: AsyncSession, user: User, search_id: int) -> SavedSearch | None:
    result = await db.execute(
        select(SavedSearch).where(
            SavedSearch.id == search_id, SavedSearch.user_id == user.id
        )
    )
    return result.scalar_one_or_none()


async def update_search(
    db: AsyncSession, search: SavedSearch, data: SavedSearchUpdate
) -> SavedSearch:
    payload = data.model_dump(exclude_unset=True)
    if "condition" in payload and payload["condition"] is not None:
        payload["condition"] = payload["condition"].value
    if "notify_channels" in payload and payload["notify_channels"] is not None:
        payload["notify_channels"] = [c.value for c in data.notify_channels or []]
    for key, value in payload.items():
        setattr(search, key, value)
    await db.flush()
    return search


async def delete_search(db: AsyncSession, search: SavedSearch) -> None:
    # Decrement the coalesced query's subscriber count; the scheduler retires
    # canonical queries that drop to zero subscribers.
    if search.canonical_query_id is not None:
        cq = await db.get(CanonicalQuery, search.canonical_query_id)
        if cq is not None and cq.subscriber_count > 0:
            cq.subscriber_count -= 1
    await db.delete(search)
