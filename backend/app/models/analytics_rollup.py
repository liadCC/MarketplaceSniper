"""AnalyticsRollup — precomputed dashboard aggregates.

The pipeline updates these buckets as deals are processed so dashboards never scan
raw ``listings`` / ``listing_intelligence`` on the write-primary (see ARCHITECTURE §1.7).
A NULL user_id row holds platform-wide aggregates.
"""
from __future__ import annotations

from datetime import datetime
from decimal import Decimal

from sqlalchemy import DateTime, Float, Integer, Numeric, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class AnalyticsRollup(Base):
    __tablename__ = "analytics_rollup"
    __table_args__ = (
        UniqueConstraint(
            "bucket_time", "user_id", "marketplace", name="uq_rollup_bucket"
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    bucket_time: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), index=True, nullable=False
    )  # truncated to the hour
    user_id: Mapped[int | None] = mapped_column(Integer, index=True)  # NULL = global
    marketplace: Mapped[str] = mapped_column(String(32), nullable=False)

    deals_found: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    avg_deal_score: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    est_savings: Mapped[Decimal] = mapped_column(
        Numeric(14, 2), default=Decimal("0"), nullable=False
    )
    scam_alerts: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    listings_processed: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    def __repr__(self) -> str:  # pragma: no cover
        return f"<AnalyticsRollup {self.bucket_time} u={self.user_id} {self.marketplace}>"
