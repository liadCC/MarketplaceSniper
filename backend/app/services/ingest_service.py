"""Ingestion: turn a RawListing into a persisted, scored Listing.

This is the per-item core of the pipeline hot path:
  upsert listing -> resolve product -> value -> scam-score -> write versioned
  intelligence -> append price history.
Pure intelligence libs do the thinking; this service owns persistence + wiring.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.logging import get_logger
from app.domain.dto import PriceAnalysis, RawListing, ScamAnalysis
from app.domain.enums import Condition
from app.intelligence import Deduplicator, PriceEngine, ProductResolver, ScamDetector
from app.intelligence.price_engine import PriceSample
from app.models.listing import Listing
from app.models.listing_intelligence import ListingIntelligence
from app.models.price_history import PriceHistory
from app.models.product import Product

logger = get_logger(__name__)

MODEL_VERSION = "v1"
_resolver = ProductResolver()
_price_engine = PriceEngine()
_scam_detector = ScamDetector()
_dedup = Deduplicator()


@dataclass(slots=True)
class IngestResult:
    listing: Listing
    intelligence: ListingIntelligence
    price_analysis: PriceAnalysis
    scam_analysis: ScamAnalysis
    is_new: bool


async def _get_or_create_product(db: AsyncSession, raw: RawListing) -> Product:
    ref = _resolver.resolve(raw)
    existing = await db.execute(
        select(Product).where(Product.canonical_key == ref.canonical_key)
    )
    product = existing.scalar_one_or_none()
    if product is None:
        product = Product(
            canonical_key=ref.canonical_key,
            canonical_name=ref.canonical_name,
            brand=ref.brand,
            attributes=ref.attributes,
        )
        db.add(product)
        await db.flush()
    return product


async def _upsert_listing(
    db: AsyncSession, raw: RawListing, product: Product
) -> tuple[Listing, bool]:
    existing = await db.execute(
        select(Listing).where(
            Listing.marketplace == raw.marketplace.value,
            Listing.external_id == raw.external_id,
        )
    )
    listing = existing.scalar_one_or_none()
    is_new = listing is None
    scraped_at = raw.scraped_at or datetime.now(UTC)

    content_hash = _dedup.content_hash(raw)
    if listing is None:
        listing = Listing(
            marketplace=raw.marketplace.value,
            external_id=raw.external_id,
            product_id=product.id,
            content_hash=content_hash,
        )
        db.add(listing)

    # (Re)apply the latest scraped values.
    listing.title = raw.title
    listing.description = raw.description
    listing.price = raw.price
    listing.original_price = raw.original_price
    listing.currency = raw.currency
    listing.condition = raw.condition.value
    listing.condition_raw = raw.condition_raw
    listing.location = raw.location
    listing.url = raw.url
    listing.images = raw.images
    listing.seller_info = raw.seller.model_dump(mode="json")
    listing.listed_at = raw.listed_at
    listing.scraped_at = scraped_at
    listing.product_id = product.id
    listing.content_hash = content_hash
    listing.cluster_id = _dedup.cluster_key(content_hash, listing.image_phash)
    listing.is_active = True
    await db.flush()
    return listing, is_new


async def _price_samples(
    db: AsyncSession, product_id: int, limit: int = 200
) -> list[PriceSample]:
    rows = await db.execute(
        select(
            PriceHistory.price,
            PriceHistory.recorded_at,
            PriceHistory.condition,
            PriceHistory.sold,
        )
        .where(PriceHistory.product_id == product_id)
        .order_by(PriceHistory.recorded_at.desc())
        .limit(limit)
    )
    samples: list[PriceSample] = []
    for price, recorded_at, condition, sold in rows.all():
        try:
            cond = Condition(condition)
        except ValueError:
            cond = Condition.UNKNOWN
        samples.append(PriceSample(price=price, recorded_at=recorded_at, condition=cond, sold=sold))
    return samples


async def _write_intelligence(
    db: AsyncSession,
    listing: Listing,
    price: PriceAnalysis,
    scam: ScamAnalysis,
) -> ListingIntelligence:
    # Demote the previous current row, then insert the new current one (versioned).
    await db.execute(
        update(ListingIntelligence)
        .where(
            ListingIntelligence.listing_id == listing.id,
            ListingIntelligence.is_current.is_(True),
        )
        .values(is_current=False)
    )
    intel = ListingIntelligence(
        listing_id=listing.id,
        model_version=MODEL_VERSION,
        is_current=True,
        fair_price=price.fair_price,
        deal_score=price.deal_score,
        estimated_savings=price.estimated_savings,
        discount_pct=price.discount_pct,
        confidence=price.confidence,
        valuation_sample_size=price.sample_size,
        valuation_method=price.method,
        scam_probability=scam.probability,
        scam_flags=[f.value for f in scam.flags],
        explanations={"price": price.reasons, "scam": scam.explanations},
    )
    db.add(intel)
    await db.flush()
    return intel


async def process(db: AsyncSession, raw: RawListing) -> IngestResult:
    product = await _get_or_create_product(db, raw)
    listing, is_new = await _upsert_listing(db, raw, product)

    samples = await _price_samples(db, product.id)
    price_analysis = _price_engine.estimate(
        price=raw.price,
        condition=raw.condition,
        samples=samples,
        msrp=product.msrp,
    )
    scam_analysis = _scam_detector.analyze(
        listing=raw, price_analysis=price_analysis
    )
    intel = await _write_intelligence(db, listing, price_analysis, scam_analysis)

    # Append this observation to the price history (an "ask", not a confirmed sale).
    # Idempotent: one observation per (recorded_at, product, marketplace, condition) is
    # sufficient for valuation, and DO NOTHING makes re-scraping the same listing safe.
    await db.execute(
        pg_insert(PriceHistory)
        .values(
            recorded_at=listing.scraped_at,
            product_id=product.id,
            marketplace=raw.marketplace.value,
            condition=raw.condition.value,
            price=raw.price,
            currency=raw.currency,
            sold=False,
        )
        .on_conflict_do_nothing()
    )
    logger.info(
        "listing_ingested",
        listing_id=listing.id,
        is_new=is_new,
        deal_score=intel.deal_score,
        scam=round(intel.scam_probability, 2),
    )
    return IngestResult(
        listing=listing,
        intelligence=intel,
        price_analysis=price_analysis,
        scam_analysis=scam_analysis,
        is_new=is_new,
    )
