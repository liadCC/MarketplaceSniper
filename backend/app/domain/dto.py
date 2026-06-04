"""Domain value objects (DTOs) that flow between components.

These are deliberately framework-light Pydantic models so they can be:
  - emitted by scrapers,
  - serialized onto Redis Streams (``model_dump_json`` / ``model_validate_json``),
  - consumed by the pipeline and intelligence libraries,
without dragging in SQLAlchemy or FastAPI. They are the *contract* between planes.
"""
from __future__ import annotations

from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field

from app.domain.enums import Condition, Marketplace, ScamFlag


class SellerInfo(BaseModel):
    """Normalized seller metadata. Most marketplaces expose only a subset."""

    model_config = ConfigDict(extra="ignore")

    external_id: str | None = None
    name: str | None = None
    account_created_at: datetime | None = None
    rating: float | None = None
    review_count: int | None = None
    is_verified: bool | None = None
    response_rate: float | None = None


class RawListing(BaseModel):
    """A listing as emitted by a scraper, *before* dedup/resolution/intelligence.

    This is the payload pushed onto ``stream:raw_listings``.
    """

    model_config = ConfigDict(extra="ignore")

    marketplace: Marketplace
    external_id: str
    title: str
    description: str | None = None
    price: Decimal
    currency: str = "USD"
    original_price: Decimal | None = None  # marketplace-shown "was" price, if any
    condition_raw: str | None = None  # native string, e.g. "Used - Like New"
    condition: Condition = Condition.UNKNOWN  # normalized by the adapter
    url: str
    images: list[str] = Field(default_factory=list)
    seller: SellerInfo = Field(default_factory=SellerInfo)
    location: str | None = None
    listed_at: datetime | None = None
    scraped_at: datetime | None = None
    # Which canonical query produced this hit (for matching + cadence feedback).
    canonical_query_id: int | None = None
    # Adapter-specific extras that don't fit the normalized schema.
    extra: dict = Field(default_factory=dict)


class SearchQuery(BaseModel):
    """Normalized query handed to a scraper adapter."""

    model_config = ConfigDict(extra="ignore")

    keywords: str
    marketplace: Marketplace
    min_price: Decimal | None = None
    max_price: Decimal | None = None
    location: str | None = None
    condition: Condition | None = None
    canonical_query_id: int | None = None
    limit: int = 50
    filters: dict = Field(default_factory=dict)


class ProductRef(BaseModel):
    """Result of resolving a raw listing onto a canonical product."""

    model_config = ConfigDict(extra="ignore")

    product_id: int | None = None
    canonical_key: str  # stable fingerprint even when no DB product row exists yet
    canonical_name: str
    brand: str | None = None
    attributes: dict = Field(default_factory=dict)
    confidence: float = 0.0  # 0-1, how sure we are about the resolution


class PriceAnalysis(BaseModel):
    """Output of the valuation engine."""

    model_config = ConfigDict(extra="ignore")

    fair_price: Decimal | None = None
    deal_score: int = Field(ge=0, le=100, default=50)
    estimated_savings: Decimal = Decimal("0")
    discount_pct: float = 0.0  # fraction below fair price (0.25 == 25% off)
    confidence: float = Field(ge=0.0, le=1.0, default=0.0)
    sample_size: int = 0
    method: str = "unknown"  # e.g. "trimmed_weighted_median", "msrp_fallback"
    reasons: list[str] = Field(default_factory=list)


class ScamAnalysis(BaseModel):
    """Output of the scam detector."""

    model_config = ConfigDict(extra="ignore")

    probability: float = Field(ge=0.0, le=1.0, default=0.0)
    flags: list[ScamFlag] = Field(default_factory=list)
    explanations: list[str] = Field(default_factory=list)


class DealEvent(BaseModel):
    """Payload pushed onto ``stream:deal_events`` when a listing matches a search.

    Carries enough denormalized context for the notifier and SSE pusher to act
    without a DB round-trip on the hot path.
    """

    model_config = ConfigDict(extra="ignore")

    listing_id: int
    search_id: int
    user_id: int
    marketplace: Marketplace
    title: str
    url: str
    price: Decimal
    currency: str
    fair_price: Decimal | None
    deal_score: int
    estimated_savings: Decimal
    scam_probability: float
    alert_type: str  # AlertType value
    channels: list[str]  # NotificationChannel values
    image: str | None = None
    created_at: datetime
