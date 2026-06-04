"""Saved-search CRUD + manual run trigger."""
from __future__ import annotations

from datetime import UTC, datetime

from fastapi import APIRouter, HTTPException, status

from app.core.dependencies import CurrentUser, DBSession
from app.models.canonical_query import CanonicalQuery
from app.schemas.search import (
    SavedSearchCreate,
    SavedSearchRead,
    SavedSearchUpdate,
)
from app.services import search_service
from app.services.search_service import QuotaExceeded

router = APIRouter(prefix="/searches", tags=["searches"])


def _to_read(search) -> SavedSearchRead:
    """Map the ORM row to the API schema (marketplaces live on the canonical query)."""
    marketplaces = (
        search.canonical_query.marketplaces
        if search.canonical_query is not None
        else []
    )
    return SavedSearchRead(
        id=search.id,
        name=search.name,
        raw_query=search.raw_query,
        marketplaces=marketplaces,
        min_price=search.min_price,
        max_price=search.max_price,
        location=search.location,
        condition=search.condition,
        deal_score_threshold=search.deal_score_threshold,
        scam_max_threshold=search.scam_max_threshold,
        notify_channels=search.notify_channels or [],
        interval_seconds=(
            search.canonical_query.scrape_interval_seconds
            if search.canonical_query
            else 300
        ),
        is_active=search.is_active,
        canonical_query_id=search.canonical_query_id,
        created_at=search.created_at,
    )


@router.get("", response_model=list[SavedSearchRead])
async def list_searches(current_user: CurrentUser, db: DBSession) -> list[SavedSearchRead]:
    searches = await search_service.list_searches(db, current_user)
    # Eager-load canonical queries for marketplace/interval projection.
    for s in searches:
        await db.refresh(s, ["canonical_query"])
    return [_to_read(s) for s in searches]


@router.post("", response_model=SavedSearchRead, status_code=201)
async def create_search(
    data: SavedSearchCreate, current_user: CurrentUser, db: DBSession
) -> SavedSearchRead:
    try:
        search = await search_service.create_search(db, current_user, data)
    except QuotaExceeded as exc:
        raise HTTPException(
            status_code=status.HTTP_402_PAYMENT_REQUIRED, detail=str(exc)
        )
    await db.refresh(search, ["canonical_query"])
    return _to_read(search)


@router.put("/{search_id}", response_model=SavedSearchRead)
async def update_search(
    search_id: int,
    data: SavedSearchUpdate,
    current_user: CurrentUser,
    db: DBSession,
) -> SavedSearchRead:
    search = await search_service.get_search(db, current_user, search_id)
    if search is None:
        raise HTTPException(status_code=404, detail="Search not found")
    search = await search_service.update_search(db, search, data)
    await db.refresh(search, ["canonical_query"])
    return _to_read(search)


@router.delete("/{search_id}", status_code=204, response_model=None)
async def delete_search(
    search_id: int, current_user: CurrentUser, db: DBSession
) -> None:
    search = await search_service.get_search(db, current_user, search_id)
    if search is None:
        raise HTTPException(status_code=404, detail="Search not found")
    await search_service.delete_search(db, search)


@router.post("/{search_id}/run", status_code=202)
async def run_search(
    search_id: int, current_user: CurrentUser, db: DBSession
) -> dict:
    """Trigger an immediate scrape by marking the canonical query due now.

    The scheduler picks up due queries on its next tick — this avoids coupling the
    API to the queue while still giving users a 'run now' affordance.
    """
    search = await search_service.get_search(db, current_user, search_id)
    if search is None:
        raise HTTPException(status_code=404, detail="Search not found")
    if search.canonical_query_id is not None:
        cq = await db.get(CanonicalQuery, search.canonical_query_id)
        if cq is not None:
            cq.next_due_at = datetime.now(UTC)
    return {"status": "queued", "search_id": search_id}
