"""Push notification provider — pluggable seam for FCM/APNs or a generic push endpoint.

Sends a JSON payload to a per-recipient ``push_url`` webhook.  If no endpoint is
configured the provider returns a graceful failure rather than raising, keeping the
dispatcher's gather() from blowing up.
"""
from __future__ import annotations

import httpx

from app.core.logging import get_logger
from app.domain.dto import DealEvent
from app.domain.enums import NotificationChannel
from app.notifications.formatting import format_title, format_plaintext
from app.ports.notifier import DeliveryResult, NotificationProvider

logger = get_logger(__name__)

_TIMEOUT = httpx.Timeout(10.0, connect=5.0)


class PushProvider(NotificationProvider):
    """Delivers deal alerts to a push endpoint (webhook / FCM relay / APNs bridge).

    ``recipient`` must contain ``{"push_url": "https://..."}`` pointing to an endpoint
    that accepts a JSON body.  When the key is absent the provider returns
    ``success=False`` without raising so the dispatcher can continue processing other
    channels.

    Future integrations (native FCM, APNs) can subclass or replace this provider;
    the dispatcher only depends on the ``NotificationProvider`` ABC.
    """

    channel: NotificationChannel = NotificationChannel.PUSH

    def __init__(self) -> None:
        self._client: httpx.AsyncClient | None = None

    def _get_client(self) -> httpx.AsyncClient:
        if self._client is None or self._client.is_closed:
            self._client = httpx.AsyncClient(timeout=_TIMEOUT)
        return self._client

    @property
    def is_enabled(self) -> bool:
        # Push is always structurally available; whether it can actually deliver
        # depends on the per-recipient push_url provided at send() time.
        return True

    async def send(self, event: DealEvent, recipient: dict) -> DeliveryResult:
        push_url: str | None = recipient.get("push_url")

        if not push_url:
            logger.info(
                "push_send_skipped",
                reason="push endpoint not configured",
                listing_id=event.listing_id,
                user_id=event.user_id,
            )
            return DeliveryResult(
                channel=NotificationChannel.PUSH,
                success=False,
                detail="push endpoint not configured",
            )

        payload: dict = {
            "title": format_title(event),
            "body": format_plaintext(event),
            "listing_id": event.listing_id,
            "search_id": event.search_id,
            "user_id": event.user_id,
            "url": event.url,
            "deal_score": event.deal_score,
            "scam_probability": event.scam_probability,
            "alert_type": event.alert_type,
            "marketplace": event.marketplace.value,
            "price": str(event.price),
            "currency": event.currency,
            "created_at": event.created_at.isoformat(),
        }

        try:
            client = self._get_client()
            resp = await client.post(push_url, json=payload)
            resp.raise_for_status()
            logger.info(
                "push_sent",
                listing_id=event.listing_id,
                push_url=push_url,
                status_code=resp.status_code,
            )
            return DeliveryResult(
                channel=NotificationChannel.PUSH,
                success=True,
                detail=f"HTTP {resp.status_code}",
            )
        except httpx.TimeoutException as exc:
            logger.error(
                "push_timeout",
                listing_id=event.listing_id,
                push_url=push_url,
                error=str(exc),
            )
            return DeliveryResult(
                channel=NotificationChannel.PUSH,
                success=False,
                detail=f"timeout: {exc}",
            )
        except httpx.HTTPStatusError as exc:
            logger.error(
                "push_http_error",
                listing_id=event.listing_id,
                push_url=push_url,
                status_code=exc.response.status_code,
                body=exc.response.text[:200],
            )
            return DeliveryResult(
                channel=NotificationChannel.PUSH,
                success=False,
                detail=f"HTTP {exc.response.status_code}: {exc.response.text[:200]}",
            )
        except httpx.RequestError as exc:
            logger.error(
                "push_request_error",
                listing_id=event.listing_id,
                push_url=push_url,
                error=str(exc),
            )
            return DeliveryResult(
                channel=NotificationChannel.PUSH,
                success=False,
                detail=f"request error: {exc}",
            )

    async def aclose(self) -> None:
        if self._client and not self._client.is_closed:
            await self._client.aclose()
