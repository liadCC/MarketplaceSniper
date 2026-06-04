"""Saved-search schemas."""
from __future__ import annotations

from datetime import datetime
from decimal import Decimal

from pydantic import Field

from app.domain.enums import Condition, Marketplace, NotificationChannel
from app.schemas.common import CamelModel


class SavedSearchBase(CamelModel):
    name: str = Field(min_length=1, max_length=128)
    raw_query: str = Field(min_length=1, max_length=512)
    marketplaces: list[Marketplace] = Field(min_length=1)
    min_price: Decimal | None = None
    max_price: Decimal | None = None
    location: str | None = None
    condition: Condition | None = None
    deal_score_threshold: int = Field(default=70, ge=0, le=100)
    scam_max_threshold: float = Field(default=0.5, ge=0.0, le=1.0)
    notify_channels: list[NotificationChannel] = Field(default_factory=list)
    interval_seconds: int = Field(default=300, ge=60, le=3600)


class SavedSearchCreate(SavedSearchBase):
    pass


class SavedSearchUpdate(CamelModel):
    name: str | None = Field(default=None, min_length=1, max_length=128)
    min_price: Decimal | None = None
    max_price: Decimal | None = None
    location: str | None = None
    condition: Condition | None = None
    deal_score_threshold: int | None = Field(default=None, ge=0, le=100)
    scam_max_threshold: float | None = Field(default=None, ge=0.0, le=1.0)
    notify_channels: list[NotificationChannel] | None = None
    is_active: bool | None = None


class SavedSearchRead(SavedSearchBase):
    id: int
    is_active: bool
    canonical_query_id: int | None = None
    created_at: datetime
