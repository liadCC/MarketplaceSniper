"""Aggregates all v1 routers under /api/v1."""
from __future__ import annotations

from fastapi import APIRouter

from app.api.v1 import (
    ai_assistant,
    alerts,
    analytics,
    auth,
    listings,
    searches,
    sse,
    watchlist,
)

api_router = APIRouter(prefix="/api/v1")
api_router.include_router(auth.router)
api_router.include_router(searches.router)
api_router.include_router(listings.router)
api_router.include_router(analytics.router)
api_router.include_router(alerts.router)
api_router.include_router(watchlist.router)
api_router.include_router(ai_assistant.router)
api_router.include_router(sse.router)
