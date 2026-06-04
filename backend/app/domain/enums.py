"""Domain enumerations shared across models, schemas, and business logic.

Using ``str``-based enums so values serialize cleanly to JSON, persist as plain
text columns (cheap to migrate / add new marketplaces), and validate via Pydantic.
"""
from __future__ import annotations

from enum import Enum


class Marketplace(str, Enum):
    """Supported marketplaces. New adapters register here + in the scraper registry."""

    EBAY = "ebay"
    FACEBOOK = "facebook"
    MERCARI = "mercari"
    YAHOO_AUCTIONS = "yahoo_auctions"
    YAD2 = "yad2"
    # Sandbox adapter for tests / local dev (no real network calls).
    SANDBOX = "sandbox"

    @property
    def display_name(self) -> str:
        return {
            "ebay": "eBay",
            "facebook": "Facebook Marketplace",
            "mercari": "Mercari",
            "yahoo_auctions": "Yahoo Auctions",
            "yad2": "Yad2",
            "sandbox": "Sandbox",
        }[self.value]


class Condition(str, Enum):
    """Normalized item condition across marketplaces.

    Each adapter maps its native condition strings onto this canonical scale so the
    valuation engine can compare like-for-like.
    """

    NEW = "new"
    LIKE_NEW = "like_new"
    EXCELLENT = "excellent"
    GOOD = "good"
    FAIR = "fair"
    POOR = "poor"
    FOR_PARTS = "for_parts"
    UNKNOWN = "unknown"

    @property
    def value_multiplier(self) -> float:
        """Relative value vs a NEW reference price. Used by the valuation engine."""
        return {
            "new": 1.0,
            "like_new": 0.90,
            "excellent": 0.82,
            "good": 0.72,
            "fair": 0.58,
            "poor": 0.42,
            "for_parts": 0.25,
            "unknown": 0.70,
        }[self.value]


class DealTier(str, Enum):
    """Human-facing bucket derived from the numeric deal score."""

    HOT = "hot"  # 80-100
    GOOD = "good"  # 60-79
    FAIR = "fair"  # 40-59
    OVERPRICED = "overpriced"  # 0-39

    @classmethod
    def from_score(cls, score: int) -> DealTier:
        if score >= 80:
            return cls.HOT
        if score >= 60:
            return cls.GOOD
        if score >= 40:
            return cls.FAIR
        return cls.OVERPRICED


class RiskLevel(str, Enum):
    """Human-facing scam-risk bucket derived from scam probability."""

    SAFE = "safe"  # < 0.2
    CAUTION = "caution"  # 0.2 - 0.5
    HIGH_RISK = "high_risk"  # > 0.5

    @classmethod
    def from_probability(cls, p: float) -> RiskLevel:
        if p < 0.2:
            return cls.SAFE
        if p <= 0.5:
            return cls.CAUTION
        return cls.HIGH_RISK


class AlertType(str, Enum):
    DEAL = "deal"  # a matching deal was found
    HIGH_VALUE_DEAL = "high_value_deal"  # high score, expedited delivery
    PRICE_DROP = "price_drop"  # watched item dropped in price
    SCAM_WARNING = "scam_warning"  # matched item flagged as likely scam


class NotificationChannel(str, Enum):
    DISCORD = "discord"
    TELEGRAM = "telegram"
    EMAIL = "email"
    PUSH = "push"
    DESKTOP = "desktop"


class UserTier(str, Enum):
    FREE = "free"
    PRO = "pro"
    ADMIN = "admin"


class ScamFlag(str, Enum):
    """Discrete signals the scam detector can raise. Stored as a list per listing."""

    PRICE_TOO_GOOD = "price_too_good"
    SUSPICIOUS_KEYWORDS = "suspicious_keywords"
    OFFPLATFORM_PAYMENT = "offplatform_payment"
    SHIP_ONLY_NO_PICKUP = "ship_only_no_pickup"
    STOCK_PHOTO = "stock_photo"
    DUPLICATE_IMAGES = "duplicate_images"
    CROSS_SELLER_REUSE = "cross_seller_reuse"  # same media across many "sellers"
    NEW_SELLER_ACCOUNT = "new_seller_account"
    NO_SELLER_HISTORY = "no_seller_history"
    URGENCY_PRESSURE = "urgency_pressure"
    EXTERNAL_LINK = "external_link"
    GENERIC_DESCRIPTION = "generic_description"
