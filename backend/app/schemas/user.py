"""User + notification preference schemas."""
from __future__ import annotations

from datetime import datetime

from pydantic import EmailStr, Field

from app.domain.enums import NotificationChannel, UserTier
from app.schemas.common import CamelModel


class ChannelConfig(CamelModel):
    """Per-channel enable flag. Sensitive credentials are stored encrypted server-side
    and never returned in full; only an ``is_configured`` indicator is exposed."""

    enabled: bool = False
    is_configured: bool = False


class NotificationPrefs(CamelModel):
    discord: ChannelConfig = Field(default_factory=ChannelConfig)
    telegram: ChannelConfig = Field(default_factory=ChannelConfig)
    email: ChannelConfig = Field(default_factory=ChannelConfig)
    push: ChannelConfig = Field(default_factory=ChannelConfig)
    desktop: ChannelConfig = Field(default_factory=ChannelConfig)


class NotificationPrefsUpdate(CamelModel):
    """Inbound update; raw credentials (encrypted before persistence)."""

    channel: NotificationChannel
    enabled: bool
    # Channel-specific credentials, e.g. {"webhook_url": ...} / {"chat_id":..,"bot_token":..}.
    credentials: dict | None = None


class UserRead(CamelModel):
    id: int
    email: EmailStr
    username: str
    is_active: bool
    is_verified: bool
    tier: UserTier
    created_at: datetime


class UserUpdate(CamelModel):
    username: str | None = Field(default=None, min_length=3, max_length=64)
    password: str | None = Field(default=None, min_length=8, max_length=128)
