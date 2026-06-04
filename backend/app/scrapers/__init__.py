"""Scraper fleet — marketplace adapters for Marketplace Sniper.

Public API:
    registry      — MarketplaceRegistry singleton (all adapters pre-registered)
    build_scraper — convenience factory: build_scraper(Marketplace.EBAY)

Adapter classes are also exported for direct use in tests.
"""
from __future__ import annotations

from app.scrapers.circuit_breaker import CircuitBreaker, BreakerState
from app.scrapers.proxy import StaticProxyProvider, RedisProxyProvider
from app.scrapers.base import BaseScraper, _AdapterUnavailableError, _BlockedError
from app.scrapers.sandbox import SandboxScraper
from app.scrapers.ebay import EbayScraper
from app.scrapers.facebook import FacebookMarketplaceScraper
from app.scrapers.mercari import MercariScraper
from app.scrapers.yahoo_auctions import YahooAuctionsScraper
from app.scrapers.yad2 import Yad2Scraper
from app.scrapers.registry import registry, build_scraper, MarketplaceRegistry

__all__ = [
    # Registry
    "registry",
    "build_scraper",
    "MarketplaceRegistry",
    # Infrastructure
    "CircuitBreaker",
    "BreakerState",
    "StaticProxyProvider",
    "RedisProxyProvider",
    "BaseScraper",
    "_AdapterUnavailableError",
    "_BlockedError",
    # Adapters
    "SandboxScraper",
    "EbayScraper",
    "FacebookMarketplaceScraper",
    "MercariScraper",
    "YahooAuctionsScraper",
    "Yad2Scraper",
]
