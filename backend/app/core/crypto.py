"""Fernet-based envelope encryption for user notification credentials at rest.

Usage:
    from app.core.crypto import get_cipher

    cipher = get_cipher()
    token = cipher.encrypt("my-secret")
    plain = cipher.decrypt(token)
"""
from __future__ import annotations

import json
from functools import lru_cache

from cryptography.fernet import Fernet, InvalidToken

from app.core.config import settings
from app.core.logging import get_logger

logger = get_logger(__name__)


class CredentialCipher:
    """Wraps Fernet to encrypt/decrypt user notification credentials.

    Raises RuntimeError at construction time if ENCRYPTION_KEY is not set, so
    a misconfigured deployment fails loudly rather than silently storing plaintext.
    """

    def __init__(self, key: str) -> None:
        if not key:
            raise RuntimeError(
                "ENCRYPTION_KEY is not set. "
                "Generate one with: python -c \"from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())\""
            )
        try:
            self._fernet = Fernet(key.encode() if isinstance(key, str) else key)
        except (ValueError, Exception) as exc:
            raise RuntimeError(
                f"ENCRYPTION_KEY is invalid (must be a valid URL-safe base64 Fernet key): {exc}"
            ) from exc

    def encrypt(self, plaintext: str) -> str:
        """Encrypt a UTF-8 string, returning a URL-safe base64 token."""
        token: bytes = self._fernet.encrypt(plaintext.encode("utf-8"))
        return token.decode("utf-8")

    def decrypt(self, token: str) -> str:
        """Decrypt a Fernet token back to a UTF-8 string.

        Raises:
            cryptography.fernet.InvalidToken: if the token is forged, expired,
                or was encrypted with a different key.
        """
        try:
            plaintext: bytes = self._fernet.decrypt(
                token.encode("utf-8") if isinstance(token, str) else token
            )
            return plaintext.decode("utf-8")
        except InvalidToken:
            logger.warning("credential_decryption_failed", reason="invalid_token")
            raise

    def encrypt_dict(self, d: dict) -> str:
        """JSON-serialise *d* then encrypt the result."""
        return self.encrypt(json.dumps(d, separators=(",", ":")))

    def decrypt_dict(self, token: str) -> dict:
        """Decrypt a token produced by :meth:`encrypt_dict`."""
        return json.loads(self.decrypt(token))


@lru_cache(maxsize=1)
def get_cipher() -> CredentialCipher:
    """Return the module-level singleton cipher (constructed once, cached forever).

    Raises RuntimeError if ENCRYPTION_KEY is absent or malformed.
    """
    return CredentialCipher(settings.ENCRYPTION_KEY or "")
