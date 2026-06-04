"""Listing schemas (raw + flattened intelligence for the client)."""
from __future__ import annotations

from datetime import datetime
from decimal import Decimal

from pydantic import Field, computed_field

from app.domain.enums import Condition, DealTier, Marketplace, RiskLevel
from app.schemas.common import CamelModel


class ListingRead(CamelModel):
    """Listing flattened with its *current* intelligence for the dashboard.

    Built in the API layer from a Listing + its ListingIntelligence row.
    """

    id: int
    external_id: str
    marketplace: Marketplace
    title: str
    description: str | None = None
    price: Decimal
    original_price: Decimal | None = None
    currency: str
    condition: Condition
    location: str | None = None
    url: str
    images: list[str] = Field(default_factory=list)
    seller_info: dict = Field(default_factory=dict)
    listed_at: datetime | None = None
    scraped_at: datetime

    # Flattened intelligence (may be null before the pipeline scores the listing).
    fair_price: Decimal | None = None
    deal_score: int = 50
    estimated_savings: Decimal = Decimal("0")
    discount_pct: float = 0.0
    confidence: float = 0.0
    scam_probability: float = 0.0
    scam_flags: list[str] = Field(default_factory=list)

    @computed_field  # type: ignore[prop-decorator]
    @property
    def deal_tier(self) -> DealTier:
        return DealTier.from_score(self.deal_score)

    @computed_field  # type: ignore[prop-decorator]
    @property
    def risk_level(self) -> RiskLevel:
        return RiskLevel.from_probability(self.scam_probability)


class ListingFilter(CamelModel):
    """Query params for browsing listings."""

    marketplace: Marketplace | None = None
    search_id: int | None = None
    min_score: int | None = Field(default=None, ge=0, le=100)
    max_price: Decimal | None = None
    min_price: Decimal | None = None
    max_scam: float | None = Field(default=None, ge=0.0, le=1.0)
    condition: Condition | None = None
    q: str | None = None  # free-text title filter
    sort: str = Field(default="deal_score")  # deal_score | price | scraped_at
    page: int = Field(default=1, ge=1)
    page_size: int = Field(default=24, ge=1, le=100)
