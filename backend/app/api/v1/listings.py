"""Listing browse + detail endpoints."""
from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException

from app.core.dependencies import CurrentUser, DBSession
from app.schemas.common import Page
from app.schemas.listing import ListingFilter, ListingRead
from app.services import listing_service

router = APIRouter(prefix="/listings", tags=["listings"])


@router.get("", response_model=Page[ListingRead])
async def browse_listings(
    current_user: CurrentUser,
    db: DBSession,
    f: Annotated[ListingFilter, Depends()],
) -> Page[ListingRead]:
    items, total = await listing_service.browse(db, f)
    return Page[ListingRead](
        items=items,
        total=total,
        page=f.page,
        page_size=f.page_size,
        has_more=(f.page * f.page_size) < total,
    )


@router.get("/{listing_id}", response_model=ListingRead)
async def get_listing(
    listing_id: int, current_user: CurrentUser, db: DBSession
) -> ListingRead:
    listing = await listing_service.get_listing(db, listing_id)
    if listing is None:
        raise HTTPException(status_code=404, detail="Listing not found")
    return listing_service.to_read(listing)
