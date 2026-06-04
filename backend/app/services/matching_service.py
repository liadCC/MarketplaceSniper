"""Match a scored listing against the searches subscribed to its canonical query.

This is the fan-out half of query coalescing: one scraped listing can satisfy many
users' searches. Alerts are idempotent (unique on user+listing+search) so re-scraping
the same listing never double-notifies.
"""
from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.logging import get_logger
from app.domain.dto import DealEvent
from app.domain.enums import AlertType, Marketplace, NotificationChannel
from app.models.alert import Alert
from app.models.listing import Listing
from app.models.listing_intelligence import ListingIntelligence
from app.models.search import SavedSearch
from app.models.user import User

logger = get_logger(__name__)


def _channels_for(search: SavedSearch, user: User) -> list[str]:
    """Search-level channels, falling back to the user's enabled channels."""
    if search.notify_channels:
        return list(search.notify_channels)
    prefs = user.notification_prefs or {}
    return [
        ch
        for ch in (c.value for c in NotificationChannel)
        if prefs.get(ch, {}).get("enabled")
    ]


def _qualifies(search: SavedSearch, listing: Listing, intel: ListingIntelligence) -> bool:
    if intel.deal_score < search.deal_score_threshold:
        return False
    if intel.scam_probability > search.scam_max_threshold:
        return False
    if search.max_price is not None and listing.price > search.max_price:
        return False
    if search.min_price is not None and listing.price < search.min_price:
        return False
    return True


async def match(
    db: AsyncSession,
    listing: Listing,
    intel: ListingIntelligence,
    canonical_query_id: int | None,
) -> list[DealEvent]:
    if canonical_query_id is None:
        return []

    rows = await db.execute(
        select(SavedSearch, User)
        .join(User, User.id == SavedSearch.user_id)
        .where(
            SavedSearch.canonical_query_id == canonical_query_id,
            SavedSearch.is_active.is_(True),
            User.is_active.is_(True),
        )
    )

    events: list[DealEvent] = []
    high_value = intel.deal_score >= settings.HIGH_VALUE_DEAL_SCORE
    for search, user in rows.all():
        if not _qualifies(search, listing, intel):
            continue
        channels = _channels_for(search, user)
        alert_type = AlertType.HIGH_VALUE_DEAL if high_value else AlertType.DEAL

        # Idempotent insert: ON CONFLICT (user, listing, search) DO NOTHING.
        stmt = (
            pg_insert(Alert)
            .values(
                user_id=user.id,
                listing_id=listing.id,
                search_id=search.id,
                alert_type=alert_type.value,
                channels=channels,
                delivery_status={},
                is_read=False,
            )
            .on_conflict_do_nothing(index_elements=["user_id", "listing_id", "search_id"])
            .returning(Alert.id)
        )
        result = await db.execute(stmt)
        alert_id = result.scalar_one_or_none()
        if alert_id is None:
            continue  # already alerted for this (user, listing, search)

        events.append(
            DealEvent(
                listing_id=listing.id,
                search_id=search.id,
                user_id=user.id,
                marketplace=Marketplace(listing.marketplace),
                title=listing.title,
                url=listing.url,
                price=listing.price,
                currency=listing.currency,
                fair_price=intel.fair_price,
                deal_score=intel.deal_score,
                estimated_savings=intel.estimated_savings,
                scam_probability=intel.scam_probability,
                alert_type=alert_type.value,
                channels=channels,
                image=(listing.images or [None])[0],
                created_at=datetime.now(UTC),
            )
        )

    if events:
        logger.info("deals_matched", listing_id=listing.id, count=len(events))
    return events
