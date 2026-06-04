"""Watchlist schemas."""
from __future__ import annotations

from datetime import datetime
from decimal import Decimal

from pydantic import Field

from app.schemas.common import CamelModel


class WatchlistCreate(CamelModel):
    name: str = Field(min_length=1, max_length=128)
    keywords: str = Field(min_length=1, max_length=512)
    target_price: Decimal | None = None


class WatchlistRead(CamelModel):
    id: int
    name: str
    keywords: str
    product_id: int | None = None
    target_price: Decimal | None = None
    created_at: datetime
