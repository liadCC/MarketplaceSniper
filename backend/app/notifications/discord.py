"""Discord notification provider — sends a rich embed via webhook."""
from __future__ import annotations

import httpx

from app.core.config import settings
from app.core.logging import get_logger
from app.domain.dto import DealEvent
from app.domain.enums import NotificationChannel
from app.notifications.formatting import discord_embed, format_title
from app.ports.notifier import DeliveryResult, NotificationProvider

logger = get_logger(__name__)

_TIMEOUT = httpx.Timeout(10.0, connect=5.0)


class DiscordProvider(NotificationProvider):
    """Delivers deal alerts to Discord via an Incoming Webhook.

    ``recipient`` dict may contain ``{"webhook_url": "https://discord.com/api/webhooks/..."}``
    which takes priority over the global ``settings.DISCORD_WEBHOOK_URL`` fallback.
    """

    channel: NotificationChannel = NotificationChannel.DISCORD

    def __init__(self) -> None:
        self._client: httpx.AsyncClient | None = None

    def _get_client(self) -> httpx.AsyncClient:
        if self._client is None or self._client.is_closed:
            self._client = httpx.AsyncClient(timeout=_TIMEOUT)
        return self._client

    @property
    def is_enabled(self) -> bool:
        return bool(settings.DISCORD_WEBHOOK_URL)

    async def send(self, event: DealEvent, recipient: dict) -> DeliveryResult:
        webhook_url: str | None = recipient.get("webhook_url") or settings.DISCORD_WEBHOOK_URL

        if not webhook_url:
            logger.warning(
                "discord_send_skipped",
                reason="no webhook url configured",
                listing_id=event.listing_id,
            )
            return DeliveryResult(
                channel=NotificationChannel.DISCORD,
                success=False,
                detail="no webhook url configured",
            )

        payload = {
            "username": "Marketplace Sniper",
            "embeds": [discord_embed(event)],
        }

        try:
            client = self._get_client()
            resp = await client.post(webhook_url, json=payload)
            resp.raise_for_status()
            logger.info(
                "discord_sent",
                listing_id=event.listing_id,
                status_code=resp.status_code,
            )
            return DeliveryResult(
                channel=NotificationChannel.DISCORD,
                success=True,
                detail=f"HTTP {resp.status_code}",
            )
        except httpx.TimeoutException as exc:
            logger.error(
                "discord_timeout",
                listing_id=event.listing_id,
                error=str(exc),
            )
            return DeliveryResult(
                channel=NotificationChannel.DISCORD,
                success=False,
                detail=f"timeout: {exc}",
            )
        except httpx.HTTPStatusError as exc:
            logger.error(
                "discord_http_error",
                listing_id=event.listing_id,
                status_code=exc.response.status_code,
                body=exc.response.text[:200],
            )
            return DeliveryResult(
                channel=NotificationChannel.DISCORD,
                success=False,
                detail=f"HTTP {exc.response.status_code}: {exc.response.text[:200]}",
            )
        except httpx.RequestError as exc:
            logger.error(
                "discord_request_error",
                listing_id=event.listing_id,
                error=str(exc),
            )
            return DeliveryResult(
                channel=NotificationChannel.DISCORD,
                success=False,
                detail=f"request error: {exc}",
            )

    async def aclose(self) -> None:
        if self._client and not self._client.is_closed:
            await self._client.aclose()
