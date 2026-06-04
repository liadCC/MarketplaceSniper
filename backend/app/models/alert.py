"""Alert — a notification sent (or queued) to a user about a matching listing."""
from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import Boolean, DateTime, ForeignKey, Index, String
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.mixins import TimestampMixin

if TYPE_CHECKING:
    from app.models.user import User


class Alert(Base, TimestampMixin):
    __tablename__ = "alerts"
    __table_args__ = (
        Index("ix_alerts_user_unread", "user_id", "is_read"),
        # Idempotency: one alert per (user, listing, search) prevents duplicate sends
        # when the same listing re-matches on subsequent scrapes.
        Index(
            "uq_alert_dedup",
            "user_id",
            "listing_id",
            "search_id",
            unique=True,
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False
    )
    listing_id: Mapped[int] = mapped_column(
        ForeignKey("listings.id", ondelete="CASCADE"), nullable=False
    )
    search_id: Mapped[int | None] = mapped_column(
        ForeignKey("saved_searches.id", ondelete="SET NULL")
    )

    alert_type: Mapped[str] = mapped_column(String(32), nullable=False)
    channels: Mapped[list] = mapped_column(
        JSONB, default=list, nullable=False, server_default="[]"
    )
    # Per-channel delivery outcome: {"discord": "sent", "email": "failed: ..."}.
    delivery_status: Mapped[dict] = mapped_column(
        JSONB, default=dict, nullable=False, server_default="{}"
    )
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    is_read: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    user: Mapped["User"] = relationship(back_populates="alerts")

    def __repr__(self) -> str:  # pragma: no cover
        return f"<Alert id={self.id} user={self.user_id} type={self.alert_type}>"
