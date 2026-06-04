"""Deduplication engine — content-hash and perceptual-hash based duplicate detection.

Two listing-dedup signals:
1. Content hash  — SHA-256 of normalized title + description + price bucket.
   Catches re-listed or copy-pasted text.
2. Perceptual hash (pHash) — imagehash of the first listing image.
   Catches identical or near-identical photos.

Both signals are combined into a cluster key; cross-seller reuse detection
identifies coordinated scam rings sharing the same image set.

No database access.  Image fetching uses an injected async callable for testability.
"""
from __future__ import annotations

import hashlib
import io
from typing import Awaitable, Callable

from app.core.logging import get_logger
from app.domain.dto import RawListing
from app.intelligence.search_engine import search_engine

logger = get_logger(__name__)

# ---------------------------------------------------------------------------
# Type alias for the injectable HTTP-GET callable.
# ---------------------------------------------------------------------------
# Signature: async (url: str) -> bytes | None
# Returns None on any error (404, timeout, etc.)
HttpGetCallable = Callable[[str], Awaitable[bytes | None]]

# Price bucket granularity: round to the nearest $25 so minor price tweaks
# (e.g. $299 -> $300 -> $299.99) don't produce different hashes.
_PRICE_BUCKET = 25


def _price_bucket(price: float) -> int:
    """Round price to the nearest price-bucket boundary."""
    return round(price / _PRICE_BUCKET) * _PRICE_BUCKET


class Deduplicator:
    """Pure deduplication logic.  No I/O except the optional image download."""

    # ------------------------------------------------------------------
    # Content hash
    # ------------------------------------------------------------------

    def content_hash(self, listing: RawListing) -> str:
        """SHA-256 of normalized(title) + normalized(description) + price bucket.

        This fingerprint catches copy-pasted or lightly modified re-listings
        even if the seller changes the price slightly.

        Returns a 64-char hex digest.
        """
        norm_title = search_engine.normalize(listing.title)
        norm_desc = search_engine.normalize(listing.description or "")
        bucket = _price_bucket(float(listing.price))

        payload = f"{norm_title}||{norm_desc}||{bucket}"
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()

    # ------------------------------------------------------------------
    # Perceptual hash (async — requires network)
    # ------------------------------------------------------------------

    async def image_phash(
        self,
        image_url: str,
        http_get: HttpGetCallable,
    ) -> str | None:
        """Download the image at *image_url* and compute its perceptual hash.

        Parameters
        ----------
        image_url:  URL of the image to fetch.
        http_get:   Async callable ``(url: str) -> bytes | None`` — injected so
                    tests can mock it without a real HTTP stack.

        Returns
        -------
        A string representation of the pHash (e.g. "ffd3b7a9c2e1..."), or
        ``None`` if the download or hashing fails for any reason.
        """
        try:
            raw_bytes = await http_get(image_url)
            if raw_bytes is None:
                logger.debug("image_phash_no_bytes", url=image_url)
                return None

            # Import here to avoid hard dependency at module load; imagehash
            # and PIL are always available per the project requirements.
            import imagehash
            from PIL import Image, UnidentifiedImageError

            try:
                img = Image.open(io.BytesIO(raw_bytes))
            except (UnidentifiedImageError, Exception) as exc:
                logger.debug("image_phash_open_failed", url=image_url, error=str(exc))
                return None

            # pHash is more robust to minor edits (compression, crop, resize)
            # than average hash, while being fast enough for production use.
            phash = imagehash.phash(img)
            return str(phash)

        except Exception as exc:  # noqa: BLE001 — must never crash the pipeline
            logger.warning("image_phash_failed", url=image_url, error=str(exc))
            return None

    # ------------------------------------------------------------------
    # Duplicate detection
    # ------------------------------------------------------------------

    def is_duplicate(
        self,
        hash_a: str,
        hash_b: str,
        max_hamming: int = 8,
    ) -> bool:
        """Return True if two pHash strings are within *max_hamming* bits.

        imagehash supports subtraction of ImageHash objects; since we store
        them as strings we reconstruct them first.

        Falls back to exact string equality if imagehash is unavailable or
        the strings are not valid hex (e.g. content-hash comparison).
        """
        if hash_a == hash_b:
            return True
        try:
            import imagehash

            h_a = imagehash.hex_to_hash(hash_a)
            h_b = imagehash.hex_to_hash(hash_b)
            distance = h_a - h_b  # Hamming distance
            return distance <= max_hamming
        except Exception:  # noqa: BLE001
            # If the hashes aren't valid imagehash hex strings (e.g. they're
            # SHA-256 content hashes), fall back to exact equality.
            return hash_a == hash_b

    # ------------------------------------------------------------------
    # Cluster key
    # ------------------------------------------------------------------

    def cluster_key(
        self,
        content_hash: str,
        image_phash: str | None,
    ) -> str:
        """Stable cluster identifier combining content and image signals.

        If both hashes are available we incorporate both; if only one is
        present we use that.  The result is always a 16-char hex prefix of
        the SHA-256 of the combined inputs.

        This key is stored per listing and allows downstream logic to group
        duplicates without a full cross-join.
        """
        if image_phash:
            blob = f"{content_hash}|{image_phash}"
        else:
            blob = content_hash
        return hashlib.sha256(blob.encode("utf-8")).hexdigest()[:16]

    # ------------------------------------------------------------------
    # Cross-seller scam-ring detection
    # ------------------------------------------------------------------

    def cross_seller_signal(
        self,
        listings_sharing_cluster: list[dict],
    ) -> bool:
        """True if the cluster is shared by 3+ distinct sellers.

        A scam ring typically posts the same stock photos (or copy-pasted
        description) across many fake seller accounts.  If we see the same
        cluster key under 3 or more different seller IDs we flag it.

        Parameters
        ----------
        listings_sharing_cluster:
            List of dicts, each with at least a ``"seller_id"`` key (str).
            These are the raw listing records that share a cluster key.

        Returns
        -------
        bool — True signals a potential cross-seller scam ring.
        """
        # Extract distinct non-null seller IDs.
        seller_ids: set[str] = set()
        for entry in listings_sharing_cluster:
            sid = entry.get("seller_id")
            if sid is not None:
                seller_ids.add(str(sid))

        distinct_sellers = len(seller_ids)
        if distinct_sellers >= 3:
            logger.info(
                "cross_seller_reuse_detected",
                distinct_sellers=distinct_sellers,
                sample_sellers=sorted(seller_ids)[:5],
            )
            return True
        return False
