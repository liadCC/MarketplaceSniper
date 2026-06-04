"""Application configuration using pydantic-settings."""
from __future__ import annotations

from enum import Enum
from functools import lru_cache
from typing import Any

from pydantic import AnyHttpUrl, EmailStr, Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Environment(str, Enum):
    DEVELOPMENT = "development"
    PRODUCTION = "production"
    TESTING = "testing"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # Application
    ENVIRONMENT: Environment = Environment.DEVELOPMENT
    SECRET_KEY: str = Field(min_length=32)
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 30
    REFRESH_TOKEN_EXPIRE_DAYS: int = 7
    APP_NAME: str = "Marketplace Sniper"
    APP_VERSION: str = "1.0.0"
    DEBUG: bool = False

    # Database
    DATABASE_URL: str = "postgresql+asyncpg://postgres:password@localhost:5432/marketplace_sniper"
    # Optional read replica for dashboards/analytics (falls back to primary if unset).
    DATABASE_REPLICA_URL: str | None = None

    # Redis (cache, pub/sub backplane, streams, and arq queue all share this instance
    # by default; split via separate URLs in production for isolation).
    REDIS_URL: str = "redis://localhost:6379/0"
    ARQ_REDIS_URL: str | None = None  # defaults to REDIS_URL if unset

    # --- Background plane (ADR-0001: arq for scheduling, Redis Streams for hot path) ---
    # Stream names
    STREAM_RAW_LISTINGS: str = "stream:raw_listings"
    STREAM_DEAL_EVENTS: str = "stream:deal_events"
    # Consumer groups
    GROUP_PIPELINE: str = "cg:pipeline"
    GROUP_NOTIFIER: str = "cg:notifier"
    GROUP_SSE: str = "cg:sse"
    # Pub/sub channel used to fan deal events out to SSE-connected clients on any API node.
    PUBSUB_DEAL_CHANNEL: str = "pubsub:deals"
    STREAM_MAX_LEN: int = 100_000  # approximate cap (XADD MAXLEN ~) to bound memory

    # Secrets at rest: Fernet key for encrypting user notification credentials.
    # Generate with: python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
    ENCRYPTION_KEY: str | None = None

    # Discord
    DISCORD_WEBHOOK_URL: str | None = None

    # Telegram
    TELEGRAM_BOT_TOKEN: str | None = None
    TELEGRAM_CHAT_ID: str | None = None

    # SMTP Email
    SMTP_HOST: str = "smtp.gmail.com"
    SMTP_PORT: int = 587
    SMTP_USER: str | None = None
    SMTP_PASSWORD: str | None = None
    SMTP_FROM: str = "noreply@marketplacesniper.com"
    SMTP_TLS: bool = True

    # OpenAI
    OPENAI_API_KEY: str | None = None
    OPENAI_MODEL: str = "gpt-4o-mini"

    # Scraping
    SCRAPING_INTERVAL_SECONDS: int = 300  # default canonical-query cadence
    SCRAPING_INTERVAL_MIN: int = 60  # adaptive scheduler floor
    SCRAPING_INTERVAL_MAX: int = 3600  # adaptive scheduler ceiling
    MAX_CONCURRENT_SCRAPERS: int = 5
    PROXY_URL: str | None = None
    PROXY_POOL: str | None = None  # comma-separated proxy URLs for rotation
    SCRAPER_TIMEOUT_SECONDS: int = 30
    SCRAPER_RPM: int = 20  # requests per minute per marketplace
    SCRAPER_MAX_RETRIES: int = 3
    # Circuit breaker: trip after N consecutive failures, stay open this many seconds.
    CIRCUIT_BREAKER_THRESHOLD: int = 5
    CIRCUIT_BREAKER_RESET_SECONDS: int = 300

    # eBay API (eBay-first: official Browse API, low ban risk). Falls back to HTML
    # scraping when credentials are absent.
    EBAY_APP_ID: str | None = None
    EBAY_CERT_ID: str | None = None
    EBAY_MARKETPLACE_ID: str = "EBAY_US"

    # --- Deal / scam thresholds ---
    # A listing is "alert-worthy" at/above this deal score unless a search overrides it.
    DEFAULT_DEAL_SCORE_THRESHOLD: int = 70
    HIGH_VALUE_DEAL_SCORE: int = 85  # routed to instant/high-priority notification path
    DEFAULT_SCAM_MAX_THRESHOLD: float = 0.5  # suppress alerts above this scam probability

    # Per-user quotas (cost control; scraping is a per-user externality).
    MAX_SEARCHES_FREE_TIER: int = 5
    MAX_SEARCHES_PRO_TIER: int = 100

    # CORS
    ALLOWED_ORIGINS: str = "http://localhost:3000,http://localhost:5173"

    @field_validator("ALLOWED_ORIGINS", mode="before")
    @classmethod
    def parse_allowed_origins(cls, v: Any) -> Any:
        return v

    @property
    def allowed_origins_list(self) -> list[str]:
        return [origin.strip() for origin in self.ALLOWED_ORIGINS.split(",")]

    @property
    def is_production(self) -> bool:
        return self.ENVIRONMENT == Environment.PRODUCTION

    @property
    def is_testing(self) -> bool:
        return self.ENVIRONMENT == Environment.TESTING

    @property
    def arq_redis_url(self) -> str:
        return self.ARQ_REDIS_URL or self.REDIS_URL

    @property
    def read_db_url(self) -> str:
        """Read-replica URL for analytics/dashboards, falling back to the primary."""
        return self.DATABASE_REPLICA_URL or self.DATABASE_URL

    @property
    def proxy_pool_list(self) -> list[str]:
        if not self.PROXY_POOL:
            return [self.PROXY_URL] if self.PROXY_URL else []
        return [p.strip() for p in self.PROXY_POOL.split(",") if p.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
