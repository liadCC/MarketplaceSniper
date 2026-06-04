"""CanonicalQuery — the unit of scraping (query coalescing).

Many users' SavedSearches that mean the same thing ("RTX 4090", "rtx4090") collapse
onto ONE CanonicalQuery. The scheduler/scrapers operate on these, not per-user searches,
which is the core scalability lever (see docs/ARCHITECTURE.md §1.1).
"""
from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import DateTime, Integer, String, Text
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.mixins import TimestampMixin

if TYPE_CHECKING:
    from app.models.search import SavedSearch


class CanonicalQuery(Base, TimestampMixin):
    __tablename__ = "canonical_queries"

    id: Mapped[int] = mapped_column(primary_key=True)
    # Deterministic hash of (normalized_keywords + sorted marketplaces + normalized filters).
    fingerprint: Mapped[str] = mapped_column(
        String(64), unique=True, index=True, nullable=False
    )
    normalized_keywords: Mapped[str] = mapped_column(Text, nullable=False)
    marketplaces: Mapped[list[str]] = mapped_column(ARRAY(String(32)), nullable=False)
    filters: Mapped[dict] = mapped_column(
        JSONB, default=dict, nullable=False, server_default="{}"
    )

    # Adaptive cadence: scheduler reads next_due_at; cadence widens for quiet queries.
    scrape_interval_seconds: Mapped[int] = mapped_column(
        Integer, default=300, nullable=False
    )
    last_scraped_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    next_due_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), index=True
    )

    # Denormalized counter so the scheduler can deprioritize/retire unsubscribed queries.
    subscriber_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    # Per-marketplace health (consecutive failures, last error, circuit state).
    health: Mapped[dict] = mapped_column(
        JSONB, default=dict, nullable=False, server_default="{}"
    )

    searches: Mapped[list["SavedSearch"]] = relationship(back_populates="canonical_query")

    def __repr__(self) -> str:  # pragma: no cover
        return f"<CanonicalQuery id={self.id} fp={self.fingerprint[:8]}>"
