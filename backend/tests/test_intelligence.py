"""Unit tests for the pure intelligence libraries (no DB / network)."""
from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest

from app.domain.dto import RawListing, SellerInfo
from app.domain.enums import Condition, Marketplace
from app.intelligence.price_engine import PriceEngine, PriceSample
from app.intelligence.resolver import ProductResolver
from app.intelligence.scam_detector import ScamDetector
from app.intelligence.search_engine import search_engine


def _samples(prices, days_old=None, condition=Condition.GOOD, sold=True):
    now = datetime.now(UTC)
    days_old = days_old or list(range(1, len(prices) + 1))
    return [
        PriceSample(price=Decimal(p), recorded_at=now - timedelta(days=d), condition=condition, sold=sold)
        for p, d in zip(prices, days_old)
    ]


class TestSearchEngineCoalescing:
    def test_synonym_typo_variants_collapse(self):
        fp_a = search_engine.fingerprint(search_engine.canonical_keywords("RTX 4090"), ["ebay"], {})
        fp_b = search_engine.fingerprint(search_engine.canonical_keywords("rtx4090"), ["ebay"], {})
        assert fp_a == fp_b

    def test_different_queries_differ(self):
        fp_a = search_engine.fingerprint(search_engine.canonical_keywords("RTX 4090"), ["ebay"], {})
        fp_b = search_engine.fingerprint(search_engine.canonical_keywords("RTX 4080"), ["ebay"], {})
        assert fp_a != fp_b

    def test_marketplace_set_affects_fingerprint(self):
        kw = search_engine.canonical_keywords("iphone 15")
        assert search_engine.fingerprint(kw, ["ebay"], {}) != search_engine.fingerprint(
            kw, ["ebay", "mercari"], {}
        )


class TestPriceEngine:
    def setup_method(self):
        self.engine = PriceEngine()

    def test_great_deal_scores_high(self):
        analysis = self.engine.estimate(
            price=Decimal("1000"),
            condition=Condition.GOOD,
            samples=_samples([1500, 1480, 1520, 1490, 1510, 1505]),
        )
        assert analysis.fair_price is not None
        assert analysis.deal_score >= 70
        assert analysis.estimated_savings > 0

    def test_overpriced_scores_low(self):
        analysis = self.engine.estimate(
            price=Decimal("2000"),
            condition=Condition.GOOD,
            samples=_samples([1500, 1480, 1520, 1490, 1510, 1505]),
        )
        assert analysis.deal_score < 50

    def test_outlier_does_not_wreck_median(self):
        # A $1 scam sample must not collapse the fair price.
        analysis = self.engine.estimate(
            price=Decimal("1400"),
            condition=Condition.GOOD,
            samples=_samples([1500, 1480, 1520, 1490, 1510, 1, 1, 9999]),
        )
        assert analysis.fair_price is not None
        assert analysis.fair_price > Decimal("1000")

    def test_insufficient_data_is_neutral(self):
        analysis = self.engine.estimate(
            price=Decimal("500"), condition=Condition.GOOD, samples=[]
        )
        assert analysis.deal_score == 50
        assert analysis.confidence == 0.0

    def test_msrp_cold_start_fallback(self):
        analysis = self.engine.estimate(
            price=Decimal("500"),
            condition=Condition.GOOD,
            samples=[],
            msrp=Decimal("1000"),
        )
        assert analysis.method == "msrp_fallback"
        assert analysis.fair_price is not None


class TestScamDetector:
    def setup_method(self):
        self.detector = ScamDetector()

    def _listing(self, **kw) -> RawListing:
        defaults = dict(
            marketplace=Marketplace.SANDBOX,
            external_id="x1",
            title="item",
            price=Decimal("100"),
            url="http://example.com/x1",
        )
        defaults.update(kw)
        return RawListing(**defaults)

    def test_payment_red_flags_raise_probability(self):
        listing = self._listing(
            title="iPhone 15 Pro Max",
            description="Wire transfer only, ship only no pickup, urgent must sell today",
        )
        result = self.detector.analyze(listing=listing)
        assert result.probability > 0.4
        assert result.flags

    def test_clean_listing_is_low_risk(self):
        listing = self._listing(
            title="Used Nintendo Switch OLED",
            description="Great condition, local pickup welcome, original box included.",
            seller=SellerInfo(review_count=120, rating=4.9),
        )
        result = self.detector.analyze(listing=listing)
        assert result.probability < 0.3


class TestProductResolver:
    def test_title_variants_resolve_to_same_product(self):
        resolver = ProductResolver()
        a = resolver.resolve(
            RawListing(
                marketplace=Marketplace.EBAY,
                external_id="a",
                title="Apple iPhone 15 Pro Max 256GB",
                price=Decimal("900"),
                url="http://x/a",
            )
        )
        b = resolver.resolve(
            RawListing(
                marketplace=Marketplace.MERCARI,
                external_id="b",
                title="iPhone15 ProMax (256 gb) - mint",
                price=Decimal("880"),
                url="http://x/b",
            )
        )
        assert a.canonical_key == b.canonical_key
