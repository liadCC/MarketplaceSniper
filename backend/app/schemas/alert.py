"""Alert + analytics schemas."""
from __future__ import annotations

from datetime import datetime

from app.domain.enums import AlertType
from app.schemas.common import CamelModel
from app.schemas.listing import ListingRead


class AlertRead(CamelModel):
    id: int
    alert_type: AlertType
    channels: list[str]
    delivery_status: dict
    sent_at: datetime | None = None
    is_read: bool
    created_at: datetime
    listing: ListingRead | None = None
