"""Facebook Marketplace scraper — highest ban risk; uses Playwright + stealth.

Wraps Playwright import so a missing browser installation raises a clear
adapter-unavailable ScrapeResult rather than crashing the worker process.

Selectors are defined as module constants so they're easy to update when
Facebook changes its DOM structure.
"""
from __future__ import annotations

import hashlib
import re
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from typing import Any

from app.core.logging import get_logger
from app.domain.dto import RawListing, SearchQuery, SellerInfo
from app.domain.enums import Condition, Marketplace
from app.ports.proxy import ProxyProvider
from app.ports.scraper import ScraperConfig, ScrapeResult
from app.scrapers.base import BaseScraper, _AdapterUnavailableError

logger = get_logger(__name__)

# ---------------------------------------------------------------------------
# Playwright availability guard
# ---------------------------------------------------------------------------
try:
    from playwright.async_api import async_playwright, Browser, BrowserContext, Page
    from playwright_stealth import stealth_async  # type: ignore[import]
    _PLAYWRIGHT_AVAILABLE = True
except ImportError:
    _PLAYWRIGHT_AVAILABLE = False
    logger.warning("facebook.playwright_unavailable", reason="playwright or playwright-stealth not installed")

# ---------------------------------------------------------------------------
# Facebook Marketplace selectors (best-effort; Facebook changes these often)
# ---------------------------------------------------------------------------
_SEARCH_URL_TEMPLATE = (
    "https://www.facebook.com/marketplace/search?"
    "query={keywords}&minPrice={min_price}&maxPrice={max_price}"
)
_SEARCH_URL_SIMPLE = "https://www.facebook.com/marketplace/search?query={keywords}"

# Card-level selectors
_LISTING_CARD_SELECTOR = '[data-testid="marketplace_search_feed_item"], div[class*="x3ct3a4"]'
_ALT_CARD_SELECTOR = 'a[href*="/marketplace/item/"]'
_TITLE_ATTR = 'aria-label'
_PRICE_SELECTOR = 'span[class*="x193iq5w"]'
_IMAGE_SELECTOR = 'img[class*="xt7dq6l"]'

# Condition mapping from Facebook's labels
CONDITION_MAP: dict[str, Condition] = {
    "new": Condition.NEW,
    "used - like new": Condition.LIKE_NEW,
    "used - good": Condition.GOOD,
    "used - fair": Condition.FAIR,
    "for parts": Condition.FOR_PARTS,
}


def _map_condition(raw: str | None) -> Condition:
    if not raw:
        return Condition.UNKNOWN
    return CONDITION_MAP.get(raw.lower().strip(), Condition.UNKNOWN)


def _parse_price(text: str) -> Decimal | None:
    cleaned = re.sub(r"[^\d.]", "", text.replace(",", ""))
    try:
        return Decimal(cleaned)
    except InvalidOperation:
        return None


def _card_external_id(url: str) -> str:
    match = re.search(r"/item/(\d+)", url)
    if match:
        return match.group(1)
    return hashlib.md5(url.encode()).hexdigest()[:16]


class FacebookMarketplaceScraper(BaseScraper):
    """Facebook Marketplace adapter using Playwright with stealth."""

    marketplace = Marketplace.FACEBOOK

    def __init__(
        self,
        config: ScraperConfig,
        proxy_provider: ProxyProvider | None = None,
    ) -> None:
        super().__init__(config, proxy_provider)
        self._playwright_ctx: Any = None  # playwright instance
        self._browser: Any = None
        self._context: Any = None

    # ------------------------------------------------------------------
    # Playwright lifecycle
    # ------------------------------------------------------------------

    async def _ensure_browser(self) -> None:
        """Start Playwright browser if not already running.

        Raises _FacebookUnavailableError if the browser cannot start
        (e.g. playwright browsers not installed), so callers can surface a
        clean adapter-unavailable ScrapeResult instead of retrying.
        """
        if not _PLAYWRIGHT_AVAILABLE:
            raise _FacebookUnavailableError("playwright or playwright-stealth not installed")
        if self._browser is not None:
            return
        try:
            self._playwright_ctx = await async_playwright().start()
            launch_kwargs: dict[str, Any] = {
                "headless": True,
                "args": [
                    "--no-sandbox",
                    "--disable-setuid-sandbox",
                    "--disable-blink-features=AutomationControlled",
                ],
            }
            self._browser = await self._playwright_ctx.chromium.launch(**launch_kwargs)
            self._context = await self._browser.new_context(
                viewport={"width": 1280, "height": 800},
                locale="en-US",
                timezone_id="America/New_York",
                user_agent=self._random_ua(),
            )
            logger.info("facebook.browser_started")
        except _FacebookUnavailableError:
            raise
        except Exception as exc:
            msg = str(exc)
            logger.error("facebook.browser_start_failed", error=msg)
            raise _FacebookUnavailableError(
                f"Could not start Playwright browser: {msg}"
            ) from exc

    async def aclose(self) -> None:
        if self._context:
            try:
                await self._context.close()
            except Exception:
                pass
        if self._browser:
            try:
                await self._browser.close()
            except Exception:
                pass
        if self._playwright_ctx:
            try:
                await self._playwright_ctx.stop()
            except Exception:
                pass
        self._context = None
        self._browser = None
        self._playwright_ctx = None
        await super().aclose()

    # ------------------------------------------------------------------
    # BaseScraper implementation
    # ------------------------------------------------------------------

    async def _search_impl(self, query: SearchQuery) -> list[RawListing]:
        # _ensure_browser raises _FacebookUnavailableError if unavailable
        await self._ensure_browser()

        url = self._build_search_url(query)
        page: Any = await self._context.new_page()
        try:
            if _PLAYWRIGHT_AVAILABLE:
                await stealth_async(page)

            logger.info("facebook.navigating", url=url)
            await page.goto(url, wait_until="domcontentloaded", timeout=30000)

            # Handle login wall — Facebook redirects to login if not authenticated
            current_url = page.url
            if "login" in current_url or "checkpoint" in current_url:
                raise _FacebookUnavailableError(
                    "Facebook requires login — unauthenticated scraping blocked"
                )

            # Scroll to load more listings
            await self._scroll_to_load(page, scrolls=3)

            listings = await self._parse_listings(page, query)
            logger.info("facebook.search_done", count=len(listings))
            return listings

        except _FacebookUnavailableError:
            raise
        except Exception as exc:
            logger.warning("facebook.search_error", error=str(exc))
            raise
        finally:
            await page.close()

    async def _scroll_to_load(self, page: Any, scrolls: int = 3) -> None:
        for _ in range(scrolls):
            await page.evaluate("window.scrollBy(0, window.innerHeight)")
            await page.wait_for_timeout(1500)

    async def _parse_listings(self, page: Any, query: SearchQuery) -> list[RawListing]:
        listings: list[RawListing] = []

        # Try primary selector, fall back to link-based
        cards = await page.query_selector_all(_ALT_CARD_SELECTOR)
        if not cards:
            logger.debug("facebook.no_cards_found")
            return listings

        for card in cards[: query.limit]:
            try:
                listing = await self._parse_card(card, query)
                if listing is not None:
                    listings.append(listing)
            except Exception as exc:
                logger.debug("facebook.card_parse_error", error=str(exc))
                continue

        return listings

    async def _parse_card(self, card: Any, query: SearchQuery) -> RawListing | None:
        href = await card.get_attribute("href") or ""
        if not href:
            return None

        # Normalize URL
        if href.startswith("/"):
            href = f"https://www.facebook.com{href}"

        external_id = _card_external_id(href)

        # Title — try aria-label first, then inner text
        title = await card.get_attribute("aria-label") or ""
        if not title:
            title_el = await card.query_selector("span")
            title = (await title_el.inner_text()).strip() if title_el else ""
        if not title:
            return None

        # Price
        price_el = await card.query_selector(_PRICE_SELECTOR)
        price_text = (await price_el.inner_text()).strip() if price_el else ""
        price = _parse_price(price_text)
        if price is None:
            return None

        # Image
        img_el = await card.query_selector("img")
        images: list[str] = []
        if img_el:
            src = await img_el.get_attribute("src") or ""
            if src and src.startswith("http"):
                images = [src]

        return RawListing(
            marketplace=Marketplace.FACEBOOK,
            external_id=external_id,
            title=title,
            description=None,
            price=price,
            currency="USD",
            condition_raw=None,
            condition=Condition.UNKNOWN,
            url=href,
            images=images,
            seller=SellerInfo(),
            location=query.location,
            listed_at=None,
            scraped_at=datetime.now(timezone.utc),
            canonical_query_id=query.canonical_query_id,
            extra={},
        )

    def _build_search_url(self, query: SearchQuery) -> str:
        from urllib.parse import quote_plus
        encoded = quote_plus(query.keywords)
        url = f"https://www.facebook.com/marketplace/search?query={encoded}"
        if query.min_price is not None:
            url += f"&minPrice={query.min_price}"
        if query.max_price is not None:
            url += f"&maxPrice={query.max_price}"
        return url

    async def get_listing_detail(self, url: str) -> RawListing | None:
        try:
            await self._ensure_browser()
        except _FacebookUnavailableError:
            return None

        page = await self._context.new_page()
        try:
            await stealth_async(page)
            await page.goto(url, wait_until="domcontentloaded", timeout=30000)

            title_el = await page.query_selector("h1")
            title = (await title_el.inner_text()).strip() if title_el else ""

            price_el = await page.query_selector('[data-testid="marketplace_pdp_price"]')
            price_text = (await price_el.inner_text()).strip() if price_el else ""
            price = _parse_price(price_text)

            desc_el = await page.query_selector('[data-testid="marketplace_pdp_description"]')
            description = (await desc_el.inner_text()).strip() if desc_el else None

            if not title or price is None:
                return None

            return RawListing(
                marketplace=Marketplace.FACEBOOK,
                external_id=_card_external_id(url),
                title=title,
                description=description,
                price=price,
                currency="USD",
                url=url,
                scraped_at=datetime.now(timezone.utc),
                extra={"detail_page": True},
            )
        except Exception as exc:
            logger.warning("facebook.detail_error", url=url, error=str(exc))
            return None
        finally:
            await page.close()

    # ------------------------------------------------------------------
    # Override search() to emit adapter-unavailable on non-Playwright errors
    # ------------------------------------------------------------------
    async def search(self, query: SearchQuery) -> ScrapeResult:
        try:
            return await super().search(query)
        except _AdapterUnavailableError as exc:
            logger.warning("facebook.unavailable", error=str(exc))
            return ScrapeResult(
                marketplace=self.marketplace,
                listings=[],
                success=False,
                blocked=False,
                error=str(exc),
            )


class _FacebookUnavailableError(_AdapterUnavailableError):
    """Raised when the Facebook adapter cannot operate (no browser, login wall, etc.)."""
