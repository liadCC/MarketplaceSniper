"""Dashboard + price-trend analytics endpoints."""
from __future__ import annotations

from sqlalchemy import func, select

from fastapi import APIRouter

from app.core.dependencies import CurrentUser, DBSession
from app.models.search import SavedSearch
from app.schemas.analytics import PriceTrendResponse
from app.schemas.analytics import DashboardResponse
from app.services import analytics_service, listing_service

router = APIRouter(prefix="/analytics", tags=["analytics"])


@router.get("/dashboard", response_model=DashboardResponse)
async def get_dashboard(current_user: CurrentUser, db: DBSession) -> DashboardResponse:
    data = await listing_service.dashboard(db)
    # Fill the user-scoped active-search count.
    active = await db.scalar(
        select(func.count())
        .select_from(SavedSearch)
        .where(SavedSearch.user_id == current_user.id, SavedSearch.is_active.is_(True))
    )
    data.stats.active_searches = active or 0
    return data


@router.get("/price-trends/{query}", response_model=PriceTrendResponse)
async def get_price_trends(
    query: str, current_user: CurrentUser, db: DBSession, days: int = 90
) -> PriceTrendResponse:
    return await analytics_service.price_trends(db, query, days=days)
