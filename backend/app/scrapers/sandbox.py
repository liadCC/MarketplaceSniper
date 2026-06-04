"""SandboxScraper — deterministic, zero-network adapter for tests and local dev.

Generates realistic RawListings seeded by the hash of the query keywords so
results are stable across invocations. Includes:
  - A spread of prices around a notional "market price"
  - Several great deals, a few overpriced listings
  - One obvious scam (80 % off, duplicate image URL, scammy description)
  - Varied conditions, sellers, and locations
"""
from __future__ import annotations

import hashlib
import random
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any

from app.core.logging import get_logger
from app.domain.dto import RawListing, SearchQuery, SellerInfo
from app.domain.enums import Condition, Marketplace
from app.ports.proxy import ProxyProvider
from app.ports.scraper import ScraperConfig
from app.scrapers.base import BaseScraper

logger = get_logger(__name__)

# Notional "market price" multipliers relative to the computed base price.
# Each entry: (price_multiplier, condition, deal_quality_label)
_PRICE_SCENARIOS: list[tuple[float, Condition, str]] = [
    (0.55, Condition.GOOD, "hot_deal"),
    (0.65, Condition.LIKE_NEW, "great_deal"),
    (0.70, Condition.EXCELLENT, "good_deal"),
    (0.75, Condition.GOOD, "good_deal"),
    (0.85, Condition.EXCELLENT, "fair_deal"),
    (0.90, Condition.LIKE_NEW, "fair_deal"),
    (0.95, Condition.NEW, "fair_deal"),
    (1.00, Condition.GOOD, "retail"),
    (1.05, Condition.NEW, "slightly_over"),
    (1.15, Condition.NEW, "overpriced"),
    (1.30, Condition.LIKE_NEW, "overpriced"),
]

_CONDITIONS_DESCRIPTIONS: dict[Condition, str] = {
    Condition.NEW: "Brand new, unopened, in original retail box.",
    Condition.LIKE_NEW: "Like new condition. Used once or twice. No scratches.",
    Condition.EXCELLENT: "Excellent condition. Minor signs of use. Fully functional.",
    Condition.GOOD: "Good working condition. Normal wear. All accessories included.",
    Condition.FAIR: "Fair condition. Visible wear and minor scratches but works perfectly.",
    Condition.POOR: "Poor condition. Heavy wear. Still functional. Sold as-is.",
    Condition.FOR_PARTS: "For parts or not working. Not tested.",
    Condition.UNKNOWN: "Condition not specified.",
}

_LOCATIONS: list[str] = [
    "Los Angeles, CA",
    "New York, NY",
    "Chicago, IL",
    "Houston, TX",
    "Phoenix, AZ",
    "Philadelphia, PA",
    "San Antonio, TX",
    "San Diego, CA",
    "Dallas, TX",
    "Austin, TX",
    "Seattle, WA",
    "Denver, CO",
]

_SELLER_NAMES: list[str] = [
    "TechDealsPro",
    "GadgetGuru99",
    "ElectronicsHub",
    "QuickFlip_Alex",
    "ThriftedTech",
    "BargainBay_Sam",
    "UrbanReseller",
    "TechRecycler",
    "DailyDealsUSA",
    "GadgetClearance",
]

_SCAM_DESCRIPTION = (
    "AMAZING DEAL!! Brand new sealed in box never opened!! Selling because I got "
    "two as gifts. Must sell ASAP. Only accepting PayPal Friends & Family or Zelle. "
    "Contact me via WhatsApp: +1-555-0199. Price is firm. Will ship worldwide. "
    "No returns. Act fast this deal won't last!!!"
)

_STOCK_IMAGE_URL = "https://sandbox.example.com/stock_photo_duplicate.jpg"


def _seed_from_keywords(keywords: str) -> int:
    """Deterministic seed from query keywords."""
    return int(hashlib.sha256(keywords.lower().strip().encode()).hexdigest()[:8], 16)


def _estimate_market_price(keywords: str, rng: random.Random) -> Decimal:
    """Heuristic market price based on keyword signals."""
    kw = keywords.lower()
    # GPU / high-value electronics
    if any(tok in kw for tok in ["rtx", "rx 7", "rx 6", "4090", "4080", "4070", "4060"]):
        base = rng.randint(300, 1800)
    elif any(tok in kw for tok in ["laptop", "macbook", "thinkpad", "xps"]):
        base = rng.randint(400, 2500)
    elif any(tok in kw for tok in ["iphone", "samsung", "pixel", "smartphone"]):
        base = rng.randint(300, 1200)
    elif any(tok in kw for tok in ["ps5", "playstation", "xbox", "nintendo", "switch"]):
        base = rng.randint(200, 600)
    elif any(tok in kw for tok in ["monitor", "display", "screen"]):
        base = rng.randint(150, 800)
    elif any(tok in kw for tok in ["headphone", "airpod", "speaker", "audio"]):
        base = rng.randint(50, 400)
    elif any(tok in kw for tok in ["camera", "dslr", "mirrorless", "lens"]):
        base = rng.randint(200, 3000)
    elif any(tok in kw for tok in ["watch", "smartwatch", "apple watch"]):
        base = rng.randint(100, 800)
    else:
        base = rng.randint(30, 500)
    return Decimal(str(base))


def _make_seller(name: str, rng: random.Random) -> SellerInfo:
    return SellerInfo(
        external_id=f"sandbox_{hashlib.md5(name.encode()).hexdigest()[:8]}",
        name=name,
        rating=round(rng.uniform(3.5, 5.0), 1),
        review_count=rng.randint(5, 2000),
        is_verified=rng.random() > 0.3,
        response_rate=round(rng.uniform(0.7, 1.0), 2),
    )


class SandboxScraper(BaseScraper):
    """Deterministic, network-free scraper for tests and local dev."""

    marketplace = Marketplace.SANDBOX

    def __init__(
        self,
        config: ScraperConfig,
        proxy_provider: ProxyProvider | None = None,
    ) -> None:
        super().__init__(config, proxy_provider)

    async def _search_impl(self, query: SearchQuery) -> list[RawListing]:
        rng = random.Random(_seed_from_keywords(query.keywords))
        market_price = _estimate_market_price(query.keywords, rng)

        listings: list[RawListing] = []
        scenarios = _PRICE_SCENARIOS[: query.limit]
        # Pad if limit > available scenarios
        while len(scenarios) < min(query.limit, 15):
            scenarios = scenarios + _PRICE_SCENARIOS

        for idx, (multiplier, condition, _label) in enumerate(
            scenarios[: query.limit]
        ):
            price = (market_price * Decimal(str(multiplier))).quantize(Decimal("0.01"))

            # Apply price filter
            if query.min_price is not None and price < query.min_price:
                continue
            if query.max_price is not None and price > query.max_price:
                continue

            # Apply condition filter
            if query.condition is not None and condition != query.condition:
                continue

            seller_name = _SELLER_NAMES[idx % len(_SELLER_NAMES)]
            external_id = f"sandbox_{hashlib.md5(f'{query.keywords}:{idx}'.encode()).hexdigest()[:12]}"
            title = f"{query.keywords} — {condition.value.replace('_', ' ').title()} ({_label.replace('_', ' ').title()})"
            description = _CONDITIONS_DESCRIPTIONS.get(condition, "")

            listing = RawListing(
                marketplace=Marketplace.SANDBOX,
                external_id=external_id,
                title=title,
                description=description,
                price=price,
                currency="USD",
                original_price=market_price if multiplier < 1.0 else None,
                condition_raw=condition.value,
                condition=condition,
                url=f"https://sandbox.example.com/listing/{external_id}",
                images=[
                    f"https://sandbox.example.com/img/{external_id}_0.jpg",
                    f"https://sandbox.example.com/img/{external_id}_1.jpg",
                ],
                seller=_make_seller(seller_name, rng),
                location=_LOCATIONS[idx % len(_LOCATIONS)],
                listed_at=datetime.now(timezone.utc),
                scraped_at=datetime.now(timezone.utc),
                canonical_query_id=query.canonical_query_id,
                extra={"sandbox": True, "scenario": _label},
            )
            listings.append(listing)

        # Always inject one obvious scam listing (not affected by price filter)
        scam_price = (market_price * Decimal("0.20")).quantize(Decimal("0.01"))
        scam_id = f"sandbox_scam_{hashlib.md5(query.keywords.encode()).hexdigest()[:12]}"
        scam_listing = RawListing(
            marketplace=Marketplace.SANDBOX,
            external_id=scam_id,
            title=f"AMAZING DEAL {query.keywords} 80% OFF LIMITED TIME",
            description=_SCAM_DESCRIPTION,
            price=scam_price,
            currency="USD",
            original_price=market_price,
            condition_raw="New",
            condition=Condition.NEW,
            url=f"https://sandbox.example.com/listing/{scam_id}",
            images=[_STOCK_IMAGE_URL, _STOCK_IMAGE_URL],  # duplicate — scam signal
            seller=SellerInfo(
                external_id="sandbox_scammer_001",
                name="BestDealsEver2024",
                rating=None,
                review_count=0,
                is_verified=False,
                response_rate=None,
            ),
            location="Unknown",
            listed_at=datetime.now(timezone.utc),
            scraped_at=datetime.now(timezone.utc),
            canonical_query_id=query.canonical_query_id,
            extra={"sandbox": True, "scenario": "scam"},
        )
        listings.append(scam_listing)

        logger.info(
            "sandbox.search_complete",
            keywords=query.keywords,
            count=len(listings),
        )
        return listings

    async def get_listing_detail(self, url: str) -> RawListing | None:
        # No network — sandbox listings are complete as returned by search
        logger.debug("sandbox.get_listing_detail", url=url)
        return None
