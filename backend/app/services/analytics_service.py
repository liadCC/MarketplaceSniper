"""Analytics queries over the price-history time series."""
from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.intelligence.search_engine import search_engine
from app.models.price_history import PriceHistory
from app.models.product import Product
from app.schemas.analytics import PriceTrendPoint, PriceTrendResponse


async def price_trends(
    db: AsyncSession, query: str, *, days: int = 90
) -> PriceTrendResponse:
    """Daily avg/min/max price for products matching ``query`` over ``days``.

    Products are matched by canonical-name token overlap; the heavy lifting (daily
    buckets) is a TimescaleDB-friendly ``date_trunc`` aggregation.
    """
    since = datetime.now(UTC) - timedelta(days=days)
    normalized = search_engine.canonical_keywords(query)
    tokens = [t for t in normalized.split() if len(t) > 2]

    product_stmt = select(Product.id)
    for tok in tokens:
        product_stmt = product_stmt.where(Product.canonical_name.ilike(f"%{tok}%"))
    product_ids = [row for row in (await db.scalars(product_stmt)).all()]

    if not product_ids:
        return PriceTrendResponse(query=query, currency="USD", points=[])

    bucket = func.date_trunc("day", PriceHistory.recorded_at).label("day")
    rows = await db.execute(
        select(
            bucket,
            func.avg(PriceHistory.price),
            func.min(PriceHistory.price),
            func.max(PriceHistory.price),
            func.count(),
            func.max(PriceHistory.currency),
        )
        .where(
            PriceHistory.product_id.in_(product_ids),
            PriceHistory.recorded_at >= since,
        )
        .group_by(bucket)
        .order_by(bucket)
    )

    points: list[PriceTrendPoint] = []
    currency = "USD"
    for day, avg_p, min_p, max_p, cnt, cur in rows.all():
        currency = cur or currency
        points.append(
            PriceTrendPoint(
                date=day,
                avg_price=Decimal(avg_p).quantize(Decimal("0.01")),
                min_price=Decimal(min_p),
                max_price=Decimal(max_p),
                sample_size=cnt,
            )
        )
    return PriceTrendResponse(query=query, currency=currency, points=points)
