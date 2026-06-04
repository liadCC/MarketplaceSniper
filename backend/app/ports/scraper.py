"""Scraper port — the contract every marketplace adapter implements."""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field

from app.domain.dto import RawListing, SearchQuery
from app.domain.enums import Marketplace


@dataclass(slots=True)
class ScraperConfig:
    """Per-adapter runtime configuration."""

    requests_per_minute: int = 20
    timeout_seconds: int = 30
    max_retries: int = 3
    # Circuit breaker
    breaker_threshold: int = 5
    breaker_reset_seconds: int = 300
    proxy_pool: list[str] = field(default_factory=list)
    user_agents: list[str] = field(default_factory=list)


@dataclass(slots=True)
class ScrapeResult:
    """Outcome of a single scrape run, including health signal for the scheduler."""

    marketplace: Marketplace
    listings: list[RawListing]
    success: bool
    error: str | None = None
    blocked: bool = False  # detection/ban/CAPTCHA signal — trips the circuit breaker
    duration_ms: int = 0


class Scraper(ABC):
    """Abstract marketplace adapter.

    Concrete adapters (eBay, Facebook, ...) implement ``search`` and
    ``get_listing_detail``. Cross-cutting concerns (rate limiting, retries,
    circuit breaking, proxy/UA rotation) live in ``BaseScraper`` so adapters
    stay focused on marketplace-specific parsing.
    """

    marketplace: Marketplace

    @abstractmethod
    async def search(self, query: SearchQuery) -> ScrapeResult:
        """Search the marketplace and return normalized raw listings."""
        raise NotImplementedError

    @abstractmethod
    async def get_listing_detail(self, url: str) -> RawListing | None:
        """Fetch full detail for a single listing (optional enrichment step)."""
        raise NotImplementedError

    async def healthcheck(self) -> bool:
        """Lightweight check that the adapter can reach the marketplace."""
        return True

    async def aclose(self) -> None:
        """Release any held resources (HTTP clients, browser contexts)."""
        return None
