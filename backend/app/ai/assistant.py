"""Grounded deal assistant.

Source of truth = our own valuation/scam engines (stored in ListingIntelligence).
The LLM only *narrates*. The recommendation itself is computed deterministically, so
the advice is consistent and explainable regardless of which model (or none) is used.
"""
from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.prompts import SYSTEM_PROMPT, build_user_prompt
from app.ai.providers import OpenAIProvider, get_llm_provider
from app.core.logging import get_logger
from app.domain.enums import DealTier, RiskLevel
from app.ports.llm import ChatMessage
from app.schemas.ai import AIAnalyzeResponse, AIReasoningStep
from app.services import listing_service

logger = get_logger(__name__)


def _recommendation(deal_score: int, scam_probability: float, confidence: float) -> str:
    if scam_probability > 0.5:
        return "avoid"
    if scam_probability > 0.3:
        return "caution"
    if deal_score >= 70 and confidence >= 0.3:
        return "buy"
    if deal_score >= 55:
        return "caution"
    return "avoid" if deal_score < 40 else "caution"


def _build_context(listing, intel) -> dict:
    return {
        "title": listing.title,
        "price": str(listing.price),
        "currency": listing.currency,
        "condition": listing.condition,
        "marketplace": listing.marketplace,
        "fair_price": str(intel.fair_price) if intel and intel.fair_price else "unknown",
        "deal_score": intel.deal_score if intel else 50,
        "estimated_savings": str(intel.estimated_savings) if intel else "0",
        "confidence": round(intel.confidence, 2) if intel else 0.0,
        "valuation_method": intel.valuation_method if intel else "none",
        "scam_probability": round(intel.scam_probability, 2) if intel else 0.0,
        "scam_flags": list(intel.scam_flags) if intel and intel.scam_flags else [],
    }


def _reasoning(listing, intel, recommendation: str) -> list[AIReasoningStep]:
    steps: list[AIReasoningStep] = []
    score = intel.deal_score if intel else 50
    tier = DealTier.from_score(score)
    steps.append(
        AIReasoningStep(
            label="Price vs. fair value",
            detail=(
                f"Deal score {score}/100 ({tier.value}). "
                + (
                    f"Listed at {listing.price} {listing.currency} vs. estimated fair "
                    f"price {intel.fair_price} — about {round(intel.discount_pct*100)}% "
                    f"{'below' if intel.discount_pct >= 0 else 'above'} market."
                    if intel and intel.fair_price
                    else "No fair-price estimate yet (insufficient comparable sales)."
                )
            ),
        )
    )
    if intel:
        risk = RiskLevel.from_probability(intel.scam_probability)
        flags = ", ".join(intel.scam_flags) if intel.scam_flags else "none"
        steps.append(
            AIReasoningStep(
                label="Scam risk",
                detail=f"{risk.value} ({round(intel.scam_probability*100)}%). Signals: {flags}.",
            )
        )
        steps.append(
            AIReasoningStep(
                label="Confidence",
                detail=(
                    f"Valuation confidence {round(intel.confidence*100)}% "
                    f"(method: {intel.valuation_method}). "
                    + (
                        "Treat the estimate cautiously."
                        if intel.confidence < 0.4
                        else "Reasonable sample of comparables."
                    )
                ),
            )
        )
    steps.append(
        AIReasoningStep(label="Verdict", detail=f"Recommendation: {recommendation.upper()}.")
    )
    return steps


def _template_answer(recommendation: str, listing, intel) -> str:
    score = intel.deal_score if intel else 50
    if recommendation == "avoid" and intel and intel.scam_probability > 0.5:
        return (
            f"Avoid this one. It scores {round(intel.scam_probability*100)}% on scam risk "
            f"with flags ({', '.join(intel.scam_flags) or 'multiple signals'}). The price "
            "looking too good is itself a red flag."
        )
    if recommendation == "buy":
        return (
            f"Worth buying. At {listing.price} {listing.currency} it's a strong deal "
            f"(score {score}/100), an estimated {intel.estimated_savings} below fair value, "
            "with low scam risk."
        )
    return (
        f"Proceed with caution. Deal score is {score}/100. Verify the item and seller "
        "before committing; the value isn't clearly in your favor."
    )


async def analyze(
    db: AsyncSession, listing_id: int, question: str
) -> AIAnalyzeResponse | None:
    listing = await listing_service.get_listing(db, listing_id)
    if listing is None:
        return None
    intel = listing.intelligence

    deal_score = intel.deal_score if intel else 50
    scam_p = intel.scam_probability if intel else 0.0
    confidence = intel.confidence if intel else 0.0
    recommendation = _recommendation(deal_score, scam_p, confidence)
    reasoning = _reasoning(listing, intel, recommendation)

    context = _build_context(listing, intel)
    provider = get_llm_provider()
    answer = _template_answer(recommendation, listing, intel)
    model = "rule-based"

    # Only call out to a real LLM; NullLLM keeps the deterministic template answer.
    if isinstance(provider, OpenAIProvider) and provider.is_available:
        try:
            resp = await provider.chat(
                [
                    ChatMessage(role="system", content=SYSTEM_PROMPT),
                    ChatMessage(role="user", content=build_user_prompt(question, context)),
                ]
            )
            if resp.content.strip():
                answer = resp.content.strip()
                model = resp.model
        except Exception as exc:  # pragma: no cover - defensive
            logger.warning("assistant_llm_failed", error=str(exc))

    return AIAnalyzeResponse(
        listing_id=listing_id,
        answer=answer,
        recommendation=recommendation,
        fair_price=intel.fair_price if intel else None,
        deal_score=deal_score,
        scam_probability=scam_p,
        reasoning=reasoning,
        grounded=True,
        model=model,
    )
