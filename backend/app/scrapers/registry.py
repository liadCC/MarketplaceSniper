"""Marketplace scraper registry.

Maps Marketplace enum values to concrete Scraper classes.
Auto-registers all adapters when the module is first imported.

Usage:
    from app.scrapers.registry import registry, build_scraper
    scraper = build_scraper(Marketplace.SANDBOX)
    result = await scraper.search(query)
"""
from __future__ import annotations

from typing import Type

from app.core.config import settings
from app.core.logging import get_logger
from app.domain.enums import Marketplace
from app.ports.proxy import ProxyProvider
from app.ports.scraper import Scraper, ScraperConfig

logger = get_logger(__name__)


class MarketplaceRegistry:
    """Maps Marketplace enum → Scraper class. Thread-safe for reads."""

    def __init__(self) -> None:
        self._registry: dict[Marketplace, Type[Scraper]] = {}

    def register(self, marketplace: Marketplace, cls: Type[Scraper]) -> None:
        """Register a scraper class for a marketplace."""
        self._registry[marketplace] = cls
        logger.debug("registry.registered", marketplace=marketplace.value, cls=cls.__name__)

    def get(
        self,
        marketplace: Marketplace,
        config: ScraperConfig,
        proxy_provider: ProxyProvider | None = None,
    ) -> Scraper:
        """Instantiate and return the scraper for the given marketplace."""
        cls = self._registry.get(marketplace)
        if cls is None:
            raise KeyError(
                f"No scraper registered for marketplace {marketplace!r}. "
                f"Available: {[m.value for m in self.available()]}"
            )
        return cls(config=config, proxy_provider=proxy_provider)

    def available(self) -> list[Marketplace]:
        """Return sorted list of all registered marketplaces."""
        return sorted(self._registry.keys(), key=lambda m: m.value)

    def __repr__(self) -> str:
        names = [m.value for m in self.available()]
        return f"<MarketplaceRegistry marketplaces={names}>"


# ---------------------------------------------------------------------------
# Module-level singleton
# ---------------------------------------------------------------------------
registry = MarketplaceRegistry()


def build_scraper(
    marketplace: Marketplace,
    proxy_provider: ProxyProvider | None = None,
) -> Scraper:
    """Convenience factory: reads ScraperConfig from settings and returns a scraper.

    This is the standard entry point for worker tasks and the scheduler.
    """
    config = ScraperConfig(
        requests_per_minute=settings.SCRAPER_RPM,
        timeout_seconds=settings.SCRAPER_TIMEOUT_SECONDS,
        max_retries=settings.SCRAPER_MAX_RETRIES,
        breaker_threshold=settings.CIRCUIT_BREAKER_THRESHOLD,
        breaker_reset_seconds=settings.CIRCUIT_BREAKER_RESET_SECONDS,
    )
    return registry.get(marketplace, config, proxy_provider)


# ---------------------------------------------------------------------------
# Auto-register all adapters
# ---------------------------------------------------------------------------

def _register_all() -> None:
    """Import and register every adapter. Called once at module load time."""
    from app.scrapers.sandbox import SandboxScraper
    from app.scrapers.ebay import EbayScraper
    from app.scrapers.facebook import FacebookMarketplaceScraper
    from app.scrapers.mercari import MercariScraper
    from app.scrapers.yahoo_auctions import YahooAuctionsScraper
    from app.scrapers.yad2 import Yad2Scraper

    registry.register(Marketplace.SANDBOX, SandboxScraper)
    registry.register(Marketplace.EBAY, EbayScraper)
    registry.register(Marketplace.FACEBOOK, FacebookMarketplaceScraper)
    registry.register(Marketplace.MERCARI, MercariScraper)
    registry.register(Marketplace.YAHOO_AUCTIONS, YahooAuctionsScraper)
    registry.register(Marketplace.YAD2, Yad2Scraper)

    logger.info("registry.initialized", count=len(registry.available()))


_register_all()
