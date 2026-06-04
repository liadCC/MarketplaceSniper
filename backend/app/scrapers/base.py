"""BaseScraper — abstract base holding ALL cross-cutting concerns.

Concrete adapters implement only ``_search_impl`` and ``get_listing_detail``.
Cross-cutting responsibilities handled here:
  - Rate limiting (per-marketplace, Redis-backed sliding window)
  - Exponential-backoff retry with blocked/captcha detection
  - User-agent rotation (fake-useragent with built-in fallback list)
  - Anti-ban jitter delays and realistic headers
  - CircuitBreaker integration (allow / record_success / record_failure)
  - Proxy acquire/report around each HTTP request
  - Shared AsyncClient lifecycle (aclose)
"""
from __future__ import annotations

import asyncio
import random
import time
from abc import abstractmethod
from typing import Any

import httpx

from app.core.logging import get_logger
from app.core.redis import RateLimiter
from app.domain.dto import RawListing, SearchQuery
from app.domain.enums import Marketplace
from app.ports.proxy import ProxyLease, ProxyProvider
from app.ports.scraper import ScraperConfig, ScrapeResult, Scraper
from app.scrapers.circuit_breaker import CircuitBreaker

logger = get_logger(__name__)

# ---------------------------------------------------------------------------
# Built-in UA fallback (used when fake-useragent is unavailable)
# ---------------------------------------------------------------------------
_FALLBACK_USER_AGENTS: list[str] = [
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/123.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.4.1 Safari/605.1.15",
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:125.0) Gecko/20100101 Firefox/125.0",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 14_4_1; rv:125.0) Gecko/20100101 Firefox/125.0",
    "Mozilla/5.0 (X11; Ubuntu; Linux x86_64; rv:125.0) Gecko/20100101 Firefox/125.0",
]

# HTTP status codes that indicate blocking / detection
_BLOCKED_STATUS_CODES: frozenset[int] = frozenset({403, 429, 503})

# Strings in response body that signal a CAPTCHA / challenge page
_CAPTCHA_MARKERS: tuple[str, ...] = (
    "captcha",
    "recaptcha",
    "cf-browser-verification",
    "challenge-form",
    "robot",
    "i am not a robot",
    "access denied",
    "security check",
)

# Exponential backoff wait times in seconds (index = attempt number, 0-based)
_BACKOFF_SECONDS: list[float] = [1.0, 2.0, 4.0, 8.0, 16.0, 32.0]


def _get_user_agent_rotator() -> Any:
    """Return a UA rotator object (fake-useragent if available)."""
    try:
        from fake_useragent import UserAgent  # type: ignore[import]
        return UserAgent()
    except Exception:
        return None


class BaseScraper(Scraper):
    """Abstract base with all cross-cutting scraper concerns.

    Subclasses must define:
      - ``marketplace: Marketplace`` class attribute
      - ``async def _search_impl(self, query: SearchQuery) -> list[RawListing]``
      - ``async def get_listing_detail(self, url: str) -> RawListing | None``
    """

    marketplace: Marketplace  # must be set by concrete subclass

    def __init__(
        self,
        config: ScraperConfig,
        proxy_provider: ProxyProvider | None = None,
    ) -> None:
        self._config = config
        self._proxy_provider = proxy_provider

        self._rate_limiter = RateLimiter(
            key=f"scraper:{self.marketplace.value}",
            limit=config.requests_per_minute,
            window_seconds=60,
        )

        self._breaker = CircuitBreaker(
            marketplace=self.marketplace.value,
            threshold=config.breaker_threshold,
            reset_seconds=config.breaker_reset_seconds,
        )

        # User-agent rotation
        self._ua_rotator = _get_user_agent_rotator()
        self._ua_pool: list[str] = (
            config.user_agents if config.user_agents else _FALLBACK_USER_AGENTS
        )

        # Shared AsyncClient — created lazily, reused, closed in aclose()
        self._client: httpx.AsyncClient | None = None
        self._log = get_logger(f"scraper.{self.marketplace.value}")

    # ------------------------------------------------------------------
    # Public interface (Scraper contract)
    # ------------------------------------------------------------------

    async def search(self, query: SearchQuery) -> ScrapeResult:
        """Run _search_impl with circuit breaker, retry, timing, and proxy management."""
        start = time.monotonic()

        if not await self._breaker.allow():
            self._log.warning("scraper.breaker_open", marketplace=self.marketplace.value)
            return ScrapeResult(
                marketplace=self.marketplace,
                listings=[],
                success=False,
                blocked=True,
                error="Circuit breaker open — marketplace temporarily blocked",
                duration_ms=0,
            )

        last_error: str | None = None
        last_blocked = False

        for attempt in range(self._config.max_retries + 1):
            if attempt > 0:
                backoff = _BACKOFF_SECONDS[min(attempt - 1, len(_BACKOFF_SECONDS) - 1)]
                jitter = random.uniform(0.1, 0.4) * backoff
                self._log.debug(
                    "scraper.retry_backoff",
                    attempt=attempt,
                    backoff_s=round(backoff + jitter, 2),
                )
                await asyncio.sleep(backoff + jitter)

            try:
                listings = await self._search_impl(query)
                await self._breaker.record_success()
                duration_ms = int((time.monotonic() - start) * 1000)
                self._log.info(
                    "scraper.search_ok",
                    marketplace=self.marketplace.value,
                    count=len(listings),
                    duration_ms=duration_ms,
                    attempt=attempt,
                )
                return ScrapeResult(
                    marketplace=self.marketplace,
                    listings=listings,
                    success=True,
                    duration_ms=duration_ms,
                )
            except _BlockedError as exc:
                last_blocked = True
                last_error = str(exc)
                await self._breaker.record_failure(blocked=True)
                self._log.warning(
                    "scraper.blocked",
                    marketplace=self.marketplace.value,
                    attempt=attempt,
                    error=last_error,
                )
                # Don't retry on block — circuit breaker is already recording
                break
            except _AdapterUnavailableError:
                # Adapter-level "not available" errors (e.g. missing browser) should
                # propagate up unchanged so subclass search() overrides can catch them.
                raise
            except Exception as exc:
                last_error = str(exc)
                last_blocked = False
                await self._breaker.record_failure(blocked=False)
                self._log.warning(
                    "scraper.error",
                    marketplace=self.marketplace.value,
                    attempt=attempt,
                    error=last_error,
                )

        duration_ms = int((time.monotonic() - start) * 1000)
        return ScrapeResult(
            marketplace=self.marketplace,
            listings=[],
            success=False,
            blocked=last_blocked,
            error=last_error,
            duration_ms=duration_ms,
        )

    @abstractmethod
    async def _search_impl(self, query: SearchQuery) -> list[RawListing]:
        """Marketplace-specific search logic. Raise _BlockedError on detection."""
        raise NotImplementedError

    @abstractmethod
    async def get_listing_detail(self, url: str) -> RawListing | None:
        raise NotImplementedError

    async def aclose(self) -> None:
        if self._client is not None:
            await self._client.aclose()
            self._client = None

    # ------------------------------------------------------------------
    # HTTP helper
    # ------------------------------------------------------------------

    def _get_client(self, proxy_url: str | None = None) -> httpx.AsyncClient:
        """Return the shared AsyncClient (or a new one if proxy changed)."""
        if self._client is None:
            self._client = self._build_client(proxy_url)
        return self._client

    def _build_client(self, proxy_url: str | None = None) -> httpx.AsyncClient:
        proxies = {"all://": proxy_url} if proxy_url else None
        return httpx.AsyncClient(
            timeout=httpx.Timeout(
                connect=10.0,
                read=float(self._config.timeout_seconds),
                write=10.0,
                pool=5.0,
            ),
            follow_redirects=True,
            proxies=proxies,  # type: ignore[arg-type]
            http2=True,
        )

    async def _http_get(
        self,
        url: str,
        *,
        headers: dict[str, str] | None = None,
        params: dict[str, Any] | None = None,
        proxy_lease: ProxyLease | None = None,
    ) -> httpx.Response:
        """Perform GET with rate limiting, UA injection, jitter, and block detection."""
        # Rate limit check
        if not await self._rate_limiter.is_allowed():
            wait_s = 60.0 / max(self._config.requests_per_minute, 1)
            self._log.debug("scraper.rate_limited", wait_s=round(wait_s, 2))
            await asyncio.sleep(wait_s)

        # Anti-ban jitter
        jitter = random.uniform(0.3, 1.5)
        await asyncio.sleep(jitter)

        merged_headers = self._build_headers(headers)
        proxy_url = proxy_lease.url if proxy_lease else None
        client = self._get_client(proxy_url)

        self._log.debug("scraper.http_get", url=url, proxy=proxy_url)
        response = await client.get(url, headers=merged_headers, params=params)

        # Block detection
        if response.status_code in _BLOCKED_STATUS_CODES:
            raise _BlockedError(
                f"HTTP {response.status_code} from {url}"
            )

        body_lower = response.text[:2000].lower()
        if any(marker in body_lower for marker in _CAPTCHA_MARKERS):
            raise _BlockedError(f"CAPTCHA/challenge detected at {url}")

        return response

    def _random_ua(self) -> str:
        if self._ua_rotator is not None:
            try:
                return str(self._ua_rotator.random)
            except Exception:
                pass
        return random.choice(self._ua_pool)

    def _build_headers(self, extra: dict[str, str] | None = None) -> dict[str, str]:
        ua = self._random_ua()
        headers = {
            "User-Agent": ua,
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8",
            "Accept-Language": "en-US,en;q=0.9",
            "Accept-Encoding": "gzip, deflate, br",
            "Connection": "keep-alive",
            "Upgrade-Insecure-Requests": "1",
            "Sec-Fetch-Dest": "document",
            "Sec-Fetch-Mode": "navigate",
            "Sec-Fetch-Site": "none",
            "Sec-Fetch-User": "?1",
            "DNT": "1",
        }
        if extra:
            headers.update(extra)
        return headers

    # ------------------------------------------------------------------
    # Proxy helper used by adapters calling _http_get
    # ------------------------------------------------------------------

    async def _acquire_proxy(self) -> ProxyLease | None:
        if self._proxy_provider is None:
            return None
        return await self._proxy_provider.acquire(self.marketplace.value)

    async def _report_proxy(
        self,
        lease: ProxyLease | None,
        *,
        success: bool,
        blocked: bool = False,
    ) -> None:
        if self._proxy_provider is None or lease is None:
            return
        await self._proxy_provider.report(
            lease.proxy_id, success=success, blocked=blocked
        )

    # ------------------------------------------------------------------
    # Convenience: GET with proxy lifecycle
    # ------------------------------------------------------------------

    async def _proxied_get(
        self,
        url: str,
        *,
        headers: dict[str, str] | None = None,
        params: dict[str, Any] | None = None,
    ) -> httpx.Response:
        """GET with proxy acquire/report lifecycle."""
        lease = await self._acquire_proxy()
        try:
            response = await self._http_get(
                url, headers=headers, params=params, proxy_lease=lease
            )
            await self._report_proxy(lease, success=True)
            return response
        except _BlockedError:
            await self._report_proxy(lease, success=False, blocked=True)
            raise
        except Exception:
            await self._report_proxy(lease, success=False, blocked=False)
            raise


class _BlockedError(Exception):
    """Raised when the target site signals detection/blocking."""


class _AdapterUnavailableError(Exception):
    """Raised when an adapter cannot operate at all (missing browser, auth, etc.).

    BaseScraper.search() lets this propagate up so subclass overrides can catch
    it and return a clean adapter-unavailable ScrapeResult without retrying.
    """
