"""Precomputed dashboard aggregates, updated as the pipeline processes listings.

A single upsert maintains a running average so dashboards never scan raw tables
(ARCHITECTURE §1.7). Keyed by (hour bucket, global user_id=NULL, marketplace).
"""
from __future__ import annotations

from datetime import datetime
from decimal import Decimal

from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.models.analytics_rollup import AnalyticsRollup

# A sentinel int for the "global/platform-wide" rollup row, since the unique
# constraint spans (bucket_time, user_id, marketplace) and NULLs don't dedupe in PG.
GLOBAL_USER = 0


async def update(
    db: AsyncSession,
    *,
    marketplace: str,
    deal_score: int,
    estimated_savings: Decimal,
    scam_probability: float,
    scraped_at: datetime,
) -> None:
    bucket = scraped_at.replace(minute=0, second=0, microsecond=0)
    is_deal = 1 if deal_score >= settings.DEFAULT_DEAL_SCORE_THRESHOLD else 0
    is_scam = 1 if scam_probability > 0.5 else 0

    stmt = pg_insert(AnalyticsRollup).values(
        bucket_time=bucket,
        user_id=GLOBAL_USER,
        marketplace=marketplace,
        deals_found=is_deal,
        avg_deal_score=float(deal_score),
        est_savings=estimated_savings,
        scam_alerts=is_scam,
        listings_processed=1,
    )
    # Incremental running average: (avg*n + score)/(n+1).
    prev = AnalyticsRollup
    stmt = stmt.on_conflict_do_update(
        constraint="uq_rollup_bucket",
        set_={
            "deals_found": prev.deals_found + is_deal,
            "scam_alerts": prev.scam_alerts + is_scam,
            "est_savings": prev.est_savings + estimated_savings,
            "avg_deal_score": (
                (prev.avg_deal_score * prev.listings_processed + deal_score)
                / (prev.listings_processed + 1)
            ),
            "listings_processed": prev.listings_processed + 1,
        },
    )
    await db.execute(stmt)
