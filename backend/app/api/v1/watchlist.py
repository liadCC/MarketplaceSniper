"""Watchlist CRUD."""
from __future__ import annotations

from fastapi import APIRouter, HTTPException
from sqlalchemy import select

from app.core.dependencies import CurrentUser, DBSession
from app.models.watchlist import Watchlist
from app.schemas.watchlist import WatchlistCreate, WatchlistRead

router = APIRouter(prefix="/watchlist", tags=["watchlist"])


@router.get("", response_model=list[WatchlistRead])
async def list_watchlist(current_user: CurrentUser, db: DBSession) -> list[WatchlistRead]:
    rows = await db.execute(
        select(Watchlist)
        .where(Watchlist.user_id == current_user.id)
        .order_by(Watchlist.created_at.desc())
    )
    return [WatchlistRead.model_validate(w) for w in rows.scalars().all()]


@router.post("", response_model=WatchlistRead, status_code=201)
async def add_watchlist(
    data: WatchlistCreate, current_user: CurrentUser, db: DBSession
) -> WatchlistRead:
    item = Watchlist(
        user_id=current_user.id,
        name=data.name,
        keywords=data.keywords,
        target_price=data.target_price,
    )
    db.add(item)
    await db.flush()
    return WatchlistRead.model_validate(item)


@router.delete("/{item_id}", status_code=204, response_model=None)
async def delete_watchlist(
    item_id: int, current_user: CurrentUser, db: DBSession
) -> None:
    item = await db.get(Watchlist, item_id)
    if item is None or item.user_id != current_user.id:
        raise HTTPException(status_code=404, detail="Watchlist item not found")
    await db.delete(item)
