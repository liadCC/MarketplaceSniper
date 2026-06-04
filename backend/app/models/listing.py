"""Listing — RAW scraped data (see ARCHITECTURE §1.3: raw is split from derived).

This table is append-mostly: scrapers write, the pipeline enriches references
(product_id, cluster_id) but does NOT store derived scores here. Scores live in
``listing_intelligence`` so re-scoring never rewrites these wide rows.
"""
from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import TYPE_CHECKING

from sqlalchemy import (
    Boolean,
    DateTime,
    ForeignKey,
    Index,
    Numeric,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.mixins import TimestampMixin

if TYPE_CHECKING:
    from app.models.listing_intelligence import ListingIntelligence


class Listing(Base, TimestampMixin):
    __tablename__ = "listings"
    __table_args__ = (
        # A listing is unique per (marketplace, external_id); upsert on re-scrape.
        UniqueConstraint("marketplace", "external_id", name="uq_listing_marketplace_ext"),
        Index("ix_listings_content_hash", "content_hash"),
        Index("ix_listings_image_phash", "image_phash"),
        Index("ix_listings_cluster", "cluster_id"),
        Index("ix_listings_product_active", "product_id", "is_active"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    marketplace: Mapped[str] = mapped_column(String(32), index=True, nullable=False)
    external_id: Mapped[str] = mapped_column(String(255), nullable=False)

    title: Mapped[str] = mapped_column(String(512), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    price: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    original_price: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    currency: Mapped[str] = mapped_column(String(3), default="USD", nullable=False)

    condition: Mapped[str] = mapped_column(String(32), default="unknown", nullable=False)
    condition_raw: Mapped[str | None] = mapped_column(String(128))
    location: Mapped[str | None] = mapped_column(String(255), index=True)
    url: Mapped[str] = mapped_column(Text, nullable=False)
    images: Mapped[list] = mapped_column(
        JSONB, default=list, nullable=False, server_default="[]"
    )
    seller_info: Mapped[dict] = mapped_column(
        JSONB, default=dict, nullable=False, server_default="{}"
    )

    # Resolution + dedup references (filled by the pipeline).
    product_id: Mapped[int | None] = mapped_column(
        ForeignKey("products.id", ondelete="SET NULL"), index=True
    )
    content_hash: Mapped[str | None] = mapped_column(String(64))  # text/dedup hash
    image_phash: Mapped[str | None] = mapped_column(String(64))  # perceptual hash
    cluster_id: Mapped[str | None] = mapped_column(String(64))  # scam-ring correlation

    listed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    scraped_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, index=True
    )
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False, index=True)
    extra: Mapped[dict] = mapped_column(
        JSONB, default=dict, nullable=False, server_default="{}"
    )

    intelligence: Mapped["ListingIntelligence | None"] = relationship(
        back_populates="listing",
        cascade="all, delete-orphan",
        uselist=False,
        primaryjoin=(
            "and_(Listing.id == ListingIntelligence.listing_id, "
            "ListingIntelligence.is_current == True)"
        ),
        viewonly=True,
    )

    def __repr__(self) -> str:  # pragma: no cover
        return f"<Listing id={self.id} {self.marketplace}:{self.external_id}>"
