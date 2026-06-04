"""Mercari scraper — httpx + BeautifulSoup.

Mercari's public search is at https://www.mercari.com/search/?keyword=...
Selectors are best-effort and may need updating if Mercari's frontend changes.
Mercari increasingly uses React/Next.js server rendering; selectors target the
server-rendered HTML payload.
"""
from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from typing import Any

from bs4 import BeautifulSoup, Tag

from app.core.logging import get_logger
from app.domain.dto import RawListing, SearchQuery, SellerInfo
from app.domain.enums import Condition, Marketplace
from app.ports.proxy import ProxyProvider
from app.ports.scraper import ScraperConfig
from app.scrapers.base import BaseScraper

logger = get_logger(__name__)

# ---------------------------------------------------------------------------
# Selectors (best-effort)
# ---------------------------------------------------------------------------
_SEARCH_URL = "https://www.mercari.com/search/"
_API_URL = "https://api.mercari.com/v2/entities:search"

# HTML selectors for server-rendered fallback
_ITEM_SELECTOR = '[data-testid="ItemCell"]'
_TITLE_SELECTOR = '[data-testid="ItemCell__name"]'
_PRICE_SELECTOR = '[data-testid="ItemCell__price"]'
_IMAGE_SELECTOR = "img"
_LINK_SELECTOR = "a"

# Condition mapping — Mercari uses these labels
CONDITION_MAP: dict[str, Condition] = {
    "new": Condition.NEW,
    "like new": Condition.LIKE_NEW,
    "good": Condition.GOOD,
    "fair": Condition.FAIR,
    "poor": Condition.POOR,
    "brand new, unused": Condition.NEW,
    "almost unused": Condition.LIKE_NEW,
    "some signs of use": Condition.GOOD,
    "noticeable damage": Condition.FAIR,
    "bad condition": Condition.POOR,
}


def _map_condition(raw: str | None) -> Condition:
    if not raw:
        return Condition.UNKNOWN
    return CONDITION_MAP.get(raw.lower().strip(), Condition.UNKNOWN)


def _parse_price(text: str) -> Decimal | None:
    cleaned = re.sub(r"[^\d.]", "", text.replace(",", ""))
    try:
        val = Decimal(cleaned)
        return val if val > 0 else None
    except InvalidOperation:
        return None


def _extract_external_id(url: str) -> str:
    match = re.search(r"/item/(m?\d+)", url)
    if match:
        return match.group(1)
    return hashlib.md5(url.encode()).hexdigest()[:16]


class MercariScraper(BaseScraper):
    """Mercari marketplace adapter."""

    marketplace = Marketplace.MERCARI

    def __init__(
        self,
        config: ScraperConfig,
        proxy_provider: ProxyProvider | None = None,
    ) -> None:
        super().__init__(config, proxy_provider)

    async def _search_impl(self, query: SearchQuery) -> list[RawListing]:
        # Mercari's public search page with server-rendered HTML
        params: dict[str, Any] = {
            "keyword": query.keywords,
        }
        if query.min_price is not None:
            params["price_min"] = str(int(query.min_price))
        if query.max_price is not None:
            params["price_max"] = str(int(query.max_price))

        headers = {
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Referer": "https://www.mercari.com/",
        }

        response = await self._proxied_get(
            _SEARCH_URL,
            params=params,
            headers=headers,
        )

        listings = _parse_html(response.text, query)

        # If HTML parse yielded nothing, try to extract embedded JSON (Next.js __NEXT_DATA__)
        if not listings:
            listings = _extract_nextjs_listings(response.text, query)

        logger.info(
            "mercari.search_done",
            keywords=query.keywords,
            count=len(listings),
        )
        return listings

    async def get_listing_detail(self, url: str) -> RawListing | None:
        try:
            response = await self._proxied_get(url)
            return _parse_detail(response.text, url)
        except Exception as exc:
            logger.warning("mercari.detail_error", url=url, error=str(exc))
            return None


# ---------------------------------------------------------------------------
# HTML parsing
# ---------------------------------------------------------------------------

def _parse_html(html: str, query: SearchQuery) -> list[RawListing]:
    soup = BeautifulSoup(html, "lxml")
    cards = soup.select(_ITEM_SELECTOR)
    if not cards:
        # Try generic item card patterns
        cards = soup.select('li[data-item-id], [class*="item-cell"], [class*="ItemCell"]')

    listings: list[RawListing] = []
    for card in cards[: query.limit]:
        try:
            listing = _parse_card(card, query)
            if listing:
                listings.append(listing)
        except Exception as exc:
            logger.debug("mercari.card_error", error=str(exc))
    return listings


def _parse_card(card: Tag, query: SearchQuery) -> RawListing | None:
    link = card.select_one(_LINK_SELECTOR) or card.find_parent("a")
    if not link:
        return None
    href = str(link.get("href", ""))
    if not href:
        return None
    if href.startswith("/"):
        href = f"https://www.mercari.com{href}"

    title_el = card.select_one(_TITLE_SELECTOR)
    if not title_el:
        # Fallback: use alt text of image
        img = card.select_one("img")
        title = str(img.get("alt", "")) if img else ""
    else:
        title = title_el.get_text(strip=True)
    if not title:
        return None

    price_el = card.select_one(_PRICE_SELECTOR)
    price_text = price_el.get_text(strip=True) if price_el else ""
    price = _parse_price(price_text)
    if price is None:
        return None

    img_el = card.select_one("img")
    images: list[str] = []
    if img_el:
        src = img_el.get("src") or img_el.get("data-src") or ""
        if src and str(src).startswith("http"):
            images = [str(src)]

    external_id = _extract_external_id(href)

    return RawListing(
        marketplace=Marketplace.MERCARI,
        external_id=external_id,
        title=title,
        price=price,
        currency="USD",
        condition_raw=None,
        condition=Condition.UNKNOWN,
        url=href,
        images=images,
        seller=SellerInfo(),
        scraped_at=datetime.now(timezone.utc),
        canonical_query_id=query.canonical_query_id,
        extra={},
    )


def _extract_nextjs_listings(html: str, query: SearchQuery) -> list[RawListing]:
    """Extract listings from Next.js __NEXT_DATA__ JSON blob."""
    match = re.search(r'<script id="__NEXT_DATA__"[^>]*>(.+?)</script>', html, re.DOTALL)
    if not match:
        return []
    try:
        data = json.loads(match.group(1))
    except (json.JSONDecodeError, ValueError):
        return []

    # Navigate the nested Next.js data structure
    listings: list[RawListing] = []
    items = _find_items_in_nextjs(data)
    for item in items[: query.limit]:
        try:
            listing = _nextjs_item_to_listing(item, query)
            if listing:
                listings.append(listing)
        except Exception:
            continue
    return listings


def _find_items_in_nextjs(data: Any) -> list[dict[str, Any]]:
    """Recursively find item arrays in Next.js data."""
    if isinstance(data, list):
        if data and isinstance(data[0], dict) and "id" in data[0] and "name" in data[0]:
            return data
        for item in data:
            result = _find_items_in_nextjs(item)
            if result:
                return result
    elif isinstance(data, dict):
        for key in ["items", "results", "data", "props", "pageProps", "initialData"]:
            if key in data:
                result = _find_items_in_nextjs(data[key])
                if result:
                    return result
    return []


def _nextjs_item_to_listing(item: dict[str, Any], query: SearchQuery) -> RawListing | None:
    item_id = str(item.get("id", ""))
    if not item_id:
        return None

    name = item.get("name") or item.get("title") or ""
    price_raw = item.get("price", 0)
    try:
        price = Decimal(str(price_raw))
    except InvalidOperation:
        return None

    condition_raw = item.get("itemCondition") or item.get("condition")
    thumbnails = item.get("thumbnails") or []
    images = [t.get("imageUrl", "") for t in thumbnails if t.get("imageUrl")]
    if not images and item.get("thumbnailUrl"):
        images = [item["thumbnailUrl"]]

    return RawListing(
        marketplace=Marketplace.MERCARI,
        external_id=item_id,
        title=name,
        price=price,
        currency="USD",
        condition_raw=condition_raw,
        condition=_map_condition(condition_raw),
        url=f"https://www.mercari.com/item/{item_id}/",
        images=images,
        seller=SellerInfo(),
        scraped_at=datetime.now(timezone.utc),
        canonical_query_id=query.canonical_query_id,
        extra={},
    )


def _parse_detail(html: str, url: str) -> RawListing | None:
    soup = BeautifulSoup(html, "lxml")

    title_el = soup.select_one("h1")
    title = title_el.get_text(strip=True) if title_el else ""

    price_el = soup.select_one('[data-testid="price"]') or soup.find(string=re.compile(r"\$\d"))
    price_text = price_el.get_text(strip=True) if hasattr(price_el, "get_text") else str(price_el or "")
    price = _parse_price(price_text)

    desc_el = soup.select_one('[data-testid="description"]')
    description = desc_el.get_text(strip=True) if desc_el else None

    images = [
        str(img.get("src", ""))
        for img in soup.select("img[src*='static.mercdn']")
        if img.get("src")
    ]

    if not title or price is None:
        return None

    return RawListing(
        marketplace=Marketplace.MERCARI,
        external_id=_extract_external_id(url),
        title=title,
        description=description,
        price=price,
        currency="USD",
        url=url,
        images=images,
        seller=SellerInfo(),
        scraped_at=datetime.now(timezone.utc),
        extra={"detail_page": True},
    )
