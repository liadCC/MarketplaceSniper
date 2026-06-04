"""AI assistant endpoint — grounded 'should I buy this?' analysis."""
from __future__ import annotations

from fastapi import APIRouter, HTTPException

from app.ai import assistant
from app.core.dependencies import CurrentUser, DBSession
from app.schemas.ai import AIAnalyzeRequest, AIAnalyzeResponse

router = APIRouter(prefix="/ai", tags=["ai"])


@router.post("/analyze", response_model=AIAnalyzeResponse)
async def analyze(
    data: AIAnalyzeRequest, current_user: CurrentUser, db: DBSession
) -> AIAnalyzeResponse:
    result = await assistant.analyze(db, data.listing_id, data.question)
    if result is None:
        raise HTTPException(status_code=404, detail="Listing not found")
    return result
