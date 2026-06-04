"""Valuation engine — pure pricing logic.

Receives price samples (historical sold / ask data) and produces a
PriceAnalysis: fair price, deal score, savings, and confidence.

No I/O, no database access. All math is documented inline.
"""
from __future__ import annotations

import math
import statistics
from dataclasses import dataclass, field
from datetime import datetime, timezone
from decimal import Decimal, ROUND_HALF_UP
from typing import Sequence

from app.core.logging import get_logger
from app.domain.dto import PriceAnalysis
from app.domain.enums import Condition, DealTier

logger = get_logger(__name__)

# ---------------------------------------------------------------------------
# Input type
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class PriceSample:
    """A single historical price data-point for a product.

    Attributes:
        price:       The listed / sold price in the native currency.
        recorded_at: When this data point was observed.
        condition:   The condition of the item at that price.
        sold:        True if this was an actual sale, False if it is/was an ask.
    """

    price: Decimal
    recorded_at: datetime
    condition: Condition
    sold: bool


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

# Minimum number of samples to trust the market-based estimate.
_MIN_SAMPLES = 5

# Exponential-decay half-life for recency weighting: 30 days.
# weight = 2 ** (- age_days / HALF_LIFE_DAYS)
_HALF_LIFE_DAYS: float = 30.0

# Sold samples are considered more authoritative than asks.
_SOLD_WEIGHT_MULTIPLIER: float = 1.5


def _to_utc(dt: datetime) -> datetime:
    """Ensure a datetime is timezone-aware (UTC). Naive datetimes assumed UTC."""
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _age_days(recorded_at: datetime, now: datetime) -> float:
    """Return the age of a sample in fractional days (always >= 0)."""
    delta = now - _to_utc(recorded_at)
    return max(0.0, delta.total_seconds() / 86_400.0)


def _recency_weight(age_days: float) -> float:
    """Exponential decay weight in (0, 1].

    weight = 2^(-age / half_life)

    A 0-day-old sample has weight 1.0; a 30-day-old sample has weight 0.5;
    a 90-day-old sample has weight 0.125.
    """
    return math.pow(2.0, -age_days / _HALF_LIFE_DAYS)


def _winsorize(values: list[float], lo_pct: float = 5.0, hi_pct: float = 95.0) -> list[float]:
    """Drop values outside [lo_pct, hi_pct] percentile range (hard trim).

    This protects the median estimate against extreme outliers (e.g. a $1
    scam listing or a wildly overpriced ask).
    """
    if len(values) < 4:
        return values  # too few points to clip safely
    sorted_vals = sorted(values)
    n = len(sorted_vals)
    lo_idx = int(math.floor(n * lo_pct / 100.0))
    hi_idx = int(math.ceil(n * hi_pct / 100.0))
    # Ensure at least one element survives.
    lo_idx = min(lo_idx, n - 1)
    hi_idx = max(hi_idx, lo_idx + 1)
    return sorted_vals[lo_idx:hi_idx]


def _weighted_median(values: list[float], weights: list[float]) -> float:
    """Compute the weighted median.

    Algorithm: sort by value, accumulate weights, return the value at the
    50 % cumulative weight crossing.

    This is superior to a simple median when some data points should count
    more (e.g. recent sales, actual sold prices).
    """
    if not values:
        raise ValueError("Cannot compute weighted median of empty sequence")
    total_weight = sum(weights)
    if total_weight == 0:
        return statistics.median(values)

    # Sort by value, keeping weights aligned.
    paired = sorted(zip(values, weights), key=lambda x: x[0])
    cumulative = 0.0
    half = total_weight / 2.0
    for val, w in paired:
        cumulative += w
        if cumulative >= half:
            return val
    # Fallback (shouldn't happen).
    return paired[-1][0]


def _confidence_from_samples(
    adjusted_prices: list[float],
    sample_size: int,
) -> float:
    """Derive a confidence score in [0, 1].

    Confidence increases with sample count (asymptotic toward 1) and
    decreases with the coefficient of variation (relative spread) of prices.

    Formula:
        size_factor = 1 - 1/(1 + n/10)   [sigmoid-ish, saturates near 1 for large n]
        spread_factor = exp(-cv)           [cv = std/mean; tight cluster -> high confidence]
        confidence = size_factor * spread_factor
    """
    if sample_size == 0 or not adjusted_prices:
        return 0.0

    # Size factor: saturates toward 1.0.
    size_factor = 1.0 - 1.0 / (1.0 + sample_size / 10.0)

    # Spread factor based on coefficient of variation.
    if len(adjusted_prices) >= 2:
        mean = statistics.mean(adjusted_prices)
        if mean > 0:
            std = statistics.stdev(adjusted_prices)
            cv = std / mean
            spread_factor = math.exp(-cv)
        else:
            spread_factor = 0.5
    else:
        spread_factor = 0.5  # single sample: moderate uncertainty

    return min(1.0, size_factor * spread_factor)


def _deal_score_from_discount(discount_pct: float) -> int:
    """Map a fractional discount to an integer score in [0, 100].

    The curve is designed so that:
    - 0 % off  -> score ≈ 50   (fair price, neither hot nor overpriced)
    - 25 % off -> score ≈ 75   (good deal)
    - 50 % off -> score ≈ 91   (very hot)
    - 100% off -> score = 100  (asymptotic limit)
    - -25% over -> score ≈ 25  (overpriced)
    - -100% over -> score = 0

    Formula: score = 50 * (1 + tanh(k * discount_pct))
    where k ≈ 3 gives a reasonable S-curve.
    Clamp to [0, 100].
    """
    k = 3.0
    raw = 50.0 * (1.0 + math.tanh(k * discount_pct))
    return int(max(0, min(100, round(raw))))


# ---------------------------------------------------------------------------
# Engine
# ---------------------------------------------------------------------------


class PriceEngine:
    """Pure valuation engine.

    Usage::

        pe = PriceEngine()
        analysis = pe.estimate(
            price=Decimal("1100"),
            condition=Condition.GOOD,
            samples=[...],
        )
    """

    def estimate(
        self,
        *,
        price: Decimal,
        condition: Condition,
        samples: list[PriceSample],
        msrp: Decimal | None = None,
        now: datetime | None = None,
    ) -> PriceAnalysis:
        """Produce a PriceAnalysis for a listing.

        Parameters
        ----------
        price:      The listing price we are evaluating.
        condition:  The condition of the listing we are evaluating.
        samples:    Historical price observations for the same (or similar) product.
        msrp:       Manufacturer's suggested retail price (new, optional).
        now:        Reference timestamp (defaults to UTC now); injectable for testing.

        Returns
        -------
        PriceAnalysis with all fields populated.
        """
        if now is None:
            now = datetime.now(timezone.utc)
        now_utc = _to_utc(now)

        reasons: list[str] = []
        price_float = float(price)

        # ------------------------------------------------------------------ #
        # STEP 1: Normalise each sample to NEW-equivalent price, then adjust  #
        #         to the target condition.                                     #
        # ------------------------------------------------------------------ #
        # To compare apples to apples we:
        #   a) Divide each sample price by its condition's multiplier to get
        #      the implied NEW price for that transaction.
        #   b) Multiply by the *target* condition's multiplier so all samples
        #      now represent what this listing's condition should cost.
        target_mult = condition.value_multiplier

        adjusted: list[float] = []   # condition-adjusted prices
        raw_weights: list[float] = []  # combined recency + sold weights

        valid_sample_count = 0
        for s in samples:
            if s.price <= 0:
                continue  # sanity guard against corrupt data
            sample_mult = s.condition.value_multiplier
            if sample_mult == 0:
                continue
            # Normalise to NEW, then re-apply target condition multiplier.
            new_equiv = float(s.price) / sample_mult
            adjusted_price = new_equiv * target_mult

            age = _age_days(s.recorded_at, now_utc)
            time_w = _recency_weight(age)
            sold_w = _SOLD_WEIGHT_MULTIPLIER if s.sold else 1.0
            weight = time_w * sold_w

            adjusted.append(adjusted_price)
            raw_weights.append(weight)
            valid_sample_count += 1

        # ------------------------------------------------------------------ #
        # STEP 2: Outlier rejection — percentile-based hard trim.             #
        # ------------------------------------------------------------------ #
        if len(adjusted) >= 4:
            # Pair and filter together so weights stay aligned.
            sorted_by_price = sorted(zip(adjusted, raw_weights), key=lambda x: x[0])
            prices_sorted = [p for p, _ in sorted_by_price]
            n = len(prices_sorted)
            lo_idx = int(math.floor(n * 5.0 / 100.0))
            hi_idx = int(math.ceil(n * 95.0 / 100.0))
            lo_idx = min(lo_idx, n - 1)
            hi_idx = max(hi_idx, lo_idx + 1)
            trimmed_pairs = sorted_by_price[lo_idx:hi_idx]
            adjusted = [p for p, _ in trimmed_pairs]
            raw_weights = [w for _, w in trimmed_pairs]
            dropped = valid_sample_count - len(adjusted)
            if dropped > 0:
                reasons.append(f"Dropped {dropped} outlier sample(s) via 5th/95th percentile trim.")

        # ------------------------------------------------------------------ #
        # STEP 3 & 4: Recency weighting + sold weighting already embedded in  #
        #             raw_weights above.  Now compute weighted median.        #
        # ------------------------------------------------------------------ #

        sample_size = len(adjusted)

        # ------------------------------------------------------------------ #
        # STEP 6: Cold-start handling.                                        #
        # ------------------------------------------------------------------ #
        if sample_size < _MIN_SAMPLES:
            if msrp is not None:
                fair_price_float = float(msrp) * target_mult
                fair_price = Decimal(str(round(fair_price_float, 2)))
                method = "msrp_fallback"
                confidence = 0.2  # low — MSRP is a rough proxy
                reasons.append(
                    f"Too few market samples ({sample_size}); using MSRP × "
                    f"{target_mult:.2f} ({condition.value}) as fair price."
                )
            else:
                # Truly insufficient data.
                return PriceAnalysis(
                    fair_price=None,
                    deal_score=50,
                    estimated_savings=Decimal("0"),
                    discount_pct=0.0,
                    confidence=0.0,
                    sample_size=sample_size,
                    method="insufficient_data",
                    reasons=["Insufficient market data and no MSRP available."],
                )
        else:
            # ---------------------------------------------------------------- #
            # STEP 5: Weighted median of adjusted, weighted samples.           #
            # ---------------------------------------------------------------- #
            fair_price_float = _weighted_median(adjusted, raw_weights)
            fair_price = Decimal(str(round(fair_price_float, 2)))
            method = "trimmed_weighted_median"
            confidence = _confidence_from_samples(adjusted, sample_size)
            reasons.append(
                f"Fair price computed from {sample_size} samples using "
                f"recency-weighted median (half-life={_HALF_LIFE_DAYS} days)."
            )

        # ------------------------------------------------------------------ #
        # STEPS 7–9: Derive deal_score, savings, discount_pct.               #
        # ------------------------------------------------------------------ #
        fair_float = float(fair_price)
        if fair_float > 0:
            discount_pct = (fair_float - price_float) / fair_float
        else:
            discount_pct = 0.0

        deal_score = _deal_score_from_discount(discount_pct)

        # Estimated savings (never negative; you can't "save" on an overpriced item).
        estimated_savings = max(Decimal("0"), fair_price - price)
        estimated_savings = estimated_savings.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

        if discount_pct > 0:
            reasons.append(
                f"Listing is {discount_pct * 100:.1f}% below estimated fair price "
                f"(${fair_price}), saving ~${estimated_savings}."
            )
        elif discount_pct < 0:
            reasons.append(
                f"Listing is {abs(discount_pct) * 100:.1f}% above estimated fair price "
                f"(${fair_price})."
            )
        else:
            reasons.append(f"Listing is priced at estimated fair value (${fair_price}).")

        logger.debug(
            "price_estimate",
            price=str(price),
            fair_price=str(fair_price),
            deal_score=deal_score,
            discount_pct=round(discount_pct, 4),
            confidence=round(confidence, 3),
            sample_size=sample_size,
            method=method,
        )

        return PriceAnalysis(
            fair_price=fair_price,
            deal_score=deal_score,
            estimated_savings=estimated_savings,
            discount_pct=discount_pct,
            confidence=confidence,
            sample_size=sample_size,
            method=method,
            reasons=reasons,
        )

    # ------------------------------------------------------------------
    # Convenience helper
    # ------------------------------------------------------------------

    def deal_tier(self, score: int) -> DealTier:
        """Map a numeric deal score to a DealTier bucket.

        Uses the canonical from_score classmethod so the logic is centralised.
        """
        return DealTier.from_score(score)
