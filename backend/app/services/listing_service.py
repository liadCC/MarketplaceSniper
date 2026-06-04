"""Listing browse + dashboard read use-cases.

Reads join raw ``Listing`` with its *current* ``ListingIntelligence``. At scale these
queries target the read replica and/or the precomputed ``analytics_rollup`` table; the
shapes here are replica-friendly (indexed predicates, bounded result sets).
"""
from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal

from sqlalchemy import Select, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.listing import Listing
from app.models.listing_intelligence import ListingIntelligence
from app.schemas.analytics import (
    DashboardResponse,
    DealScoreBucket,
    MarketplaceBreakdownItem,
    StatCard,
)
from app.schemas.listing import ListingFilter, ListingRead


def to_read(listing: Listing) -> ListingRead:
    """Flatten a Listing + its current intelligence into the API shape."""
    intel = listing.intelligence
    return ListingRead(
        id=listing.id,
        external_id=listing.external_id,
        marketplace=listing.marketplace,
        title=listing.title,
        description=listing.description,
        price=listing.price,
        original_price=listing.original_price,
        currency=listing.currency,
        condition=listing.condition,
        location=listing.location,
        url=listing.url,
        images=listing.images or [],
        seller_info=listing.seller_info or {},
        listed_at=listing.listed_at,
        scraped_at=listing.scraped_at,
        fair_price=intel.fair_price if intel else None,
        deal_score=intel.deal_score if intel else 50,
        estimated_savings=intel.estimated_savings if intel else Decimal("0"),
        discount_pct=intel.discount_pct if intel else 0.0,
        confidence=intel.confidence if intel else 0.0,
        scam_probability=intel.scam_probability if intel else 0.0,
        scam_flags=list(intel.scam_flags) if intel and intel.scam_flags else [],
    )


def _apply_filters(stmt: Select, f: ListingFilter) -> Select:
    stmt = stmt.where(Listing.is_active.is_(True))
    if f.marketplace:
        stmt = stmt.where(Listing.marketplace == f.marketplace.value)
    if f.max_price is not None:
        stmt = stmt.where(Listing.price <= f.max_price)
    if f.min_price is not None:
        stmt = stmt.where(Listing.price >= f.min_price)
    if f.condition:
        stmt = stmt.where(Listing.condition == f.condition.value)
    if f.q:
        stmt = stmt.where(Listing.title.ilike(f"%{f.q}%"))
    # Intelligence-derived filters require the join (handled by callers).
    if f.min_score is not None:
        stmt = stmt.where(ListingIntelligence.deal_score >= f.min_score)
    if f.max_scam is not None:
        stmt = stmt.where(ListingIntelligence.scam_probability <= f.max_scam)
    return stmt


async def browse(
    db: AsyncSession, f: ListingFilter
) -> tuple[list[ListingRead], int]:
    # Join to current intelligence so score/scam filters + sorting work.
    base = (
        select(Listing)
        .join(
            ListingIntelligence,
            (ListingIntelligence.listing_id == Listing.id)
            & (ListingIntelligence.is_current.is_(True)),
            isouter=True,
        )
        .options(selectinload(Listing.intelligence))
    )
    base = _apply_filters(base, f)

    sort_map = {
        "deal_score": ListingIntelligence.deal_score.desc().nullslast(),
        "price": Listing.price.asc(),
        "scraped_at": Listing.scraped_at.desc(),
    }
    base = base.order_by(sort_map.get(f.sort, sort_map["deal_score"]))

    count_stmt = _apply_filters(
        select(func.count(Listing.id.distinct())).select_from(Listing).join(
            ListingIntelligence,
            (ListingIntelligence.listing_id == Listing.id)
            & (ListingIntelligence.is_current.is_(True)),
            isouter=True,
        ),
        f,
    )
    total = await db.scalar(count_stmt) or 0

    base = base.offset((f.page - 1) * f.page_size).limit(f.page_size)
    rows = (await db.execute(base)).scalars().unique().all()
    return [to_read(row) for row in rows], total


async def get_listing(db: AsyncSession, listing_id: int) -> Listing | None:
    result = await db.execute(
        select(Listing)
        .where(Listing.id == listing_id)
        .options(selectinload(Listing.intelligence))
    )
    return result.scalar_one_or_none()


async def dashboard(db: AsyncSession) -> DashboardResponse:
    since = datetime.now(UTC) - timedelta(hours=24)

    # KPI stats (live; swap to analytics_rollup at scale).
    deals_today = await db.scalar(
        select(func.count(Listing.id)).where(Listing.scraped_at >= since)
    )
    avg_score = await db.scalar(
        select(func.avg(ListingIntelligence.deal_score)).where(
            ListingIntelligence.is_current.is_(True)
        )
    )
    savings = await db.scalar(
        select(func.coalesce(func.sum(ListingIntelligence.estimated_savings), 0)).where(
            ListingIntelligence.is_current.is_(True),
            ListingIntelligence.deal_score >= 70,
        )
    )
    scam_today = await db.scalar(
        select(func.count(Listing.id))
        .join(ListingIntelligence, ListingIntelligence.listing_id == Listing.id)
        .where(
            Listing.scraped_at >= since,
            ListingIntelligence.is_current.is_(True),
            ListingIntelligence.scam_probability > 0.5,
        )
    )

    stats = StatCard(
        deals_found_today=deals_today or 0,
        avg_deal_score=round(float(avg_score or 0), 1),
        est_savings=Decimal(savings or 0),
        active_searches=0,  # filled by the endpoint (user-scoped)
        scam_alerts_today=scam_today or 0,
    )

    # Top deals (current intelligence, high score, low scam).
    top_stmt = (
        select(Listing)
        .join(
            ListingIntelligence,
            (ListingIntelligence.listing_id == Listing.id)
            & (ListingIntelligence.is_current.is_(True)),
        )
        .where(Listing.is_active.is_(True), ListingIntelligence.scam_probability < 0.5)
        .options(selectinload(Listing.intelligence))
        .order_by(ListingIntelligence.deal_score.desc())
        .limit(5)
    )
    top_deals = [to_read(r) for r in (await db.execute(top_stmt)).scalars().unique().all()]

    # Recent scam alerts.
    scam_stmt = (
        select(Listing)
        .join(
            ListingIntelligence,
            (ListingIntelligence.listing_id == Listing.id)
            & (ListingIntelligence.is_current.is_(True)),
        )
        .where(Listing.is_active.is_(True), ListingIntelligence.scam_probability > 0.5)
        .options(selectinload(Listing.intelligence))
        .order_by(Listing.scraped_at.desc())
        .limit(5)
    )
    scam_alerts = [to_read(r) for r in (await db.execute(scam_stmt)).scalars().unique().all()]

    # Marketplace breakdown.
    mkt_rows = await db.execute(
        select(
            Listing.marketplace,
            func.count(Listing.id),
            func.avg(ListingIntelligence.deal_score),
        )
        .join(
            ListingIntelligence,
            (ListingIntelligence.listing_id == Listing.id)
            & (ListingIntelligence.is_current.is_(True)),
            isouter=True,
        )
        .where(Listing.is_active.is_(True))
        .group_by(Listing.marketplace)
    )
    breakdown = [
        MarketplaceBreakdownItem(
            marketplace=m, count=c, avg_deal_score=round(float(s or 0), 1)
        )
        for m, c, s in mkt_rows.all()
    ]

    # Deal-score distribution histogram.
    buckets = [(80, 100), (60, 79), (40, 59), (0, 39)]
    distribution: list[DealScoreBucket] = []
    for lo, hi in buckets:
        cnt = await db.scalar(
            select(func.count(ListingIntelligence.id)).where(
                ListingIntelligence.is_current.is_(True),
                ListingIntelligence.deal_score >= lo,
                ListingIntelligence.deal_score <= hi,
            )
        )
        distribution.append(DealScoreBucket(label=f"{lo}-{hi}", count=cnt or 0))

    return DashboardResponse(
        stats=stats,
        top_deals=top_deals,
        recent_scam_alerts=scam_alerts,
        marketplace_breakdown=breakdown,
        score_distribution=distribution,
    )
