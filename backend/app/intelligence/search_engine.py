"""Search engine intelligence module.

Provides query normalisation, fingerprinting, and fuzzy listing-match scoring.
Pure logic — no I/O, no database access.
"""
from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from typing import Any

from rapidfuzz import fuzz

from app.core.logging import get_logger
from app.domain.dto import RawListing, SearchQuery

logger = get_logger(__name__)

# ---------------------------------------------------------------------------
# Synonym / normalisation tables
# ---------------------------------------------------------------------------

# Mapping from compact / misspelled token  ->  canonical expanded form.
# All entries must be lowercase and punctuation-free so they operate on
# already-stripped text.
_SYNONYMS: dict[str, str] = {
    # GPU shorthand
    "rtx4090": "rtx 4090",
    "rtx4080": "rtx 4080",
    "rtx4070ti": "rtx 4070 ti",
    "rtx4070": "rtx 4070",
    "rtx4060ti": "rtx 4060 ti",
    "rtx4060": "rtx 4060",
    "rtx3090ti": "rtx 3090 ti",
    "rtx3090": "rtx 3090",
    "rtx3080ti": "rtx 3080 ti",
    "rtx3080": "rtx 3080",
    "rtx3070ti": "rtx 3070 ti",
    "rtx3070": "rtx 3070",
    "rtx3060ti": "rtx 3060 ti",
    "rtx3060": "rtx 3060",
    "gtx1080ti": "gtx 1080 ti",
    "gtx1080": "gtx 1080",
    "gtx1070ti": "gtx 1070 ti",
    "gtx1070": "gtx 1070",
    "gtx1060": "gtx 1060",
    # Apple product shorthand
    "iphone15promax": "apple iphone 15 pro max",
    "iphone15pro": "apple iphone 15 pro",
    "iphone15": "apple iphone 15",
    "iphone14promax": "apple iphone 14 pro max",
    "iphone14pro": "apple iphone 14 pro",
    "iphone14": "apple iphone 14",
    "iphone13promax": "apple iphone 13 pro max",
    "iphone13pro": "apple iphone 13 pro",
    "iphone13": "apple iphone 13",
    "iphone": "apple iphone",
    "macbookpro": "apple macbook pro",
    "macbookair": "apple macbook air",
    "macbook": "apple macbook",
    "airpodspro": "apple airpods pro",
    "airpods": "apple airpods",
    "imac": "apple imac",
    "ipad": "apple ipad",
    # Common brand/device shorthand
    "ps5": "playstation 5",
    "ps4": "playstation 4",
    "xboxsx": "xbox series x",
    "xboxss": "xbox series s",
    "switcholed": "nintendo switch oled",
    "nintendoswitch": "nintendo switch",
    # Storage unit normalisation
    "256gb": "256 gb",
    "512gb": "512 gb",
    "128gb": "128 gb",
    "64gb": "64 gb",
    "32gb": "32 gb",
    "16gb": "16 gb",
    "8gb": "8 gb",
    "1tb": "1 tb",
    "2tb": "2 tb",
    "4tb": "4 tb",
    "500gb": "500 gb",
    "1000gb": "1 tb",
    # Screen size normalisation
    '14"': "14 inch",
    '15"': "15 inch",
    '13"': "13 inch",
    '16"': "16 inch",
    "14in": "14 inch",
    "15in": "15 inch",
    "13in": "13 inch",
    "16in": "16 inch",
}

# English stopwords (extend as needed).
_STOPWORDS: frozenset[str] = frozenset(
    {
        "a", "an", "and", "are", "as", "at", "be", "been", "by", "for",
        "from", "has", "have", "he", "in", "is", "it", "its", "of", "on",
        "or", "that", "the", "this", "to", "was", "were", "will", "with",
        "the", "very", "just", "also", "so", "but", "not", "no", "what",
        "which", "who", "how", "when", "where", "why",
        # Listing noise words
        "new", "used", "sale", "selling", "buy", "price", "best", "offer",
        "excellent", "good", "condition", "perfect", "great", "nice",
        "item", "items", "product", "shipping", "free", "fast",
        "original", "genuine", "authentic", "please", "brand",
    }
)

# Regex to strip most punctuation while keeping alphanumeric, whitespace, and
# characters needed for non-latin scripts.  We keep hyphens inside tokens
# ("pro-max") but strip leading/trailing ones.
_STRIP_PUNCT = re.compile(r"[!\"#$%&'()*+,\-./:;<=>?@\[\\\]^_`{|}~]+")

# Detect runs of Latin letters+digits with no spaces that might be compound.
_COMPOUND_RE = re.compile(r"[a-z0-9]{6,}")


def _has_non_latin(text: str) -> bool:
    """True if the string contains CJK, Arabic, Hebrew, Cyrillic etc."""
    for ch in text:
        if unicodedata.category(ch)[0] == "L":
            name = unicodedata.name(ch, "")
            if not (
                name.startswith("LATIN")
                or name.startswith("DIGIT")
                or name.startswith("BASIC LATIN")
            ):
                return True
    return False


class SearchEngine:
    """Pure query-processing and relevance-scoring engine."""

    def __init__(
        self,
        synonyms: dict[str, str] | None = None,
        stopwords: frozenset[str] | None = None,
    ) -> None:
        self._synonyms: dict[str, str] = synonyms if synonyms is not None else _SYNONYMS
        self._stopwords: frozenset[str] = stopwords if stopwords is not None else _STOPWORDS

    # ------------------------------------------------------------------
    # Public interface
    # ------------------------------------------------------------------

    def normalize(self, text: str) -> str:
        """Return a clean, expanded, whitespace-collapsed version of *text*.

        Pipeline:
        1. Unicode NFKC normalise (e.g. ﬁ -> fi, ² -> 2).
        2. Lowercase.
        3. Strip / collapse punctuation.
        4. Expand synonyms (longest-match first on compound tokens).
        5. Collapse whitespace.

        Non-latin scripts are preserved as-is (not lowercased or stripped of
        diacritics) so that Japanese, Hebrew etc. listings remain searchable.
        """
        if not text:
            return ""

        # NFKC: decompose ligatures and compatibility characters first.
        text = unicodedata.normalize("NFKC", text)

        # Lower-case only the ASCII/Latin portion; CJK etc. are case-invariant.
        text = text.lower()

        # Replace punctuation runs with a single space (keep word boundaries).
        text = _STRIP_PUNCT.sub(" ", text)

        # Apply synonym expansions on runs-of-chars (compound tokens like "rtx4090").
        tokens = text.split()
        expanded: list[str] = []
        for tok in tokens:
            expanded.append(self._synonyms.get(tok, tok))
        text = " ".join(expanded)

        # After expansion, re-apply synonyms on bigrams/trigrams formed by
        # joining tokens without spaces (handles "iphone 15" and "iphone15").
        # We do a simple sliding-window join check.
        tokens = text.split()
        result: list[str] = []
        i = 0
        while i < len(tokens):
            # Try 3-gram, 2-gram, then single token (greedy longest match).
            matched = False
            for n in (3, 2):
                if i + n <= len(tokens):
                    compound = "".join(tokens[i : i + n])
                    if compound in self._synonyms:
                        result.extend(self._synonyms[compound].split())
                        i += n
                        matched = True
                        break
            if not matched:
                result.append(tokens[i])
                i += 1

        # Final collapse.
        return " ".join(result).strip()

    def canonical_keywords(self, raw_query: str) -> str:
        """Produce the stable keyword string for a CanonicalQuery.

        Algorithm:
        1. Normalize.
        2. Tokenize.
        3. Remove stopwords.
        4. Sort tokens (determinism regardless of word order).
        5. Re-join.

        "RTX 4090 graphics card" -> "4090 card graphics rtx"
        """
        normalized = self.normalize(raw_query)
        tokens = normalized.split()
        significant = sorted(
            tok for tok in tokens if tok not in self._stopwords and len(tok) > 1
        )
        return " ".join(significant)

    def fingerprint(
        self,
        normalized_keywords: str,
        marketplaces: list[str],
        filters: dict[str, Any],
    ) -> str:
        """Deterministic SHA-256 hex fingerprint for a canonical query.

        Inputs are sorted/canonicalised before hashing so that different
        orderings of the same intent produce the same fingerprint.
        """
        payload = {
            "keywords": normalized_keywords,
            "marketplaces": sorted(marketplaces),
            "filters": {k: filters[k] for k in sorted(filters)},
        }
        serialized = json.dumps(payload, sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(serialized.encode("utf-8")).hexdigest()

    def match_score(self, query: SearchQuery, listing: RawListing) -> float:
        """Fuzzy relevance score in [0, 1] between a query and a listing.

        Algorithm:
        1. Price gate: if price constraints are violated, return 0.
        2. Condition gate: if a specific condition is required and the listing
           is UNKNOWN, we allow it (no penalty), but a mis-match penalises.
        3. Text similarity: rapidfuzz ``token_set_ratio`` on the normalized
           query keywords vs. listing title (primary) and description (bonus).
           ``token_set_ratio`` is typo-tolerant and order-invariant.
        4. Return a float in [0, 1].
        """
        # ---- Hard gates -------------------------------------------------
        if query.min_price is not None and listing.price < query.min_price:
            return 0.0
        if query.max_price is not None and listing.price > query.max_price:
            return 0.0

        from app.domain.enums import Condition

        if (
            query.condition is not None
            and listing.condition != Condition.UNKNOWN
            and listing.condition != query.condition
        ):
            # Condition mismatch on a constrained query: hard reject.
            return 0.0

        # ---- Text similarity --------------------------------------------
        q_norm = self.normalize(query.keywords)
        title_norm = self.normalize(listing.title)

        # token_set_ratio: handles extra words in listing title well.
        title_score = fuzz.token_set_ratio(q_norm, title_norm) / 100.0

        desc_bonus = 0.0
        if listing.description:
            desc_norm = self.normalize(listing.description)
            desc_ratio = fuzz.token_set_ratio(q_norm, desc_norm) / 100.0
            # Description is secondary signal — weight it 20%.
            desc_bonus = desc_ratio * 0.20

        # Blend: title dominates (80%), description is a modest bonus (up to 20%).
        combined = title_score * 0.80 + desc_bonus
        # Clamp to [0, 1] (desc_bonus can push slightly over if title=1.0).
        return min(combined, 1.0)

    def matches(
        self,
        query: SearchQuery,
        listing: RawListing,
        threshold: float = 0.6,
    ) -> bool:
        """True if the listing is relevant enough to surface for the query."""
        return self.match_score(query, listing) >= threshold


# ---------------------------------------------------------------------------
# Module-level singleton
# ---------------------------------------------------------------------------

search_engine = SearchEngine()
