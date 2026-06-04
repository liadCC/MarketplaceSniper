"""End-to-end pipeline tests against a real Postgres DB.

Exercises the core hot path without Redis: sandbox scrape -> ingest (persist + score)
-> match (fan-out + idempotent alerts). Also verifies query coalescing.
"""
from __future__ import annotations

import pytest
from sqlalchemy import func, select

from app.domain.dto import SearchQuery
from app.domain.enums import Marketplace, NotificationChannel
from app.models.alert import Alert
from app.models.canonical_query import CanonicalQuery
from app.models.listing import Listing
from app.models.listing_intelligence import ListingIntelligence
from app.models.user import User
from app.schemas.search import SavedSearchCreate
from app.scrapers.registry import build_scraper
from app.services import ingest_service, matching_service, search_service


async def _make_user(db, email="u@example.com", username="user1") -> User:
    user = User(email=email, username=username, hashed_password="x", is_active=True)
    db.add(user)
    await db.flush()
    return user


def _search_payload(name="RTX hunt") -> SavedSearchCreate:
    return SavedSearchCreate(
        name=name,
        raw_query="RTX 4090",
        marketplaces=[Marketplace.SANDBOX],
        max_price=2000,
        deal_score_threshold=60,
        scam_max_threshold=0.6,
        notify_channels=[NotificationChannel.EMAIL],
        interval_seconds=300,
    )


async def test_query_coalescing_shares_canonical_query(db):
    u1 = await _make_user(db, "a@x.com", "a")
    u2 = await _make_user(db, "b@x.com", "b")
    s1 = await search_service.create_search(db, u1, _search_payload("a"))
    s2 = await search_service.create_search(db, u2, _search_payload("b"))
    await db.commit()
    assert s1.canonical_query_id == s2.canonical_query_id
    # Query the canonical row directly (avoid lazy-loading a relationship post-commit).
    cq = await db.get(CanonicalQuery, s1.canonical_query_id)
    assert cq.subscriber_count == 2


async def test_full_ingest_and_match(db):
    user = await _make_user(db)
    search = await search_service.create_search(db, user, _search_payload())
    cq_id = search.canonical_query_id
    await db.commit()

    # Scrape deterministic sandbox listings.
    scraper = build_scraper(Marketplace.SANDBOX)
    result = await scraper.search(
        SearchQuery(keywords="RTX 4090", marketplace=Marketplace.SANDBOX, max_price=2000)
    )
    await scraper.aclose()
    assert result.success and result.listings

    total_events = 0
    for raw in result.listings:
        ingest = await ingest_service.process(db, raw)
        events = await matching_service.match(
            db, ingest.listing, ingest.intelligence, cq_id
        )
        total_events += len(events)
    await db.commit()

    # Listings + current intelligence persisted.
    listing_count = await db.scalar(select(func.count(Listing.id)))
    assert listing_count == len(result.listings)
    intel_count = await db.scalar(
        select(func.count(ListingIntelligence.id)).where(
            ListingIntelligence.is_current.is_(True)
        )
    )
    assert intel_count == len(result.listings)

    # At least one qualifying deal generated an alert.
    alert_count = await db.scalar(select(func.count(Alert.id)))
    assert alert_count >= 1
    assert total_events == alert_count


async def test_match_is_idempotent(db):
    user = await _make_user(db)
    search = await search_service.create_search(db, user, _search_payload())
    cq_id = search.canonical_query_id
    await db.commit()

    scraper = build_scraper(Marketplace.SANDBOX)
    result = await scraper.search(
        SearchQuery(keywords="RTX 4090", marketplace=Marketplace.SANDBOX, max_price=2000)
    )
    await scraper.aclose()

    raw = result.listings[0]
    ingest = await ingest_service.process(db, raw)
    first = await matching_service.match(db, ingest.listing, ingest.intelligence, cq_id)
    await db.commit()

    # Re-process the same listing (simulating a subsequent scrape) -> no new alert.
    ingest2 = await ingest_service.process(db, raw)
    second = await matching_service.match(db, ingest2.listing, ingest2.intelligence, cq_id)
    await db.commit()

    if first:  # only assert idempotency when the first pass actually alerted
        assert second == []
    alert_count = await db.scalar(select(func.count(Alert.id)))
    assert alert_count == len(first)


async def test_scam_listing_is_flagged(db):
    """The sandbox always emits one obvious scam; it must score high scam probability."""
    scraper = build_scraper(Marketplace.SANDBOX)
    result = await scraper.search(
        SearchQuery(keywords="RTX 4090", marketplace=Marketplace.SANDBOX, max_price=2000)
    )
    await scraper.aclose()

    max_scam = 0.0
    for raw in result.listings:
        ingest = await ingest_service.process(db, raw)
        max_scam = max(max_scam, ingest.intelligence.scam_probability)
    await db.commit()
    assert max_scam > 0.5
