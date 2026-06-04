"""Pydantic API schemas (camelCase on the wire, snake_case in Python)."""
from __future__ import annotations

from app.schemas.ai import AIAnalyzeRequest, AIAnalyzeResponse, AIReasoningStep
from app.schemas.alert import AlertRead
from app.schemas.analytics import (
    DashboardResponse,
    DealScoreBucket,
    MarketplaceBreakdownItem,
    PriceTrendPoint,
    PriceTrendResponse,
    StatCard,
)
from app.schemas.auth import LoginRequest, RefreshRequest, RegisterRequest, TokenPair
from app.schemas.common import CamelModel, Page
from app.schemas.listing import ListingFilter, ListingRead
from app.schemas.search import (
    SavedSearchCreate,
    SavedSearchRead,
    SavedSearchUpdate,
)
from app.schemas.user import (
    ChannelConfig,
    NotificationPrefs,
    NotificationPrefsUpdate,
    UserRead,
    UserUpdate,
)
from app.schemas.watchlist import WatchlistCreate, WatchlistRead

__all__ = [
    "CamelModel",
    "Page",
    "RegisterRequest",
    "LoginRequest",
    "RefreshRequest",
    "TokenPair",
    "UserRead",
    "UserUpdate",
    "ChannelConfig",
    "NotificationPrefs",
    "NotificationPrefsUpdate",
    "SavedSearchCreate",
    "SavedSearchUpdate",
    "SavedSearchRead",
    "ListingRead",
    "ListingFilter",
    "AlertRead",
    "StatCard",
    "DashboardResponse",
    "MarketplaceBreakdownItem",
    "DealScoreBucket",
    "PriceTrendPoint",
    "PriceTrendResponse",
    "WatchlistCreate",
    "WatchlistRead",
    "AIAnalyzeRequest",
    "AIAnalyzeResponse",
    "AIReasoningStep",
]
