"""Yad2 scraper — Israeli classifieds marketplace (Hebrew, ILS currency).

Yad2 (יד2) is Israel's largest secondhand marketplace.
Search URL: https://www.yad2.co.il/api/pre-load/getFeedIndex/vehicles
For general items: https://www.yad2.co.il/api/pre-load/getFeedIndex/products

Yad2 has a public API used by its own frontend. We use that where possible
to avoid HTML parsing fragility. Falls back to HTML if API changes.
Hebrew text is preserved as-is in titles and descriptions (RTL content).
"""
from __future__ import annotations

import hashlib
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
# API / URL constants
# ---------------------------------------------------------------------------
# Yad2 general products search API (JSON response)
_API_URL = "https://gw.yad2.co.il/feed-search-legacy/products"
# HTML fallback
_HTML_SEARCH_URL = "https://www.yad2.co.il/products/all"

# ---------------------------------------------------------------------------
# HTML selectors (best-effort)
# ---------------------------------------------------------------------------
_ITEM_SELECTOR = "li.feeditem, div.feeditem, [data-item-id]"
_TITLE_SELECTOR = ".feeditem-title, .title, h2"
_PRICE_SELECTOR = ".feeditem-price, .price"
_IMAGE_SELECTOR = "img.feeditem-image, img"
_LINK_SELECTOR = "a.feeditem-link, a"
_CONDITION_SELECTOR = ".feeditem-condition, .condition"

# Yad2 condition mapping (Hebrew → Condition enum)
CONDITION_MAP: dict[str, Condition] = {
    "חדש": Condition.NEW,                  # New
    "חדש - פתוח": Condition.LIKE_NEW,     # New - opened
    "משומש": Condition.GOOD,              # Used
    "בשימוש": Condition.GOOD,             # In use
    "כמו חדש": Condition.LIKE_NEW,       # Like new
    "מצב טוב": Condition.GOOD,           # Good condition
    "מצב בינוני": Condition.FAIR,         # Medium condition
    "מצב גרוע": Condition.POOR,          # Poor condition
    "לחלקים": Condition.FOR_PARTS,        # For parts
    # English labels sometimes appear
    "new": Condition.NEW,
    "used": Condition.GOOD,
    "like new": Condition.LIKE_NEW,
}


def _map_condition(raw: str | None) -> Condition:
    if not raw:
        return Condition.UNKNOWN
    raw_stripped = raw.strip()
    return CONDITION_MAP.get(raw_stripped, CONDITION_MAP.get(raw_stripped.lower(), Condition.UNKNOWN))


def _parse_ils_price(text: str) -> Decimal | None:
    """Parse ILS price formats: '₪1,234', '1234 ₪', '1,234 שח'."""
    cleaned = re.sub(r"[^\d]", "", text)
    if not cleaned:
        return None
    try:
        return Decimal(cleaned)
    except InvalidOperation:
        return None


def _external_id(item: dict[str, Any]) -> str:
    for key in ("id", "orderId", "token"):
        val = item.get(key)
        if val:
            return str(val)
    return hashlib.md5(str(item).encode()).hexdigest()[:16]


def _extract_id_from_url(url: str) -> str:
    match = re.search(r"/item/(\w+)", url)
    if match:
        return match.group(1)
    return hashlib.md5(url.encode()).hexdigest()[:16]


class Yad2Scraper(BaseScraper):
    """Yad2 (Israel) marketplace adapter. Currency: ILS. Content: Hebrew + English."""

    marketplace = Marketplace.YAD2

    def __init__(
        self,
        config: ScraperConfig,
        proxy_provider: ProxyProvider | None = None,
    ) -> None:
        super().__init__(config, proxy_provider)

    async def _search_impl(self, query: SearchQuery) -> list[RawListing]:
        # Try the JSON API first (more reliable than HTML parsing)
        try:
            listings = await self._search_api(query)
            if listings:
                return listings
        except Exception as exc:
            logger.debug("yad2.api_failed", error=str(exc), fallback="html")

        # HTML fallback
        return await self._search_html(query)

    async def _search_api(self, query: SearchQuery) -> list[RawListing]:
        params: dict[str, Any] = {
            "q": query.keywords,
            "page": 1,
            "rows": min(query.limit, 40),
        }
        if query.min_price is not None:
            params["priceMin"] = str(int(query.min_price))
        if query.max_price is not None:
            params["priceMax"] = str(int(query.max_price))

        headers = {
            "Accept": "application/json, text/plain, */*",
            "Accept-Language": "he,en;q=0.9",
            "Referer": "https://www.yad2.co.il/",
            "mobile-app": "false",
        }

        response = await self._proxied_get(
            _API_URL,
            params=params,
            headers=headers,
        )

        if response.status_code != 200:
            raise Exception(f"Yad2 API status {response.status_code}")

        try:
            data = response.json()
        except ValueError as exc:
            raise Exception(f"Yad2 API non-JSON response: {exc}") from exc

        # API response structure varies; try common keys
        items: list[dict[str, Any]] = (
            data.get("data", {}).get("feed", {}).get("feed_items", [])
            or data.get("feed_items", [])
            or data.get("items", [])
            or data.get("data", [])
        )

        listings: list[RawListing] = []
        for item in items[: query.limit]:
            try:
                listing = _api_item_to_listing(item, query)
                if listing:
                    listings.append(listing)
            except Exception as exc:
                logger.debug("yad2.item_parse_error", error=str(exc))

        logger.info("yad2.api_done", keywords=query.keywords, count=len(listings))
        return listings

    async def _search_html(self, query: SearchQuery) -> list[RawListing]:
        params: dict[str, Any] = {"q": query.keywords}
        if query.min_price is not None:
            params["priceMin"] = str(int(query.min_price))
        if query.max_price is not None:
            params["priceMax"] = str(int(query.max_price))

        headers = {
            "Accept-Language": "he,en;q=0.9",
            "Referer": "https://www.yad2.co.il/",
        }

        response = await self._proxied_get(
            _HTML_SEARCH_URL,
            params=params,
            headers=headers,
        )

        listings = _parse_html(response.text, query)
        logger.info("yad2.html_done", keywords=query.keywords, count=len(listings))
        return listings

    async def get_listing_detail(self, url: str) -> RawListing | None:
        try:
            response = await self._proxied_get(url)
            return _parse_detail_html(response.text, url)
        except Exception as exc:
            logger.warning("yad2.detail_error", url=url, error=str(exc))
            return None


# ---------------------------------------------------------------------------
# API mapper
# ---------------------------------------------------------------------------

def _api_item_to_listing(item: dict[str, Any], query: SearchQuery) -> RawListing | None:
    # Skip non-listing items (ads, banners)
    if item.get("type") in ("commercial", "banner", "promoted_search"):
        return None

    item_id = _external_id(item)
    title = item.get("title") or item.get("title_1") or ""
    if not title:
        return None

    price_raw = item.get("price") or item.get("price_only")
    try:
        price = Decimal(str(price_raw)) if price_raw is not None else None
    except InvalidOperation:
        price = None
    if price is None:
        return None

    condition_raw = item.get("handmade") or item.get("condition")
    images: list[str] = []
    if item.get("main_image"):
        images.append(str(item["main_image"]))
    for img in item.get("images", []):
        if isinstance(img, str):
            images.append(img)
        elif isinstance(img, dict):
            src = img.get("src") or img.get("url") or ""
            if src:
                images.append(str(src))

    # Seller info
    contact = item.get("contact_name") or item.get("merchant_name") or ""
    area = item.get("area_name") or item.get("area") or ""
    city = item.get("city") or item.get("city_area") or ""
    location = f"{city}, {area}".strip(", ") or None

    url = item.get("link") or f"https://www.yad2.co.il/item/{item_id}"

    return RawListing(
        marketplace=Marketplace.YAD2,
        external_id=item_id,
        title=title,
        description=item.get("info_text") or item.get("description"),
        price=price,
        currency="ILS",
        condition_raw=condition_raw,
        condition=_map_condition(condition_raw),
        url=url,
        images=images,
        seller=SellerInfo(name=contact or None),
        location=location,
        listed_at=_parse_date(item.get("date") or item.get("updated_at")),
        scraped_at=datetime.now(timezone.utc),
        canonical_query_id=query.canonical_query_id,
        extra={},
    )


def _parse_date(raw: Any) -> datetime | None:
    if not raw:
        return None
    try:
        if isinstance(raw, (int, float)):
            return datetime.fromtimestamp(raw, tz=timezone.utc)
        if isinstance(raw, str):
            return datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except (ValueError, OSError):
        pass
    return None


# ---------------------------------------------------------------------------
# HTML fallback parsers
# ---------------------------------------------------------------------------

def _parse_html(html: str, query: SearchQuery) -> list[RawListing]:
    soup = BeautifulSoup(html, "lxml")
    cards = soup.select(_ITEM_SELECTOR)
    listings: list[RawListing] = []
    for card in cards[: query.limit]:
        try:
            listing = _parse_html_card(card, query)
            if listing:
                listings.append(listing)
        except Exception as exc:
            logger.debug("yad2.html_card_error", error=str(exc))
    return listings


def _parse_html_card(card: Tag, query: SearchQuery) -> RawListing | None:
    link_el = card.select_one(_LINK_SELECTOR)
    if not link_el:
        return None
    href = str(link_el.get("href", ""))
    if not href:
        return None
    if href.startswith("/"):
        href = f"https://www.yad2.co.il{href}"

    title_el = card.select_one(_TITLE_SELECTOR)
    title = title_el.get_text(strip=True) if title_el else ""
    if not title:
        return None

    price_el = card.select_one(_PRICE_SELECTOR)
    price_text = price_el.get_text(strip=True) if price_el else ""
    price = _parse_ils_price(price_text)
    if price is None:
        return None

    img_el = card.select_one(_IMAGE_SELECTOR)
    images: list[str] = []
    if img_el:
        src = img_el.get("src") or img_el.get("data-src") or ""
        if str(src).startswith("http"):
            images = [str(src)]

    external_id = _extract_id_from_url(href)

    return RawListing(
        marketplace=Marketplace.YAD2,
        external_id=external_id,
        title=title,
        price=price,
        currency="ILS",
        condition_raw=None,
        condition=Condition.UNKNOWN,
        url=href,
        images=images,
        seller=SellerInfo(),
        scraped_at=datetime.now(timezone.utc),
        canonical_query_id=query.canonical_query_id,
        extra={},
    )


def _parse_detail_html(html: str, url: str) -> RawListing | None:
    soup = BeautifulSoup(html, "lxml")

    title_el = soup.select_one("h1.main-title, h1")
    title = title_el.get_text(strip=True) if title_el else ""

    price_el = soup.select_one(".price, .main-price")
    price_text = price_el.get_text(strip=True) if price_el else ""
    price = _parse_ils_price(price_text)

    desc_el = soup.select_one(".description, .info-text")
    description = desc_el.get_text(strip=True) if desc_el else None

    images = [
        str(img.get("src", ""))
        for img in soup.select(".gallery img, .image-slider img")
        if img.get("src") and str(img["src"]).startswith("http")
    ]

    if not title or price is None:
        return None

    return RawListing(
        marketplace=Marketplace.YAD2,
        external_id=_extract_id_from_url(url),
        title=title,
        description=description,
        price=price,
        currency="ILS",
        url=url,
        images=images,
        seller=SellerInfo(),
        scraped_at=datetime.now(timezone.utc),
        extra={"detail_page": True},
    )
