"""FastAPI application entrypoint."""
from __future__ import annotations

import time
import uuid
from contextlib import asynccontextmanager
from collections.abc import AsyncIterator

import structlog
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, Response
from prometheus_client import (
    CONTENT_TYPE_LATEST,
    Counter,
    Histogram,
    generate_latest,
)

from app.api.router import api_router
from app.core.config import settings
from app.core.logging import get_logger, setup_logging
from app.core.redis import close_redis, get_redis

setup_logging()
logger = get_logger(__name__)

REQUESTS = Counter(
    "http_requests_total", "HTTP requests", ["method", "path", "status"]
)
LATENCY = Histogram(
    "http_request_duration_seconds", "HTTP request latency", ["method", "path"]
)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    logger.info("app_starting", version=settings.APP_VERSION, env=settings.ENVIRONMENT.value)
    # Best-effort warm of Redis; the app stays up (degraded) if Redis is down so the
    # readiness probe — not a crash loop — reflects dependency health.
    try:
        await get_redis().ping()
        logger.info("redis_connected")
    except Exception as exc:  # pragma: no cover - depends on env
        logger.warning("redis_unavailable_at_startup", error=str(exc))
    yield
    await close_redis()
    logger.info("app_stopped")


app = FastAPI(
    title=settings.APP_NAME,
    version=settings.APP_VERSION,
    docs_url="/docs",
    openapi_url="/openapi.json",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.allowed_origins_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def observability_middleware(request: Request, call_next):  # type: ignore[no-untyped-def]
    request_id = request.headers.get("X-Request-ID", str(uuid.uuid4()))
    structlog.contextvars.bind_contextvars(request_id=request_id, path=request.url.path)
    start = time.perf_counter()
    # Use the route template (not the raw path) as the metric label to bound cardinality.
    route = request.scope.get("route")
    label_path = getattr(route, "path", request.url.path)
    try:
        response = await call_next(request)
    except Exception:
        logger.exception("unhandled_request_error")
        REQUESTS.labels(request.method, label_path, 500).inc()
        raise
    finally:
        structlog.contextvars.clear_contextvars()
    elapsed = time.perf_counter() - start
    LATENCY.labels(request.method, label_path).observe(elapsed)
    REQUESTS.labels(request.method, label_path, response.status_code).inc()
    response.headers["X-Request-ID"] = request_id
    response.headers["X-Process-Time-Ms"] = f"{elapsed * 1000:.1f}"
    return response


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    logger.exception("unhandled_exception", error=str(exc))
    return JSONResponse(status_code=500, content={"detail": "Internal server error"})


@app.get("/health", tags=["meta"])
async def health() -> dict:
    """Liveness: the process is up."""
    return {"status": "ok", "version": settings.APP_VERSION}


@app.get("/health/ready", tags=["meta"])
async def readiness() -> JSONResponse:
    """Readiness: dependencies reachable. Returns 503 if a hard dependency is down."""
    components: dict[str, str] = {}
    healthy = True
    try:
        await get_redis().ping()
        components["redis"] = "ok"
    except Exception as exc:
        components["redis"] = f"error: {exc}"
        healthy = False
    status_code = 200 if healthy else 503
    return JSONResponse(
        status_code=status_code,
        content={"status": "ready" if healthy else "degraded", "components": components},
    )


@app.get("/metrics", tags=["meta"])
async def metrics() -> Response:
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)


app.include_router(api_router)
