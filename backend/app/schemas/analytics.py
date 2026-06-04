"""Analytics / dashboard schemas."""
from __future__ import annotations

from datetime import datetime
from decimal import Decimal

from app.schemas.common import CamelModel
from app.schemas.listing import ListingRead


class StatCard(CamelModel):
    deals_found_today: int
    avg_deal_score: float
    est_savings: Decimal
    active_searches: int
    scam_alerts_today: int


class MarketplaceBreakdownItem(CamelModel):
    marketplace: str
    count: int
    avg_deal_score: float


class DealScoreBucket(CamelModel):
    label: str  # e.g. "80-100"
    count: int


class DashboardResponse(CamelModel):
    stats: StatCard
    top_deals: list[ListingRead]
    recent_scam_alerts: list[ListingRead]
    marketplace_breakdown: list[MarketplaceBreakdownItem]
    score_distribution: list[DealScoreBucket]


class PriceTrendPoint(CamelModel):
    date: datetime
    avg_price: Decimal
    min_price: Decimal
    max_price: Decimal
    sample_size: int


class PriceTrendResponse(CamelModel):
    query: str
    currency: str
    points: list[PriceTrendPoint]
