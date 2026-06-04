"""Intelligence libraries — pure analysis modules.

All modules are framework-agnostic, have no database access, and are
designed for easy unit-testing.  The only network operation is the
optional image download in :class:`Deduplicator`, which uses an injected
async callable so it can be mocked in tests.

Exports
-------
search_engine   : :class:`SearchEngine` singleton for query normalisation and matching.
ProductResolver : Map raw listings to canonical :class:`~app.domain.dto.ProductRef`.
PriceEngine     : Valuation engine returning :class:`~app.domain.dto.PriceAnalysis`.
PriceSample     : Input dataclass for :class:`PriceEngine`.
Deduplicator    : Content-hash + perceptual-hash duplicate detection.
ScamDetector    : Feature-extraction pipeline returning :class:`~app.domain.dto.ScamAnalysis`.
"""
from __future__ import annotations

from app.intelligence.deduplicator import Deduplicator
from app.intelligence.price_engine import PriceEngine, PriceSample
from app.intelligence.resolver import ProductResolver
from app.intelligence.scam_detector import ScamDetector
from app.intelligence.search_engine import SearchEngine, search_engine

__all__ = [
    "search_engine",
    "SearchEngine",
    "ProductResolver",
    "PriceEngine",
    "PriceSample",
    "Deduplicator",
    "ScamDetector",
]
