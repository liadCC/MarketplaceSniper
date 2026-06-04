"""Yahoo Auctions Japan scraper — httpx + BeautifulSoup.

Targets Yahoo Auctions Japan (https://auctions.yahoo.co.jp/search/search).
Items are in Japanese; we preserve raw titles and map to English Condition enum.
Currency is JPY. Selectors are best-effort.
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
# Selectors (best-effort)
# ---------------------------------------------------------------------------
_SEARCH_URL = "https://auctions.yahoo.co.jp/search/search"

# Item card selectors
_ITEM_SELECTOR = "li.Product"
_TITLE_SELECTOR = ".Product__title a, h3.Product__title a"
_PRICE_SELECTOR = ".Product__price, .Product__priceTag"
_BID_COUNT_SELECTOR = ".Product__bid"
_IMAGE_SELECTOR = ".Product__image img"
_LINK_SELECTOR = ".Product__title a"
_SELLER_SELECTOR = ".Product__seller a"
_CONDITION_SELECTOR = ".Product__condition"
_END_TIME_SELECTOR = ".Product__time"

# Yahoo Auctions condition labels (Japanese with English equivalents)
CONDITION_MAP: dict[str, Condition] = {
    "新品": Condition.NEW,            # New
    "未使用": Condition.NEW,          # Unused
    "未使用に近い": Condition.LIKE_NEW,  # Close to unused
    "目立った傷や汚れなし": Condition.EXCELLENT,  # No noticeable scratches
    "やや傷や汚れあり": Condition.GOOD,   # Some scratches/dirt
    "傷や汚れあり": Condition.FAIR,       # Scratches/dirt present
    "全体的に状態が悪い": Condition.POOR,  # Poor overall condition
    # English equivalents sometimes appear in listings
    "new": Condition.NEW,
    "used": Condition.GOOD,
    "like new": Condition.LIKE_NEW,
}


def _map_condition(raw: str | None) -> Condition:
    if not raw:
        return Condition.UNKNOWN
    raw_stripped = raw.strip()
    return CONDITION_MAP.get(raw_stripped, CONDITION_MAP.get(raw_stripped.lower(), Condition.UNKNOWN))


def _parse_price(text: str) -> Decimal | None:
    """Parse Japanese price format (¥1,234 or 1,234円)."""
    cleaned = re.sub(r"[^\d]", "", text)
    if not cleaned:
        return None
    try:
        return Decimal(cleaned)
    except InvalidOperation:
        return None


def _extract_external_id(url: str) -> str:
    match = re.search(r"/([a-z]\d+)(?:\?|$)", url)
    if match:
        return match.group(1)
    return hashlib.md5(url.encode()).hexdigest()[:16]


class YahooAuctionsScraper(BaseScraper):
    """Yahoo Auctions Japan marketplace adapter."""

    marketplace = Marketplace.YAHOO_AUCTIONS

    def __init__(
        self,
        config: ScraperConfig,
        proxy_provider: ProxyProvider | None = None,
    ) -> None:
        super().__init__(config, proxy_provider)

    async def _search_impl(self, query: SearchQuery) -> list[RawListing]:
        params: dict[str, Any] = {
            "p": query.keywords,
            "va": query.keywords,
            "mode": "0",           # 0 = buy it now + auction
            "n": min(query.limit, 100),
            "s1": "new",           # sort by newest
            "o1": "d",             # descending
        }
        if query.min_price is not None:
            params["aucminprice"] = str(int(query.min_price))
        if query.max_price is not None:
            params["aucmaxprice"] = str(int(query.max_price))

        headers = {
            "Accept-Language": "ja,en;q=0.9",
            "Referer": "https://auctions.yahoo.co.jp/",
        }

        response = await self._proxied_get(
            _SEARCH_URL,
            params=params,
            headers=headers,
        )

        listings = _parse_html(response.text, query)
        logger.info(
            "yahoo_auctions.search_done",
            keywords=query.keywords,
            count=len(listings),
        )
        return listings

    async def get_listing_detail(self, url: str) -> RawListing | None:
        try:
            response = await self._proxied_get(url)
            return _parse_detail(response.text, url)
        except Exception as exc:
            logger.warning("yahoo_auctions.detail_error", url=url, error=str(exc))
            return None


# ---------------------------------------------------------------------------
# HTML parsers
# ---------------------------------------------------------------------------

def _parse_html(html: str, query: SearchQuery) -> list[RawListing]:
    soup = BeautifulSoup(html, "lxml")
    cards = soup.select(_ITEM_SELECTOR)

    listings: list[RawListing] = []
    for card in cards[: query.limit]:
        try:
            listing = _parse_card(card, query)
            if listing:
                listings.append(listing)
        except Exception as exc:
            logger.debug("yahoo_auctions.card_error", error=str(exc))
    return listings


def _parse_card(card: Tag, query: SearchQuery) -> RawListing | None:
    link_el = card.select_one(_LINK_SELECTOR)
    if not link_el:
        return None
    url = str(link_el.get("href", ""))
    if not url:
        return None
    if not url.startswith("http"):
        url = f"https://auctions.yahoo.co.jp{url}"

    title = link_el.get_text(strip=True)
    if not title:
        return None

    price_el = card.select_one(_PRICE_SELECTOR)
    price_text = price_el.get_text(strip=True) if price_el else ""
    price = _parse_price(price_text)
    if price is None:
        return None

    img_el = card.select_one(_IMAGE_SELECTOR)
    images: list[str] = []
    if img_el:
        src = img_el.get("src") or img_el.get("data-src") or ""
        if str(src).startswith("http"):
            images = [str(src)]

    condition_el = card.select_one(_CONDITION_SELECTOR)
    condition_raw = condition_el.get_text(strip=True) if condition_el else None

    seller_el = card.select_one(_SELLER_SELECTOR)
    seller_name = seller_el.get_text(strip=True) if seller_el else None

    external_id = _extract_external_id(url)

    return RawListing(
        marketplace=Marketplace.YAHOO_AUCTIONS,
        external_id=external_id,
        title=title,
        price=price,
        currency="JPY",
        condition_raw=condition_raw,
        condition=_map_condition(condition_raw),
        url=url,
        images=images,
        seller=SellerInfo(name=seller_name),
        scraped_at=datetime.now(timezone.utc),
        canonical_query_id=query.canonical_query_id,
        extra={},
    )


def _parse_detail(html: str, url: str) -> RawListing | None:
    soup = BeautifulSoup(html, "lxml")

    title_el = soup.select_one("h1.ProductTitle__text, h1")
    title = title_el.get_text(strip=True) if title_el else ""

    price_el = soup.select_one(".Price__value, .ProductDetail__currentPrice")
    price_text = price_el.get_text(strip=True) if price_el else ""
    price = _parse_price(price_text)

    desc_el = soup.select_one(".ProductExplanation__body, .Description__text")
    description = desc_el.get_text(strip=True) if desc_el else None

    images = [
        str(img.get("src", ""))
        for img in soup.select(".ProductImage__image img, .Carousel__img")
        if img.get("src")
    ]

    condition_el = soup.select_one(".ProductDetail__condition")
    condition_raw = condition_el.get_text(strip=True) if condition_el else None

    if not title or price is None:
        return None

    return RawListing(
        marketplace=Marketplace.YAHOO_AUCTIONS,
        external_id=_extract_external_id(url),
        title=title,
        description=description,
        price=price,
        currency="JPY",
        condition_raw=condition_raw,
        condition=_map_condition(condition_raw),
        url=url,
        images=images,
        seller=SellerInfo(),
        scraped_at=datetime.now(timezone.utc),
        extra={"detail_page": True},
    )
