"""Telegram notification provider — sends a Markdown message via Bot API."""
from __future__ import annotations

import httpx

from app.core.config import settings
from app.core.logging import get_logger
from app.domain.dto import DealEvent
from app.domain.enums import NotificationChannel
from app.notifications.formatting import format_markdown
from app.ports.notifier import DeliveryResult, NotificationProvider

logger = get_logger(__name__)

_TIMEOUT = httpx.Timeout(10.0, connect=5.0)
_BASE_URL = "https://api.telegram.org"


class TelegramProvider(NotificationProvider):
    """Delivers deal alerts via the Telegram Bot API (sendMessage, Markdown parse mode).

    ``recipient`` dict may carry ``{"chat_id": "...", "bot_token": "..."}``; missing keys
    fall back to ``settings.TELEGRAM_CHAT_ID`` / ``settings.TELEGRAM_BOT_TOKEN``.
    """

    channel: NotificationChannel = NotificationChannel.TELEGRAM

    def __init__(self) -> None:
        self._client: httpx.AsyncClient | None = None

    def _get_client(self) -> httpx.AsyncClient:
        if self._client is None or self._client.is_closed:
            self._client = httpx.AsyncClient(timeout=_TIMEOUT)
        return self._client

    @property
    def is_enabled(self) -> bool:
        return bool(settings.TELEGRAM_BOT_TOKEN and settings.TELEGRAM_CHAT_ID)

    async def send(self, event: DealEvent, recipient: dict) -> DeliveryResult:
        bot_token: str | None = recipient.get("bot_token") or settings.TELEGRAM_BOT_TOKEN
        chat_id: str | None = str(recipient.get("chat_id") or settings.TELEGRAM_CHAT_ID or "")

        if not bot_token:
            logger.warning(
                "telegram_send_skipped",
                reason="no bot token configured",
                listing_id=event.listing_id,
            )
            return DeliveryResult(
                channel=NotificationChannel.TELEGRAM,
                success=False,
                detail="no bot token configured",
            )

        if not chat_id:
            logger.warning(
                "telegram_send_skipped",
                reason="no chat id configured",
                listing_id=event.listing_id,
            )
            return DeliveryResult(
                channel=NotificationChannel.TELEGRAM,
                success=False,
                detail="no chat id configured",
            )

        url = f"{_BASE_URL}/bot{bot_token}/sendMessage"
        payload = {
            "chat_id": chat_id,
            "text": format_markdown(event),
            "parse_mode": "Markdown",
            "disable_web_page_preview": False,
        }

        try:
            client = self._get_client()
            resp = await client.post(url, json=payload)
            resp.raise_for_status()
            logger.info(
                "telegram_sent",
                listing_id=event.listing_id,
                chat_id=chat_id,
                status_code=resp.status_code,
            )
            return DeliveryResult(
                channel=NotificationChannel.TELEGRAM,
                success=True,
                detail=f"HTTP {resp.status_code}",
            )
        except httpx.TimeoutException as exc:
            logger.error(
                "telegram_timeout",
                listing_id=event.listing_id,
                error=str(exc),
            )
            return DeliveryResult(
                channel=NotificationChannel.TELEGRAM,
                success=False,
                detail=f"timeout: {exc}",
            )
        except httpx.HTTPStatusError as exc:
            logger.error(
                "telegram_http_error",
                listing_id=event.listing_id,
                status_code=exc.response.status_code,
                body=exc.response.text[:200],
            )
            return DeliveryResult(
                channel=NotificationChannel.TELEGRAM,
                success=False,
                detail=f"HTTP {exc.response.status_code}: {exc.response.text[:200]}",
            )
        except httpx.RequestError as exc:
            logger.error(
                "telegram_request_error",
                listing_id=event.listing_id,
                error=str(exc),
            )
            return DeliveryResult(
                channel=NotificationChannel.TELEGRAM,
                success=False,
                detail=f"request error: {exc}",
            )

    async def aclose(self) -> None:
        if self._client and not self._client.is_closed:
            await self._client.aclose()
