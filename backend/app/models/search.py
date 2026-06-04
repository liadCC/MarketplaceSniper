"""SavedSearch — a user's subscription to a CanonicalQuery."""
from __future__ import annotations

from typing import TYPE_CHECKING

from sqlalchemy import Boolean, Float, ForeignKey, Integer, Numeric, String, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.mixins import TimestampMixin

if TYPE_CHECKING:
    from app.models.canonical_query import CanonicalQuery
    from app.models.user import User


class SavedSearch(Base, TimestampMixin):
    __tablename__ = "saved_searches"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False
    )
    name: Mapped[str] = mapped_column(String(128), nullable=False)

    # The user's original, human-entered query and structured filters.
    raw_query: Mapped[str] = mapped_column(Text, nullable=False)
    filters: Mapped[dict] = mapped_column(
        JSONB, default=dict, nullable=False, server_default="{}"
    )
    min_price: Mapped[float | None] = mapped_column(Numeric(12, 2))
    max_price: Mapped[float | None] = mapped_column(Numeric(12, 2))
    location: Mapped[str | None] = mapped_column(String(255))
    condition: Mapped[str | None] = mapped_column(String(32))

    # The coalesced query this search subscribes to (many searches -> one).
    canonical_query_id: Mapped[int | None] = mapped_column(
        ForeignKey("canonical_queries.id", ondelete="SET NULL"), index=True
    )

    # Per-search alerting thresholds (override global defaults).
    deal_score_threshold: Mapped[int] = mapped_column(Integer, default=70, nullable=False)
    scam_max_threshold: Mapped[float] = mapped_column(Float, default=0.5, nullable=False)
    notify_channels: Mapped[list] = mapped_column(
        JSONB, default=list, nullable=False, server_default="[]"
    )

    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    user: Mapped["User"] = relationship(back_populates="searches")
    canonical_query: Mapped["CanonicalQuery | None"] = relationship(
        back_populates="searches"
    )

    def __repr__(self) -> str:  # pragma: no cover
        return f"<SavedSearch id={self.id} name={self.name!r} user={self.user_id}>"
