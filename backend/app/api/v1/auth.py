"""Authentication endpoints."""
from __future__ import annotations

from fastapi import APIRouter, HTTPException

from app.core.dependencies import CurrentUser, DBSession
from app.schemas.auth import LoginRequest, RefreshRequest, RegisterRequest, TokenPair
from app.schemas.user import UserRead
from app.services import auth_service
from app.services.auth_service import AuthError

router = APIRouter(prefix="/auth", tags=["auth"])


def _raise(exc: AuthError) -> None:
    raise HTTPException(status_code=exc.status_code, detail=exc.message)


@router.post("/register", response_model=TokenPair, status_code=201)
async def register(data: RegisterRequest, db: DBSession) -> TokenPair:
    try:
        user = await auth_service.register_user(db, data)
    except AuthError as exc:
        _raise(exc)
    return auth_service.issue_tokens(user)


@router.post("/login", response_model=TokenPair)
async def login(data: LoginRequest, db: DBSession) -> TokenPair:
    try:
        user = await auth_service.authenticate(db, data.email, data.password)
    except AuthError as exc:
        _raise(exc)
    return auth_service.issue_tokens(user)


@router.post("/refresh", response_model=TokenPair)
async def refresh(data: RefreshRequest, db: DBSession) -> TokenPair:
    try:
        return await auth_service.refresh_tokens(db, data.refresh_token)
    except AuthError as exc:
        _raise(exc)
        raise  # unreachable; satisfies type checker


@router.get("/me", response_model=UserRead)
async def me(current_user: CurrentUser) -> UserRead:
    return UserRead.model_validate(current_user)
