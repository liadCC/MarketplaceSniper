"""eBay scraper adapter — eBay-first per architecture decision.

Strategy:
  1. If EBAY_APP_ID + EBAY_CERT_ID are set → use the official eBay Browse API
     (OAuth client-credentials, low ban risk).
  2. Otherwise → fall back to scraping the public eBay search HTML with
     BeautifulSoup (best-effort; eBay's HTML structure can change).

eBay Condition Map covers the standard eBay condition strings.
"""
from __future__ import annotations

import hashlib
import re
import time
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from typing import Any
from urllib.parse import quote_plus

import httpx
from bs4 import BeautifulSoup, Tag

from app.core.config import settings
from app.core.logging import get_logger
from app.core.redis import get_redis
from app.domain.dto import RawListing, SearchQuery, SellerInfo
from app.domain.enums import Condition, Marketplace
from app.ports.proxy import ProxyProvider
from app.ports.scraper import ScraperConfig
from app.scrapers.base import BaseScraper, _BlockedError

logger = get_logger(__name__)

# ---------------------------------------------------------------------------
# eBay → Condition enum mapping
# ---------------------------------------------------------------------------
CONDITION_MAP: dict[str, Condition] = {
    # New variants
    "new": Condition.NEW,
    "new with tags": Condition.NEW,
    "new with box": Condition.NEW,
    "new without tags": Condition.LIKE_NEW,
    "new other": Condition.LIKE_NEW,
    # Pre-owned / used
    "certified refurbished": Condition.LIKE_NEW,
    "excellent - refurbished": Condition.EXCELLENT,
    "very good - refurbished": Condition.GOOD,
    "good - refurbished": Condition.GOOD,
    "seller refurbished": Condition.GOOD,
    "like new": Condition.LIKE_NEW,
    "very good": Condition.EXCELLENT,
    "good": Condition.GOOD,
    "acceptable": Condition.FAIR,
    "used": Condition.GOOD,
    "pre-owned": Condition.GOOD,
    "open box": Condition.LIKE_NEW,
    "parts only": Condition.FOR_PARTS,
    "for parts or not working": Condition.FOR_PARTS,
    "not working": Condition.FOR_PARTS,
}

def _map_condition(raw: str | None) -> Condition:
    if not raw:
        return Condition.UNKNOWN
    return CONDITION_MAP.get(raw.lower().strip(), Condition.UNKNOWN)


# ---------------------------------------------------------------------------
# eBay Browse API
# ---------------------------------------------------------------------------
_EBAY_OAUTH_URL = "https://api.ebay.com/identity/v1/oauth2/token"
_EBAY_SEARCH_URL = "https://api.ebay.com/buy/browse/v1/item_summary/search"
_TOKEN_REDIS_KEY = "ebay:oauth_token"
_TOKEN_TTL_BUFFER = 120  # seconds before expiry to refresh


async def _fetch_oauth_token(app_id: str, cert_id: str) -> dict[str, Any]:
    """Fetch eBay OAuth client-credentials token."""
    import base64
    credentials = base64.b64encode(f"{app_id}:{cert_id}".encode()).decode()
    async with httpx.AsyncClient(timeout=15.0) as client:
        response = await client.post(
            _EBAY_OAUTH_URL,
            headers={
                "Authorization": f"Basic {credentials}",
                "Content-Type": "application/x-www-form-urlencoded",
            },
            data={
                "grant_type": "client_credentials",
                "scope": "https://api.ebay.com/oauth/api_scope",
            },
        )
        response.raise_for_status()
        return response.json()


async def _get_cached_token(app_id: str, cert_id: str) -> str:
    """Return a valid eBay Bearer token, fetching/refreshing via Redis cache."""
    redis = get_redis()
    cached = await redis.get(_TOKEN_REDIS_KEY)
    if cached:
        return cached

    data = await _fetch_oauth_token(app_id, cert_id)
    token = data["access_token"]
    expires_in = int(data.get("expires_in", 7200))
    ttl = max(60, expires_in - _TOKEN_TTL_BUFFER)
    await redis.setex(_TOKEN_REDIS_KEY, ttl, token)
    logger.info("ebay.oauth_token_refreshed", ttl_s=ttl)
    return token


# ---------------------------------------------------------------------------
# HTML scraping selectors (best-effort — eBay HTML can change)
# ---------------------------------------------------------------------------
_EBAY_SEARCH_HTML_URL = "https://www.ebay.com/sch/i.html"
_ITEM_SELECTOR = "li.s-item"
_TITLE_SELECTOR = ".s-item__title"
_PRICE_SELECTOR = ".s-item__price"
_LINK_SELECTOR = "a.s-item__link"
_IMAGE_SELECTOR = "img.s-item__image-img"
_CONDITION_SELECTOR = ".SECONDARY_INFO"
_LOCATION_SELECTOR = ".s-item__location"
_SELLER_SELECTOR = ".s-item__seller-info-text"


def _parse_price(raw: str) -> Decimal | None:
    """Extract first numeric price from a string like '$1,234.56'."""
    cleaned = re.sub(r"[^\d.]", "", raw.replace(",", ""))
    try:
        return Decimal(cleaned)
    except InvalidOperation:
        return None


def _extract_external_id(url: str) -> str:
    """Extract eBay item ID from URL."""
    match = re.search(r"/itm/(?:[^/]+/)?(\d+)", url)
    if match:
        return match.group(1)
    return hashlib.md5(url.encode()).hexdigest()[:16]


class EbayScraper(BaseScraper):
    """eBay marketplace adapter.

    Uses the official Browse API when credentials are configured;
    falls back to HTML scraping otherwise.
    """

    marketplace = Marketplace.EBAY

    def __init__(
        self,
        config: ScraperConfig,
        proxy_provider: ProxyProvider | None = None,
    ) -> None:
        super().__init__(config, proxy_provider)
        self._use_api = bool(settings.EBAY_APP_ID and settings.EBAY_CERT_ID)
        if self._use_api:
            logger.info("ebay.mode", mode="browse_api")
        else:
            logger.info("ebay.mode", mode="html_scrape")

    # ------------------------------------------------------------------
    # BaseScraper implementation
    # ------------------------------------------------------------------

    async def _search_impl(self, query: SearchQuery) -> list[RawListing]:
        if self._use_api:
            return await self._search_api(query)
        return await self._search_html(query)

    # ------------------------------------------------------------------
    # Browse API path
    # ------------------------------------------------------------------

    async def _search_api(self, query: SearchQuery) -> list[RawListing]:
        token = await _get_cached_token(
            settings.EBAY_APP_ID,  # type: ignore[arg-type]
            settings.EBAY_CERT_ID,  # type: ignore[arg-type]
        )

        params: dict[str, Any] = {
            "q": query.keywords,
            "limit": min(query.limit, 200),
        }

        # Price filter
        filters: list[str] = []
        if query.min_price is not None:
            filters.append(f"price:[{query.min_price}..]")
        if query.max_price is not None:
            filters.append(f"price:[..{query.max_price}]")
        if filters:
            params["filter"] = ",".join(filters)

        # Condition filter
        if query.condition is not None:
            cond_id = _condition_to_ebay_id(query.condition)
            if cond_id:
                params.setdefault("filter", "")
                sep = "," if params["filter"] else ""
                params["filter"] = params["filter"] + sep + f"conditions:{{{cond_id}}}"

        headers = {
            "Authorization": f"Bearer {token}",
            "X-EBAY-C-MARKETPLACE-ID": settings.EBAY_MARKETPLACE_ID,
            "Content-Type": "application/json",
        }

        response = await self._proxied_get(
            _EBAY_SEARCH_URL,
            headers=headers,
            params=params,
        )
        if response.status_code != 200:
            raise Exception(f"eBay API error {response.status_code}: {response.text[:200]}")

        data = response.json()
        items = data.get("itemSummaries", [])
        return [_api_item_to_listing(item, query) for item in items]

    # ------------------------------------------------------------------
    # HTML scraping fallback
    # ------------------------------------------------------------------

    async def _search_html(self, query: SearchQuery) -> list[RawListing]:
        params: dict[str, Any] = {
            "_nkw": query.keywords,
            "_sacat": "0",
        }
        if query.min_price is not None:
            params["_udlo"] = str(query.min_price)
        if query.max_price is not None:
            params["_udhi"] = str(query.max_price)

        response = await self._proxied_get(
            _EBAY_SEARCH_HTML_URL,
            params=params,
        )
        return _parse_search_html(response.text, query)

    # ------------------------------------------------------------------
    # Detail page
    # ------------------------------------------------------------------

    async def get_listing_detail(self, url: str) -> RawListing | None:
        try:
            response = await self._proxied_get(url)
            return _parse_detail_html(response.text, url)
        except Exception as exc:
            logger.warning("ebay.detail_error", url=url, error=str(exc))
            return None


# ---------------------------------------------------------------------------
# API → RawListing mapper
# ---------------------------------------------------------------------------

def _api_item_to_listing(item: dict[str, Any], query: SearchQuery) -> RawListing:
    price_info = item.get("price", {})
    price_raw = price_info.get("value", "0")
    currency = price_info.get("currency", "USD")
    try:
        price = Decimal(str(price_raw))
    except InvalidOperation:
        price = Decimal("0")

    condition_raw: str | None = None
    conditions = item.get("conditions", [])
    if conditions:
        condition_raw = conditions[0].get("conditionDisplayName")

    images: list[str] = []
    thumbnail = item.get("thumbnailImages") or item.get("image")
    if isinstance(thumbnail, list):
        images = [img.get("imageUrl", "") for img in thumbnail if img.get("imageUrl")]
    elif isinstance(thumbnail, dict):
        img_url = thumbnail.get("imageUrl", "")
        if img_url:
            images = [img_url]

    seller_info = item.get("seller", {})
    seller = SellerInfo(
        external_id=seller_info.get("username"),
        name=seller_info.get("username"),
        rating=float(seller_info.get("feedbackScore", 0)) or None,
        review_count=int(seller_info.get("feedbackCount", 0)) or None,
        is_verified=seller_info.get("sellerAccountType") == "BUSINESS",
    )

    item_url = item.get("itemWebUrl", "")
    external_id = item.get("itemId", _extract_external_id(item_url))

    listed_at: datetime | None = None
    item_end = item.get("itemEndDate")
    if item_end:
        try:
            listed_at = datetime.fromisoformat(item_end.replace("Z", "+00:00"))
        except (ValueError, AttributeError):
            pass

    return RawListing(
        marketplace=Marketplace.EBAY,
        external_id=str(external_id),
        title=item.get("title", ""),
        description=None,
        price=price,
        currency=currency,
        original_price=None,
        condition_raw=condition_raw,
        condition=_map_condition(condition_raw),
        url=item_url,
        images=images,
        seller=seller,
        location=item.get("itemLocation", {}).get("postalCode"),
        listed_at=listed_at,
        scraped_at=datetime.now(timezone.utc),
        canonical_query_id=query.canonical_query_id,
        extra={
            "buyingOptions": item.get("buyingOptions", []),
            "shippingOptions": item.get("shippingOptions", []),
        },
    )


# ---------------------------------------------------------------------------
# HTML parsers (best-effort)
# ---------------------------------------------------------------------------

def _parse_search_html(html: str, query: SearchQuery) -> list[RawListing]:
    soup = BeautifulSoup(html, "lxml")
    items = soup.select(_ITEM_SELECTOR)
    listings: list[RawListing] = []

    for card in items:
        try:
            listing = _parse_card(card, query)
            if listing is not None:
                listings.append(listing)
        except Exception as exc:
            logger.debug("ebay.parse_card_error", error=str(exc))
            continue

    return listings


def _parse_card(card: Tag, query: SearchQuery) -> RawListing | None:
    link_tag = card.select_one(_LINK_SELECTOR)
    if not link_tag:
        return None
    url = str(link_tag.get("href", ""))
    if not url or "ebay.com" not in url:
        return None

    title_tag = card.select_one(_TITLE_SELECTOR)
    if not title_tag:
        return None
    title = title_tag.get_text(strip=True)
    # eBay HTML often has "Shop on eBay" as first item — skip it
    if "shop on ebay" in title.lower():
        return None

    price_tag = card.select_one(_PRICE_SELECTOR)
    price_raw_text = price_tag.get_text(strip=True) if price_tag else ""
    price = _parse_price(price_raw_text)
    if price is None:
        return None

    condition_tag = card.select_one(_CONDITION_SELECTOR)
    condition_raw = condition_tag.get_text(strip=True) if condition_tag else None

    img_tag = card.select_one(_IMAGE_SELECTOR)
    images: list[str] = []
    if img_tag:
        src = img_tag.get("src") or img_tag.get("data-src") or ""
        if src and src.startswith("http"):
            images = [str(src)]

    location_tag = card.select_one(_LOCATION_SELECTOR)
    location = location_tag.get_text(strip=True) if location_tag else None
    if location:
        location = re.sub(r"^from\s+", "", location, flags=re.IGNORECASE)

    external_id = _extract_external_id(url)

    return RawListing(
        marketplace=Marketplace.EBAY,
        external_id=external_id,
        title=title,
        description=None,
        price=price,
        currency="USD",
        condition_raw=condition_raw,
        condition=_map_condition(condition_raw),
        url=url,
        images=images,
        seller=SellerInfo(),
        location=location,
        listed_at=None,
        scraped_at=datetime.now(timezone.utc),
        canonical_query_id=query.canonical_query_id,
        extra={},
    )


def _parse_detail_html(html: str, url: str) -> RawListing | None:
    """Parse a single eBay item page for description and additional images."""
    soup = BeautifulSoup(html, "lxml")

    title_tag = soup.select_one("h1.x-item-title__mainTitle span")
    if not title_tag:
        title_tag = soup.select_one("h1")
    title = title_tag.get_text(strip=True) if title_tag else ""

    price_tag = soup.select_one(".x-price-primary .ux-textspans")
    price_raw = price_tag.get_text(strip=True) if price_tag else ""
    price = _parse_price(price_raw) or Decimal("0")

    # Grab all item images
    images: list[str] = []
    for img in soup.select(".ux-image-carousel-item img"):
        src = img.get("src") or img.get("data-src") or ""
        if src and "ebay" in src:
            images.append(str(src))

    # Description (often in an iframe — only grab what's inline)
    desc_tag = soup.select_one(".x-item-description")
    description = desc_tag.get_text(strip=True) if desc_tag else None

    condition_tag = soup.select_one(".x-item-condition-value .ux-textspans")
    condition_raw = condition_tag.get_text(strip=True) if condition_tag else None

    seller_tag = soup.select_one(".x-sellercard-atf__info__about-seller")
    seller_name: str | None = None
    if seller_tag:
        seller_name = seller_tag.get_text(strip=True)

    external_id = _extract_external_id(url)

    return RawListing(
        marketplace=Marketplace.EBAY,
        external_id=external_id,
        title=title,
        description=description,
        price=price,
        currency="USD",
        condition_raw=condition_raw,
        condition=_map_condition(condition_raw),
        url=url,
        images=images,
        seller=SellerInfo(name=seller_name),
        scraped_at=datetime.now(timezone.utc),
        extra={"detail_page": True},
    )


def _condition_to_ebay_id(condition: Condition) -> str | None:
    """Map our Condition enum to eBay Browse API condition filter IDs."""
    mapping = {
        Condition.NEW: "NEW",
        Condition.LIKE_NEW: "LIKE_NEW",
        Condition.EXCELLENT: "VERY_GOOD",
        Condition.GOOD: "GOOD",
        Condition.FAIR: "ACCEPTABLE",
        Condition.FOR_PARTS: "FOR_PARTS_OR_NOT_WORKING",
    }
    return mapping.get(condition)
