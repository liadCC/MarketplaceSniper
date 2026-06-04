"""Product resolver — maps raw listings to canonical product identifiers.

Pure logic: no I/O, no DB access. Deterministic given the same input.
"""
from __future__ import annotations

import hashlib
import re
from typing import NamedTuple

from app.core.logging import get_logger
from app.domain.dto import ProductRef, RawListing
from app.intelligence.search_engine import search_engine

logger = get_logger(__name__)

# ---------------------------------------------------------------------------
# Brand dictionary — (regex pattern, canonical brand name)
# Patterns are tried in order; first match wins.
# ---------------------------------------------------------------------------

_BRAND_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"\bapple\b"), "Apple"),
    (re.compile(r"\biphone\b"), "Apple"),
    (re.compile(r"\bmacbook\b"), "Apple"),
    (re.compile(r"\bimac\b"), "Apple"),
    (re.compile(r"\bipad\b"), "Apple"),
    (re.compile(r"\bairpods?\b"), "Apple"),
    (re.compile(r"\bsamsung\b"), "Samsung"),
    (re.compile(r"\bgalaxy\b"), "Samsung"),
    (re.compile(r"\bsony\b"), "Sony"),
    (re.compile(r"\bmicrosoft\b"), "Microsoft"),
    (re.compile(r"\bxbox\b"), "Microsoft"),
    (re.compile(r"\bnintendo\b"), "Nintendo"),
    (re.compile(r"\bswitch\b(?=.*\boled\b|\b)"), "Nintendo"),  # Nintendo Switch
    (re.compile(r"\bplaystation\b"), "Sony"),
    (re.compile(r"\bps\s*[345]\b"), "Sony"),
    (re.compile(r"\bnvidia\b"), "Nvidia"),
    (re.compile(r"\brtx\b|\bgtx\b"), "Nvidia"),
    (re.compile(r"\bamd\b"), "AMD"),
    (re.compile(r"\bradeon\b|\brx\s*\d{4}\b"), "AMD"),
    (re.compile(r"\bintel\b"), "Intel"),
    (re.compile(r"\bdell\b"), "Dell"),
    (re.compile(r"\bhp\b|\bhewlett\b"), "HP"),
    (re.compile(r"\blenovo\b"), "Lenovo"),
    (re.compile(r"\bthinkpad\b"), "Lenovo"),
    (re.compile(r"\basus\b"), "Asus"),
    (re.compile(r"\bacer\b"), "Acer"),
    (re.compile(r"\bdji\b"), "DJI"),
    (re.compile(r"\bcanon\b"), "Canon"),
    (re.compile(r"\bnikon\b"), "Nikon"),
    (re.compile(r"\bfujifilm\b|\bfuji\b"), "Fujifilm"),
    (re.compile(r"\bdyson\b"), "Dyson"),
    (re.compile(r"\blg\b"), "LG"),
    (re.compile(r"\bbosch\b"), "Bosch"),
    (re.compile(r"\bdeWalt\b", re.IGNORECASE), "DeWalt"),
    (re.compile(r"\bmilwaukee\b"), "Milwaukee"),
]

# ---------------------------------------------------------------------------
# Attribute extraction regexes
# ---------------------------------------------------------------------------

# Storage capacity: "256GB", "1TB", "512 GB", etc.
_STORAGE_RE = re.compile(
    r"\b(\d+)\s*(gb|tb)\b", re.IGNORECASE
)

# RAM amounts: "16gb ram", "32 gb memory"
_RAM_RE = re.compile(
    r"\b(\d+)\s*gb\s*(ram|memory|ddr\d*)\b", re.IGNORECASE
)

# Color patterns — common electronics colors.
_COLOR_RE = re.compile(
    r"\b(black|white|silver|gold|rose\s*gold|space\s*gr[ae]y|blue|red|green|"
    r"purple|yellow|orange|pink|titanium|midnight|starlight|graphite|natural)\b",
    re.IGNORECASE,
)

# Model year: standalone 4-digit year 2000-2029.
_YEAR_RE = re.compile(r"\b(20[0-2]\d)\b")

# Screen size: "15.6 inch", "13\"", "14in", "6.7-inch"
_SIZE_RE = re.compile(r'(\d+(?:\.\d+)?)\s*(?:"|\'\'|inch(?:es)?|in\b)', re.IGNORECASE)

# Model numbers / version strings: letter+digits like "M2", "Pro Max", "15 Pro"
_MODEL_SUFFIX_RE = re.compile(
    r"\b(pro\s*max|pro\s*ultra|pro|max|ultra|plus|mini|lite|se|air|gen\s*\d+|"
    r"m[123]\s*(?:pro|max|ultra)?|"
    r"series\s*[xs\d]+|[a-z]\d{3,5}|[a-z]{1,3}\s*\d{3,5})\b",
    re.IGNORECASE,
)

# For GPU model extraction: "RTX 4090", "GTX 1080 Ti"
_GPU_RE = re.compile(
    r"\b((?:rtx|gtx|rx)\s*\d{3,4}\s*(?:ti|xt|super)?)\b", re.IGNORECASE
)

# For iPhone/Galaxy model numbers: "iPhone 15 Pro Max", "Galaxy S23 Ultra"
_PHONE_MODEL_RE = re.compile(
    r"\b(iphone\s*\d+\s*(?:pro\s*max|pro|plus|mini|se)?|"
    r"galaxy\s*[sz]\s*\d+\s*(?:ultra|plus|fe)?|"
    r"pixel\s*\d+\s*(?:pro\s*xl|pro|a|xl)?)\b",
    re.IGNORECASE,
)


class _ExtractedAttrs(NamedTuple):
    brand: str | None
    model: str | None
    storage: str | None
    ram: str | None
    color: str | None
    year: str | None
    size: str | None
    extra_attrs: dict[str, str]


def _extract_attrs(text: str, normalized: str) -> _ExtractedAttrs:
    """Extract brand + structured attributes from listing text."""
    # Brand detection on normalized text.
    brand: str | None = None
    for pattern, brand_name in _BRAND_PATTERNS:
        if pattern.search(normalized):
            brand = brand_name
            break

    # Storage — prefer the largest number if multiple appear (e.g. "16gb ram 512gb storage").
    storage: str | None = None
    storage_matches = _STORAGE_RE.findall(normalized)
    # Filter out small numbers that are likely RAM (≤128 if a RAM hint is nearby).
    ram_match = _RAM_RE.search(normalized)
    ram: str | None = None
    if ram_match:
        ram = f"{ram_match.group(1)} gb"
        # Exclude this value from storage candidates.
        ram_val = int(ram_match.group(1))
        storage_candidates = [
            (int(n), u) for n, u in storage_matches if int(n) != ram_val
        ]
    else:
        storage_candidates = [(int(n), u) for n, u in storage_matches]

    if storage_candidates:
        # Prefer TB > GB, then largest number.
        tb_cands = [(n, u) for n, u in storage_candidates if u.lower() == "tb"]
        gb_cands = [(n, u) for n, u in storage_candidates if u.lower() == "gb"]
        if tb_cands:
            best = max(tb_cands, key=lambda x: x[0])
        elif gb_cands:
            # Common storage sizes; RAM is typically ≤128 GB.
            storage_gb = [(n, u) for n, u in gb_cands if n > 128 or n in (64, 128, 256, 512)]
            if not storage_gb:
                storage_gb = gb_cands
            best = max(storage_gb, key=lambda x: x[0]) if storage_gb else max(gb_cands, key=lambda x: x[0])
        else:
            best = storage_candidates[0]
        storage = f"{best[0]} {best[1].lower()}"

    # Color.
    color_match = _COLOR_RE.search(normalized)
    color = color_match.group(0).lower().replace("  ", " ").replace(" ", "_") if color_match else None

    # Year.
    year_match = _YEAR_RE.search(normalized)
    year = year_match.group(1) if year_match else None

    # Screen size.
    size_match = _SIZE_RE.search(text)
    size = f'{size_match.group(1)} inch' if size_match else None

    # Model extraction — try specific patterns first then fall back.
    model: str | None = None

    # GPU model.
    gpu_match = _GPU_RE.search(normalized)
    if gpu_match:
        model = gpu_match.group(1).lower()

    # Phone model.
    if model is None:
        phone_match = _PHONE_MODEL_RE.search(normalized)
        if phone_match:
            model = re.sub(r"\s+", " ", phone_match.group(1).lower()).strip()

    # Fallback: look for model suffixes near the brand.
    if model is None:
        suffix_matches = _MODEL_SUFFIX_RE.findall(normalized)
        if suffix_matches:
            # Use the first substantive match.
            model = re.sub(r"\s+", " ", suffix_matches[0].lower()).strip()

    extra: dict[str, str] = {}
    if size:
        extra["size"] = size

    return _ExtractedAttrs(
        brand=brand,
        model=model,
        storage=storage,
        ram=ram,
        color=color,
        year=year,
        size=size,
        extra_attrs=extra,
    )


def _build_canonical_key(
    brand: str | None,
    model: str | None,
    attrs: dict[str, str],
) -> str:
    """Build a stable, content-addressed canonical key.

    The key is a short SHA-256 prefix of the sorted, concatenated fields so
    that minor text variations in the same product cluster together.
    """
    parts: list[str] = []
    if brand:
        parts.append(brand.lower())
    if model:
        parts.append(re.sub(r"\s+", "_", model.lower()))
    # Sort attributes for determinism.
    for k in sorted(attrs):
        parts.append(f"{k}:{attrs[k]}")
    blob = "|".join(parts)
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()[:16]


def _build_canonical_name(
    brand: str | None,
    model: str | None,
    attrs: dict[str, str],
) -> str:
    """Build a human-readable canonical name."""
    parts: list[str] = []
    if brand:
        parts.append(brand)
    if model:
        # Title-case the model string.
        parts.append(model.title())
    for k in ("storage", "ram", "color", "year", "size"):
        if k in attrs:
            parts.append(attrs[k])
    if parts:
        return " ".join(parts)
    return "Unknown Product"


class ProductResolver:
    """Maps a RawListing to a canonical ProductRef.

    Completely deterministic — same input always yields the same output.
    """

    def resolve(self, listing: RawListing) -> ProductRef:
        """Extract product identity from a raw listing.

        Confidence is computed as a simple fraction of how many key attributes
        were successfully extracted.
        """
        full_text = listing.title
        if listing.description:
            full_text = full_text + " " + listing.description

        normalized = search_engine.normalize(full_text)
        attrs_tuple = _extract_attrs(full_text, normalized)

        # Assemble the attributes dict.
        attrs: dict[str, str] = {}
        if attrs_tuple.storage:
            attrs["storage"] = attrs_tuple.storage
        if attrs_tuple.ram:
            attrs["ram"] = attrs_tuple.ram
        if attrs_tuple.color:
            attrs["color"] = attrs_tuple.color
        if attrs_tuple.year:
            attrs["year"] = attrs_tuple.year
        if attrs_tuple.size:
            attrs["size"] = attrs_tuple.size

        brand = attrs_tuple.brand
        model = attrs_tuple.model

        # Confidence: count how many of the 4 primary fields were extracted.
        # brand + model are most important (each 0.35), each extra attr adds 0.10
        # capped at 1.0.
        confidence = 0.0
        if brand:
            confidence += 0.35
        if model:
            confidence += 0.35
        confidence += min(len(attrs) * 0.10, 0.30)
        confidence = min(confidence, 1.0)

        canonical_key = _build_canonical_key(brand, model, attrs)
        canonical_name = _build_canonical_name(brand, model, attrs)

        logger.debug(
            "resolved_product",
            title=listing.title[:80],
            brand=brand,
            model=model,
            attrs=attrs,
            confidence=round(confidence, 2),
        )

        return ProductRef(
            canonical_key=canonical_key,
            canonical_name=canonical_name,
            brand=brand,
            attributes=attrs,
            confidence=confidence,
        )
