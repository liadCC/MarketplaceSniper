"""Scam detection engine — pure feature-extraction pipeline.

Converts a RawListing (and optional PriceAnalysis / dedup_signals) into a
ScamAnalysis: a probability score, a list of ScamFlags, and human-readable
explanation strings.

The scoring function (_score) is designed to be swappable with a trained ML
model — the rest of the pipeline stays unchanged.

No I/O, no database access.
"""
from __future__ import annotations

import math
import re
from datetime import datetime, timedelta, timezone
from typing import NamedTuple

from app.core.logging import get_logger
from app.domain.dto import PriceAnalysis, RawListing, ScamAnalysis
from app.domain.enums import ScamFlag

logger = get_logger(__name__)

# ---------------------------------------------------------------------------
# Scam keyword / pattern tables
# ---------------------------------------------------------------------------

# Each entry: (ScamFlag, list-of-keyword-patterns, weight_when_matched)
# Keywords are lowercased; matched against normalized listing text.
# Groups may trigger multiple times; the weight is per-group, not per keyword.

class _KeywordGroup(NamedTuple):
    flag: ScamFlag
    patterns: list[str]       # plain substrings (lowercased) OR regex strings
    weight: float              # contribution to combined probability when triggered


# Payment red-flags — these indicate the seller wants to bypass buyer protections.
_OFFPLATFORM_PAYMENT_KEYWORDS = _KeywordGroup(
    flag=ScamFlag.OFFPLATFORM_PAYMENT,
    patterns=[
        "western union",
        "wire transfer",
        "bank transfer",
        "zelle only",
        "cash app only",
        "venmo only",
        "paypal friends and family",
        "paypal f&f",
        "paypal ff",
        "gift card",
        "google play card",
        "amazon gift card",
        "itunes card",
        "apple gift card",
        "bitcoin",
        "crypto only",
        "ethereum",
        "monero",
    ],
    weight=0.60,
)

# Shipping-only pressure (no in-person pickup) — high correlation with scams.
_SHIP_ONLY_KEYWORDS = _KeywordGroup(
    flag=ScamFlag.SHIP_ONLY_NO_PICKUP,
    patterns=[
        "ship only",
        "shipping only",
        "no pickup",
        "no local pickup",
        "no meetup",
        "no meet up",
        "no local meeting",
        "delivery only",
        "will not meet",
    ],
    weight=0.35,
)

# Urgency / pressure tactics — manufactured scarcity.
_URGENCY_KEYWORDS = _KeywordGroup(
    flag=ScamFlag.URGENCY_PRESSURE,
    patterns=[
        "must sell today",
        "selling fast",
        "first come first served",
        "urgent sale",
        "emergency sale",
        "moving sale urgent",
        "limited time",
        "act now",
        "serious buyers only",
        "no time wasters",
        "will delete soon",
        "price drops daily",
        "last chance",
        "selling due to",
        "need gone asap",
    ],
    weight=0.25,
)

# Requests to move the conversation off-platform.
_EXTERNAL_CONTACT_KEYWORDS = _KeywordGroup(
    flag=ScamFlag.EXTERNAL_LINK,
    patterns=[
        "contact me at",
        "text me at",
        "whatsapp me",
        "email me at",
        "dm on instagram",
        "reach me on telegram",
        "http://",
        "https://",
        "t.me/",
        "wa.me/",
        "bit.ly",
        "tinyurl",
    ],
    weight=0.30,
)

# Suspicious generic descriptions that suggest copied/fake content.
_GENERIC_DESCRIPTION_PHRASES = _KeywordGroup(
    flag=ScamFlag.GENERIC_DESCRIPTION,
    patterns=[
        "100% original",
        "100% genuine",
        "100% authentic",
        "comes with all accessories",
        "perfect working condition",
        "like brand new",
        "no issues whatsoever",
        "works perfectly",
        "scratch free",
        "no scratches",
    ],
    weight=0.15,
)

# Suspicious multi-lingual keywords (Hebrew, Japanese, Russian etc.) – we only
# scan for Latin-script scam phrases; non-latin text is left to the ML layer.
_SUSPICIOUS_GENERAL_KEYWORDS = _KeywordGroup(
    flag=ScamFlag.SUSPICIOUS_KEYWORDS,
    patterns=[
        "too good to be true",
        "guaranteed delivery",
        "100% satisfaction",
        "no refund",
        "all sales final",
        "sold as is",
        "no return",
        "not responsible",
        "contact before buying",
        "price negotiable dm",
        "swipe up",
        "click link in bio",
    ],
    weight=0.20,
)

_ALL_KEYWORD_GROUPS: list[_KeywordGroup] = [
    _OFFPLATFORM_PAYMENT_KEYWORDS,
    _SHIP_ONLY_KEYWORDS,
    _URGENCY_KEYWORDS,
    _EXTERNAL_CONTACT_KEYWORDS,
    _GENERIC_DESCRIPTION_PHRASES,
    _SUSPICIOUS_GENERAL_KEYWORDS,
]

# ---------------------------------------------------------------------------
# New-seller thresholds
# ---------------------------------------------------------------------------

# An account created within this many days is considered "new".
_NEW_ACCOUNT_DAYS = 30

# A seller with fewer than this many reviews is considered to have no history.
_NO_HISTORY_REVIEW_THRESHOLD = 3

# ---------------------------------------------------------------------------
# Price-too-good threshold
# ---------------------------------------------------------------------------

# If the discount fraction exceeds this AND confidence is >= this, flag it.
_PRICE_TOO_GOOD_DISCOUNT = 0.50
_PRICE_TOO_GOOD_CONFIDENCE = 0.40


# ---------------------------------------------------------------------------
# Feature representation
# ---------------------------------------------------------------------------

class _Feature(NamedTuple):
    flag: ScamFlag
    weight: float
    explanation: str


# ---------------------------------------------------------------------------
# Detector
# ---------------------------------------------------------------------------


class ScamDetector:
    """Pure scam-analysis pipeline.

    The _score() method is intentionally separated from feature extraction so
    it can be replaced with a trained ML model without changing the caller API.
    """

    # ------------------------------------------------------------------
    # Main entry point
    # ------------------------------------------------------------------

    def analyze(
        self,
        *,
        listing: RawListing,
        price_analysis: PriceAnalysis | None = None,
        dedup_signals: dict | None = None,
    ) -> ScamAnalysis:
        """Analyse a listing and return a ScamAnalysis.

        Parameters
        ----------
        listing:        The raw listing to analyse.
        price_analysis: Optional valuation output; enables PRICE_TOO_GOOD detection.
        dedup_signals:  Optional dict from the deduplicator; keys used:
                        ``"is_stock_photo"`` (bool),
                        ``"duplicate_image_count"`` (int),
                        ``"cross_seller_reuse"`` (bool).

        Returns
        -------
        ScamAnalysis with probability, flags, and explanations.
        """
        features: list[_Feature] = []

        # Prepare lowercased text corpus for keyword scanning.
        text_parts = [listing.title.lower()]
        if listing.description:
            text_parts.append(listing.description.lower())
        full_text = " ".join(text_parts)

        # ---- PRICE_TOO_GOOD -------------------------------------------- #
        features.extend(self._check_price_too_good(price_analysis))

        # ---- Keyword-based flags --------------------------------------- #
        features.extend(self._check_keywords(full_text))

        # ---- Seller account signals ------------------------------------ #
        features.extend(self._check_seller(listing))

        # ---- Dedup / image signals ------------------------------------- #
        features.extend(self._check_dedup_signals(dedup_signals or {}))

        # ---- Aggregate ------------------------------------------------ #
        probability = self._score(features)

        unique_flags: list[ScamFlag] = []
        seen_flags: set[ScamFlag] = set()
        explanations: list[str] = []
        for feat in features:
            if feat.flag not in seen_flags:
                unique_flags.append(feat.flag)
                seen_flags.add(feat.flag)
            explanations.append(feat.explanation)

        # Sort flags by weight descending so the most critical appear first.
        flag_weights: dict[ScamFlag, float] = {}
        for feat in features:
            flag_weights[feat.flag] = flag_weights.get(feat.flag, 0.0) + feat.weight
        unique_flags.sort(key=lambda f: flag_weights.get(f, 0.0), reverse=True)

        logger.debug(
            "scam_analysis",
            title=listing.title[:80],
            probability=round(probability, 3),
            flags=[f.value for f in unique_flags],
        )

        return ScamAnalysis(
            probability=probability,
            flags=unique_flags,
            explanations=explanations,
        )

    # ------------------------------------------------------------------
    # Feature extractors
    # ------------------------------------------------------------------

    def _check_price_too_good(
        self, pa: PriceAnalysis | None
    ) -> list[_Feature]:
        """Trigger PRICE_TOO_GOOD if the deal is suspiciously deep."""
        if pa is None or pa.fair_price is None:
            return []
        if (
            pa.discount_pct > _PRICE_TOO_GOOD_DISCOUNT
            and pa.confidence >= _PRICE_TOO_GOOD_CONFIDENCE
        ):
            discount_str = f"{pa.discount_pct * 100:.0f}%"
            return [
                _Feature(
                    flag=ScamFlag.PRICE_TOO_GOOD,
                    weight=0.50,
                    explanation=(
                        f"Price is {discount_str} below estimated fair value "
                        f"(${pa.fair_price}) with confidence "
                        f"{pa.confidence:.0%} — suspiciously cheap."
                    ),
                )
            ]
        return []

    def _check_keywords(self, full_text: str) -> list[_Feature]:
        """Scan text against all keyword groups; return one feature per hit."""
        features: list[_Feature] = []
        for group in _ALL_KEYWORD_GROUPS:
            matched: list[str] = []
            for pattern in group.patterns:
                if pattern in full_text:
                    matched.append(pattern)
            if matched:
                snippet = ", ".join(f'"{m}"' for m in matched[:3])
                features.append(
                    _Feature(
                        flag=group.flag,
                        weight=group.weight,
                        explanation=(
                            f"Listing contains {group.flag.value} indicator(s): {snippet}."
                        ),
                    )
                )
        return features

    def _check_seller(self, listing: RawListing) -> list[_Feature]:
        """Evaluate seller account signals."""
        features: list[_Feature] = []
        seller = listing.seller

        # New account detection.
        if seller.account_created_at is not None:
            created = seller.account_created_at
            if created.tzinfo is None:
                created = created.replace(tzinfo=timezone.utc)
            age_days = (datetime.now(timezone.utc) - created).days
            if age_days <= _NEW_ACCOUNT_DAYS:
                features.append(
                    _Feature(
                        flag=ScamFlag.NEW_SELLER_ACCOUNT,
                        weight=0.35,
                        explanation=(
                            f"Seller account is only {age_days} day(s) old "
                            f"(threshold: {_NEW_ACCOUNT_DAYS} days)."
                        ),
                    )
                )

        # No / very little review history.
        review_count = seller.review_count
        if review_count is not None and review_count < _NO_HISTORY_REVIEW_THRESHOLD:
            features.append(
                _Feature(
                    flag=ScamFlag.NO_SELLER_HISTORY,
                    weight=0.25,
                    explanation=(
                        f"Seller has only {review_count} review(s) "
                        f"(threshold: {_NO_HISTORY_REVIEW_THRESHOLD})."
                    ),
                )
            )
        elif review_count is None:
            # No review data at all: mild signal.
            features.append(
                _Feature(
                    flag=ScamFlag.NO_SELLER_HISTORY,
                    weight=0.10,
                    explanation="No seller review data available.",
                )
            )

        return features

    def _check_dedup_signals(self, dedup_signals: dict) -> list[_Feature]:
        """Convert dedup_signals dict into features."""
        features: list[_Feature] = []

        if dedup_signals.get("is_stock_photo"):
            features.append(
                _Feature(
                    flag=ScamFlag.STOCK_PHOTO,
                    weight=0.30,
                    explanation="Image appears to be a generic stock photo.",
                )
            )

        dup_count = dedup_signals.get("duplicate_image_count", 0)
        if isinstance(dup_count, int) and dup_count > 0:
            features.append(
                _Feature(
                    flag=ScamFlag.DUPLICATE_IMAGES,
                    weight=0.25,
                    explanation=(
                        f"Image hash matches {dup_count} other listing(s) "
                        f"— likely duplicated photo."
                    ),
                )
            )

        if dedup_signals.get("cross_seller_reuse"):
            features.append(
                _Feature(
                    flag=ScamFlag.CROSS_SELLER_REUSE,
                    weight=0.55,
                    explanation=(
                        "Same image or description cluster detected across multiple "
                        "distinct sellers — possible scam ring."
                    ),
                )
            )

        return features

    # ------------------------------------------------------------------
    # Scorer — swappable with an ML model
    # ------------------------------------------------------------------

    def _score(self, features: list[_Feature]) -> float:
        """Combine feature weights into a single probability in [0, 1].

        Algorithm: noisy-OR / saturating accumulation.
            P = 1 - ∏(1 - w_i)

        This means:
        - A single strong signal (w=0.6) gives P≈0.6.
        - Two moderate signals (w=0.35 each) give P≈0.58.
        - Many weak signals accumulate to approach 1 but never exceed it.
        - Zero features gives P=0.

        To replace with an ML model, subclass ScamDetector and override _score()
        to accept the same list[_Feature] and return a float in [0, 1].
        """
        if not features:
            return 0.0

        product = 1.0
        for feat in features:
            # Clamp weight to (0, 1) defensively.
            w = max(0.0, min(1.0, feat.weight))
            product *= (1.0 - w)

        probability = 1.0 - product
        return max(0.0, min(1.0, probability))
