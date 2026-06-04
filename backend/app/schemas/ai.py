"""AI assistant schemas."""
from __future__ import annotations

from decimal import Decimal

from pydantic import Field

from app.schemas.common import CamelModel


class AIAnalyzeRequest(CamelModel):
    listing_id: int
    # One of the canned intents or a free-form question.
    question: str = Field(default="Should I buy this?", max_length=512)


class AIReasoningStep(CamelModel):
    label: str
    detail: str


class AIAnalyzeResponse(CamelModel):
    listing_id: int
    answer: str
    recommendation: str  # "buy" | "caution" | "avoid"
    fair_price: Decimal | None = None
    deal_score: int
    scam_probability: float
    reasoning: list[AIReasoningStep]
    grounded: bool  # True if backed by our engines (vs LLM-only fallback)
    model: str
