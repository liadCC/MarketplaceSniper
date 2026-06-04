"""Canonical product entity — the target of product resolution.

Messy listing titles ("Apple iPhone15 ProMax (256gb) mint") resolve onto rows here
so the valuation engine compares like-for-like instead of averaging unrelated items.
"""
from __future__ import annotations

from sqlalchemy import Numeric, String
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.models.mixins import TimestampMixin


class Product(Base, TimestampMixin):
    __tablename__ = "products"

    id: Mapped[int] = mapped_column(primary_key=True)
    # Stable fingerprint produced by the resolver (brand+model+key attrs, normalized).
    canonical_key: Mapped[str] = mapped_column(
        String(255), unique=True, index=True, nullable=False
    )
    canonical_name: Mapped[str] = mapped_column(String(512), nullable=False)
    brand: Mapped[str | None] = mapped_column(String(128), index=True)
    category: Mapped[str | None] = mapped_column(String(128), index=True)

    # Structured attributes (storage, color, model year, etc.) used for valuation.
    attributes: Mapped[dict] = mapped_column(
        JSONB, default=dict, nullable=False, server_default="{}"
    )

    # Reference price (MSRP / cross-marketplace) for cold-start valuation.
    msrp: Mapped[float | None] = mapped_column(Numeric(12, 2))
    reference_currency: Mapped[str] = mapped_column(String(3), default="USD", nullable=False)

    def __repr__(self) -> str:  # pragma: no cover
        return f"<Product id={self.id} key={self.canonical_key!r}>"
