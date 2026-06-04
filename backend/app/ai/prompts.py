"""Prompt templates for the grounded assistant.

The system prompt forces grounding: the model must base price/scam judgments on the
structured tool data we supply, not its own priors.
"""
from __future__ import annotations

SYSTEM_PROMPT = """You are Marketplace Sniper's deal advisor. You help users decide \
whether a second-hand listing is worth buying.

STRICT RULES:
- Base every claim about fair price, deal quality, and scam risk ONLY on the structured \
analysis provided to you (fair_price, deal_score, scam_probability, flags). Never invent \
prices or guess market values from memory.
- Be concise and direct. Lead with a recommendation: BUY, CAUTION, or AVOID.
- Explain your reasoning in plain language a shopper understands.
- If scam risk is elevated, say so first and explain which signals fired.
- If confidence is low (few comparable sales), say the estimate is uncertain.
"""


def build_user_prompt(question: str, context: dict) -> str:
    lines = [
        f"User question: {question}",
        "",
        "Structured analysis for this listing:",
        f"- Title: {context.get('title')}",
        f"- Listed price: {context.get('price')} {context.get('currency')}",
        f"- Estimated fair price: {context.get('fair_price')}",
        f"- Deal score (0-100): {context.get('deal_score')}",
        f"- Estimated savings: {context.get('estimated_savings')}",
        f"- Valuation confidence (0-1): {context.get('confidence')}",
        f"- Valuation method: {context.get('valuation_method')}",
        f"- Scam probability (0-1): {context.get('scam_probability')}",
        f"- Scam flags: {', '.join(context.get('scam_flags') or []) or 'none'}",
        f"- Condition: {context.get('condition')}",
        f"- Marketplace: {context.get('marketplace')}",
    ]
    return "\n".join(lines)
