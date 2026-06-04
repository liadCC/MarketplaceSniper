"""Pytest fixtures: isolated Postgres test DB + FastAPI client.

A fresh NullPool engine is created per test, bound to that test's event loop and
disposed at teardown — this avoids asyncpg's "event loop is closed" errors that arise
when a module-global engine is reused across pytest-asyncio's per-test loops. Schema is
created once per session; each test runs against truncated tables for isolation.
"""
from __future__ import annotations

import asyncio
import os

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

# Ensure required settings exist before app modules import settings.
os.environ.setdefault("SECRET_KEY", "test-secret-key-0123456789-abcdefghijklmnop")
os.environ.setdefault("ENCRYPTION_KEY", "Rbq2x8m4xqv0Yw3n9k1pQ2sZ7tU5vW8xY0aB3cD6eE=")
os.environ.setdefault("ENVIRONMENT", "testing")

TEST_DATABASE_URL = os.environ.get(
    "TEST_DATABASE_URL",
    "postgresql+asyncpg://postgres:password@localhost:5432/marketplace_sniper_test",
)


def _make_engine():
    return create_async_engine(TEST_DATABASE_URL, poolclass=NullPool)


@pytest.fixture(scope="session", autouse=True)
def _schema():
    from app.models import Base

    async def setup() -> None:
        engine = _make_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.drop_all)
            await conn.run_sync(Base.metadata.create_all)
        await engine.dispose()

    asyncio.run(setup())
    yield


@pytest_asyncio.fixture
async def _engine():
    """Per-test engine bound to the active loop; truncates + disposes on teardown."""
    from app.models import Base

    engine = _make_engine()
    yield engine
    names = ", ".join(t.name for t in Base.metadata.sorted_tables)
    async with engine.begin() as conn:
        await conn.execute(text(f"TRUNCATE {names} RESTART IDENTITY CASCADE"))
    await engine.dispose()


@pytest_asyncio.fixture(autouse=True)
async def _reset_redis():
    """Reset the global Redis client per test.

    The app's Redis client is a process-global singleton; reusing it across
    pytest-asyncio's per-test loops attaches futures to a closed loop. Null the
    refs at setup (fresh client lazily created in this test's loop) and close at
    teardown within the same loop.
    """
    import app.core.redis as r

    r._redis_client = None
    r._redis_pool = None
    yield
    try:
        await r.close_redis()
    except Exception:
        pass
    r._redis_client = None
    r._redis_pool = None


@pytest_asyncio.fixture
async def db(_engine):
    session_factory = async_sessionmaker(_engine, expire_on_commit=False)
    async with session_factory() as session:
        yield session


@pytest_asyncio.fixture
async def client(_engine):
    from app.core.database import get_db
    from app.main import app

    session_factory = async_sessionmaker(_engine, expire_on_commit=False)

    async def _override_get_db():
        async with session_factory() as session:
            try:
                yield session
                await session.commit()
            except Exception:
                await session.rollback()
                raise

    app.dependency_overrides[get_db] = _override_get_db
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as c:
        yield c
    app.dependency_overrides.clear()
