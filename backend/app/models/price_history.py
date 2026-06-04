"""PriceHistory — time-series of observed prices per canonical product.

Designed as a TimescaleDB hypertable (see alembic migration). The composite PK
includes ``recorded_at`` because hypertables partition on the time column. If
TimescaleDB is unavailable, native monthly partitioning is the fallback.
"""
from __future__ import annotations

from datetime import datetime
from decimal import Decimal

from sqlalchemy import Boolean, DateTime, ForeignKey, Index, Numeric, String, func
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class PriceHistory(Base):
    __tablename__ = "price_history"
    __table_args__ = (
        Index("ix_price_history_product_time", "product_id", "recorded_at"),
        Index("ix_price_history_marketplace", "marketplace"),
    )

    # Composite PK with the time column (hypertable requirement).
    recorded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        primary_key=True,
        server_default=func.now(),
        nullable=False,
    )
    product_id: Mapped[int] = mapped_column(
        ForeignKey("products.id", ondelete="CASCADE"), primary_key=True, nullable=False
    )
    marketplace: Mapped[str] = mapped_column(String(32), primary_key=True, nullable=False)
    condition: Mapped[str] = mapped_column(
        String(32), primary_key=True, default="unknown", nullable=False
    )

    price: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    currency: Mapped[str] = mapped_column(String(3), default="USD", nullable=False)
    # Whether this observation is a confirmed sale (stronger valuation signal) vs an ask.
    sold: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    def __repr__(self) -> str:  # pragma: no cover
        return f"<PriceHistory product={self.product_id} {self.price} @ {self.recorded_at}>"
