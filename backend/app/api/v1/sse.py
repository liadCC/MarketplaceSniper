"""Server-Sent Events live feed.

One-directional push of deal events to the dashboard. Backed by the Redis pub/sub
backplane so any API node can serve a client regardless of which node the producing
pipeline ran on (ARCHITECTURE §1.6). SSE chosen over WebSocket: simpler, auto-reconnect,
proxy-friendly, and we have no client→server channel need yet.
"""
from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator

from fastapi import APIRouter, Request
from sse_starlette.sse import EventSourceResponse

from app.core.config import settings
from app.core.logging import get_logger
from app.core.streams import PubSubBus
from app.core.security import decode_access_token

logger = get_logger(__name__)
router = APIRouter(prefix="/stream", tags=["stream"])


async def _event_generator(request: Request, user_id: int) -> AsyncIterator[dict]:
    bus = PubSubBus()
    keepalive = 15.0
    sub = bus.subscribe(settings.PUBSUB_DEAL_CHANNEL).__aiter__()
    try:
        while True:
            if await request.is_disconnected():
                break
            try:
                data = await asyncio.wait_for(sub.__anext__(), timeout=keepalive)
            except asyncio.TimeoutError:
                # Comment frame keeps the connection alive through proxies.
                yield {"event": "ping", "data": "{}"}
                continue
            try:
                payload = json.loads(data)
            except (json.JSONDecodeError, TypeError):
                continue
            # Only forward events addressed to this user.
            if payload.get("user_id") == user_id:
                yield {"event": "deal", "data": data}
    finally:
        logger.info("sse_disconnected", user_id=user_id)


@router.get("/deals")
async def stream_deals(request: Request, token: str) -> EventSourceResponse:
    """SSE endpoint. The token is passed as a query param because the browser
    EventSource API cannot set Authorization headers."""
    from jose import JWTError

    try:
        payload = decode_access_token(token)
        user_id = int(payload["sub"])
    except (JWTError, KeyError, ValueError):
        # Return an immediately-closing stream rather than a 401 EventSource can't read.
        async def _denied() -> AsyncIterator[dict]:
            yield {"event": "error", "data": json.dumps({"detail": "unauthorized"})}

        return EventSourceResponse(_denied())

    return EventSourceResponse(_event_generator(request, user_id))
