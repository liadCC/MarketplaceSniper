"""Helpers to render a DealEvent into channel-specific content.

Each function is pure (no I/O) so it can be tested without mocking.
"""
from __future__ import annotations

from decimal import Decimal, ROUND_HALF_UP

from app.domain.dto import DealEvent
from app.domain.enums import DealTier, RiskLevel


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

def _tier_emoji(tier: DealTier) -> str:
    return {
        DealTier.HOT: "🔥",
        DealTier.GOOD: "✅",
        DealTier.FAIR: "🟡",
        DealTier.OVERPRICED: "🔴",
    }[tier]


def _tier_label(tier: DealTier) -> str:
    return {
        DealTier.HOT: "Hot Deal",
        DealTier.GOOD: "Good Deal",
        DealTier.FAIR: "Fair Price",
        DealTier.OVERPRICED: "Overpriced",
    }[tier]


def _risk_emoji(risk: RiskLevel) -> str:
    return {
        RiskLevel.SAFE: "🛡️",
        RiskLevel.CAUTION: "⚠️",
        RiskLevel.HIGH_RISK: "🚨",
    }[risk]


def _risk_label(risk: RiskLevel) -> str:
    return {
        RiskLevel.SAFE: "Safe",
        RiskLevel.CAUTION: "Caution",
        RiskLevel.HIGH_RISK: "High Risk",
    }[risk]


def _discount_pct(event: DealEvent) -> float:
    """Percentage discount vs fair price, or 0 if fair_price is None/zero."""
    if not event.fair_price or event.fair_price == Decimal("0"):
        return 0.0
    return float((event.fair_price - event.price) / event.fair_price * 100)


def _fmt_money(amount: Decimal | None, currency: str) -> str:
    if amount is None:
        return "N/A"
    rounded = amount.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    return f"{currency} {rounded:,.2f}"


def _resolve_tiers(event: DealEvent) -> tuple[DealTier, RiskLevel]:
    return (
        DealTier.from_score(event.deal_score),
        RiskLevel.from_probability(event.scam_probability),
    )


# ---------------------------------------------------------------------------
# Public formatters
# ---------------------------------------------------------------------------

def format_title(event: DealEvent) -> str:
    """Short one-line title with tier emoji.  Suitable for push notification titles."""
    tier, _ = _resolve_tiers(event)
    emoji = _tier_emoji(tier)
    label = _tier_label(tier)
    return f"{emoji} {label}: {event.title}"


def format_plaintext(event: DealEvent) -> str:
    """Plain-text multi-line representation.  Suitable for SMS / fallback."""
    tier, risk = _resolve_tiers(event)
    disc = _discount_pct(event)
    lines = [
        format_title(event),
        f"Price:       {_fmt_money(event.price, event.currency)}",
        f"Fair Price:  {_fmt_money(event.fair_price, event.currency)}",
        f"Savings:     {_fmt_money(event.estimated_savings, event.currency)} ({disc:.1f}% off)",
        f"Deal Score:  {event.deal_score}/100",
        f"Risk:        {_risk_emoji(risk)} {_risk_label(risk)} (scam prob: {event.scam_probability:.0%})",
        f"Marketplace: {event.marketplace.display_name}",
        f"URL:         {event.url}",
    ]
    return "\n".join(lines)


def format_markdown(event: DealEvent) -> str:
    """Markdown suitable for Telegram (MarkdownV2-compatible escaping avoided —
    use with parse_mode='Markdown' which accepts basic syntax)."""
    tier, risk = _resolve_tiers(event)
    disc = _discount_pct(event)
    title_line = f"{_tier_emoji(tier)} *{_tier_label(tier)}* — {event.title}"
    lines = [
        title_line,
        "",
        f"💰 *Price:* `{_fmt_money(event.price, event.currency)}`",
        f"📊 *Fair Price:* `{_fmt_money(event.fair_price, event.currency)}`",
        f"💸 *Savings:* `{_fmt_money(event.estimated_savings, event.currency)}` _{disc:.1f}% off_",
        f"⭐ *Deal Score:* `{event.deal_score}/100`",
        f"{_risk_emoji(risk)} *Risk:* {_risk_label(risk)} _(scam prob: {event.scam_probability:.0%})_",
        f"🏪 *Marketplace:* {event.marketplace.display_name}",
        "",
        f"[View Listing]({event.url})",
    ]
    return "\n".join(lines)


def format_html(event: DealEvent) -> str:
    """Full HTML email body (inline-style safe for major clients)."""
    tier, risk = _resolve_tiers(event)
    disc = _discount_pct(event)
    tier_colour = {
        DealTier.HOT: "#e74c3c",
        DealTier.GOOD: "#27ae60",
        DealTier.FAIR: "#f39c12",
        DealTier.OVERPRICED: "#7f8c8d",
    }[tier]
    risk_colour = {
        RiskLevel.SAFE: "#27ae60",
        RiskLevel.CAUTION: "#f39c12",
        RiskLevel.HIGH_RISK: "#e74c3c",
    }[risk]

    return f"""<!DOCTYPE html>
<html lang="en">
<head><meta charset="utf-8"><title>Marketplace Sniper Alert</title></head>
<body style="font-family:Arial,sans-serif;background:#f4f4f4;margin:0;padding:20px;">
  <div style="max-width:600px;margin:0 auto;background:#fff;border-radius:8px;overflow:hidden;box-shadow:0 2px 8px rgba(0,0,0,0.1);">
    <div style="background:{tier_colour};padding:20px 24px;">
      <h1 style="color:#fff;margin:0;font-size:20px;">{_tier_emoji(tier)} {_tier_label(tier)}</h1>
    </div>
    <div style="padding:24px;">
      <h2 style="margin:0 0 16px;color:#222;font-size:18px;">{event.title}</h2>
      <table style="width:100%;border-collapse:collapse;font-size:14px;">
        <tr style="border-bottom:1px solid #eee;">
          <td style="padding:8px 4px;color:#555;width:40%;">💰 Price</td>
          <td style="padding:8px 4px;font-weight:bold;color:#222;">{_fmt_money(event.price, event.currency)}</td>
        </tr>
        <tr style="border-bottom:1px solid #eee;">
          <td style="padding:8px 4px;color:#555;">📊 Fair Price</td>
          <td style="padding:8px 4px;color:#222;">{_fmt_money(event.fair_price, event.currency)}</td>
        </tr>
        <tr style="border-bottom:1px solid #eee;">
          <td style="padding:8px 4px;color:#555;">💸 Est. Savings</td>
          <td style="padding:8px 4px;color:#27ae60;font-weight:bold;">{_fmt_money(event.estimated_savings, event.currency)} ({disc:.1f}% off)</td>
        </tr>
        <tr style="border-bottom:1px solid #eee;">
          <td style="padding:8px 4px;color:#555;">⭐ Deal Score</td>
          <td style="padding:8px 4px;font-weight:bold;color:{tier_colour};">{event.deal_score}/100</td>
        </tr>
        <tr style="border-bottom:1px solid #eee;">
          <td style="padding:8px 4px;color:#555;">{_risk_emoji(risk)} Risk Level</td>
          <td style="padding:8px 4px;font-weight:bold;color:{risk_colour};">{_risk_label(risk)} ({event.scam_probability:.0%} scam probability)</td>
        </tr>
        <tr>
          <td style="padding:8px 4px;color:#555;">🏪 Marketplace</td>
          <td style="padding:8px 4px;color:#222;">{event.marketplace.display_name}</td>
        </tr>
      </table>
      <div style="margin-top:24px;text-align:center;">
        <a href="{event.url}"
           style="display:inline-block;background:{tier_colour};color:#fff;padding:12px 28px;
                  border-radius:4px;text-decoration:none;font-weight:bold;font-size:15px;">
          View Listing &rarr;
        </a>
      </div>
    </div>
    <div style="background:#f8f8f8;padding:12px 24px;font-size:11px;color:#aaa;text-align:center;">
      Marketplace Sniper &bull; You are receiving this because you set up a deal alert.
    </div>
  </div>
</body>
</html>"""


def discord_embed(event: DealEvent) -> dict:
    """Build a Discord rich-embed dict ready for the ``embeds`` array in the webhook payload."""
    tier, risk = _resolve_tiers(event)
    disc = _discount_pct(event)
    colour_int = {
        DealTier.HOT: 0xE74C3C,
        DealTier.GOOD: 0x27AE60,
        DealTier.FAIR: 0xF39C12,
        DealTier.OVERPRICED: 0x7F8C8D,
    }[tier]

    fields = [
        {"name": "💰 Price", "value": _fmt_money(event.price, event.currency), "inline": True},
        {"name": "📊 Fair Price", "value": _fmt_money(event.fair_price, event.currency), "inline": True},
        {"name": "💸 Est. Savings", "value": f"{_fmt_money(event.estimated_savings, event.currency)} ({disc:.1f}% off)", "inline": True},
        {"name": "⭐ Deal Score", "value": f"{event.deal_score}/100", "inline": True},
        {"name": f"{_risk_emoji(risk)} Risk", "value": f"{_risk_label(risk)} ({event.scam_probability:.0%})", "inline": True},
        {"name": "🏪 Marketplace", "value": event.marketplace.display_name, "inline": True},
    ]

    embed: dict = {
        "title": f"{_tier_emoji(tier)} {_tier_label(tier)}: {event.title}",
        "url": event.url,
        "color": colour_int,
        "fields": fields,
        "footer": {"text": "Marketplace Sniper"},
        "timestamp": event.created_at.isoformat(),
    }

    if event.image:
        embed["thumbnail"] = {"url": event.image}

    return embed
