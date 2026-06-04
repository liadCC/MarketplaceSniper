"""SQLAlchemy models.

Importing every model here ensures they are registered on ``Base.metadata`` for
Alembic autogenerate and ``create_all`` in tests.
"""
from __future__ import annotations

from app.core.database import Base
from app.models.alert import Alert
from app.models.analytics_rollup import AnalyticsRollup
from app.models.canonical_query import CanonicalQuery
from app.models.listing import Listing
from app.models.listing_intelligence import ListingIntelligence
from app.models.price_history import PriceHistory
from app.models.product import Product
from app.models.search import SavedSearch
from app.models.user import User
from app.models.watchlist import Watchlist

__all__ = [
    "Base",
    "User",
    "Product",
    "CanonicalQuery",
    "SavedSearch",
    "Listing",
    "ListingIntelligence",
    "PriceHistory",
    "Alert",
    "Watchlist",
    "AnalyticsRollup",
]
