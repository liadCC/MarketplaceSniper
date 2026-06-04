"""Authentication use-cases: registration, login, token refresh."""
from __future__ import annotations

from jose import JWTError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.logging import get_logger
from app.core.security import (
    create_access_token,
    create_refresh_token,
    decode_refresh_token,
    get_password_hash,
    verify_password,
)
from app.models.user import User
from app.schemas.auth import RegisterRequest, TokenPair

logger = get_logger(__name__)


class AuthError(Exception):
    """Raised for auth failures; mapped to 4xx in the API layer."""

    def __init__(self, message: str, status_code: int = 400) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def _token_pair_for(user: User) -> TokenPair:
    return TokenPair(
        access_token=create_access_token(user.id, {"username": user.username}),
        refresh_token=create_refresh_token(user.id),
        expires_in=settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60,
    )


async def register_user(db: AsyncSession, data: RegisterRequest) -> User:
    existing = await db.execute(
        select(User).where(
            (User.email == data.email) | (User.username == data.username)
        )
    )
    if existing.scalars().first() is not None:
        raise AuthError("Email or username already registered", status_code=409)

    user = User(
        email=data.email,
        username=data.username,
        hashed_password=get_password_hash(data.password),
        is_active=True,
        is_verified=False,
    )
    db.add(user)
    await db.flush()  # assign user.id within the request's transaction
    logger.info("user_registered", user_id=user.id, email=user.email)
    return user


async def authenticate(db: AsyncSession, email: str, password: str) -> User:
    result = await db.execute(select(User).where(User.email == email))
    user = result.scalar_one_or_none()
    # Always run the hash verify path to avoid user-enumeration timing differences.
    if user is None:
        verify_password(password, get_password_hash("dummy-password-placeholder"))
        raise AuthError("Invalid email or password", status_code=401)
    if not verify_password(password, user.hashed_password):
        raise AuthError("Invalid email or password", status_code=401)
    if not user.is_active:
        raise AuthError("Account is deactivated", status_code=403)
    return user


def issue_tokens(user: User) -> TokenPair:
    return _token_pair_for(user)


async def refresh_tokens(db: AsyncSession, refresh_token: str) -> TokenPair:
    try:
        payload = decode_refresh_token(refresh_token)
    except JWTError as exc:
        raise AuthError("Invalid or expired refresh token", status_code=401) from exc

    user_id = payload.get("sub")
    if user_id is None:
        raise AuthError("Invalid refresh token", status_code=401)

    result = await db.execute(select(User).where(User.id == int(user_id)))
    user = result.scalar_one_or_none()
    if user is None or not user.is_active:
        raise AuthError("User not found or inactive", status_code=401)
    return _token_pair_for(user)
