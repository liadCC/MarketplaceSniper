"""ListingIntelligence — DERIVED, versioned scores for a listing.

One row per (listing, model_version). The current row has is_current=True. Versioning
lets us A/B valuation/scam models and answer "why did this score change" without
mutating the raw listing (see ARCHITECTURE §1.3).
"""
from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import TYPE_CHECKING

from sqlalchemy import (
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base

if TYPE_CHECKING:
    from app.models.listing import Listing


class ListingIntelligence(Base):
    __tablename__ = "listing_intelligence"
    __table_args__ = (
        # Fast "top current deals" without scanning history rows.
        Index(
            "ix_intel_current_score",
            "is_current",
            "deal_score",
            postgresql_where="is_current = true",
        ),
        Index("ix_intel_listing", "listing_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    listing_id: Mapped[int] = mapped_column(
        ForeignKey("listings.id", ondelete="CASCADE"), nullable=False
    )
    model_version: Mapped[str] = mapped_column(String(32), nullable=False)
    is_current: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    # Valuation
    fair_price: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    deal_score: Mapped[int] = mapped_column(Integer, default=50, nullable=False)
    estimated_savings: Mapped[Decimal] = mapped_column(
        Numeric(12, 2), default=Decimal("0"), nullable=False
    )
    discount_pct: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    confidence: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    valuation_sample_size: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    valuation_method: Mapped[str] = mapped_column(
        String(48), default="unknown", nullable=False
    )

    # Scam detection
    scam_probability: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    scam_flags: Mapped[list] = mapped_column(
        JSONB, default=list, nullable=False, server_default="[]"
    )
    explanations: Mapped[dict] = mapped_column(
        JSONB, default=dict, nullable=False, server_default="{}"
    )

    scored_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    listing: Mapped["Listing"] = relationship(
        back_populates="intelligence", overlaps="intelligence"
    )

    def __repr__(self) -> str:  # pragma: no cover
        return (
            f"<ListingIntelligence listing={self.listing_id} "
            f"score={self.deal_score} scam={self.scam_probability:.2f}>"
        )
