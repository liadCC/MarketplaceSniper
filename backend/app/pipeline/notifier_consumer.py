"""deal_events consumer — delivers alerts across the user's channels.

Separate consumer group from SSE so durable notification delivery and ephemeral live
feed scale independently. Decrypts per-user credentials just-in-time; records per-channel
delivery status back onto the Alert for the UI.
"""
from __future__ import annotations

import asyncio
import os
import signal
import socket
from datetime import UTC, datetime

from sqlalchemy import select

from app.core.config import settings
from app.core.crypto import get_cipher
from app.core.database import AsyncSessionLocal
from app.core.logging import get_logger, setup_logging
from app.core.streams import StreamBus
from app.domain.dto import DealEvent
from app.models.alert import Alert
from app.models.user import User
from app.notifications.dispatcher import NotificationDispatcher

logger = get_logger(__name__)


def _build_recipients(user: User, channels: list[str]) -> dict[str, dict]:
    """Resolve per-channel recipient/credentials, decrypting stored secrets."""
    prefs = user.notification_prefs or {}
    cipher = get_cipher()
    recipients: dict[str, dict] = {}
    for channel in channels:
        cfg = prefs.get(channel, {})
        creds: dict = {}
        if cfg.get("credentials"):
            try:
                creds = cipher.decrypt_dict(cfg["credentials"])
            except Exception:  # pragma: no cover - corrupt/rotated key
                logger.warning("credential_decrypt_failed", user_id=user.id, channel=channel)
        if channel == "email" and "email" not in creds:
            creds["email"] = user.email
        recipients[channel] = creds
    return recipients


class NotifierConsumer:
    def __init__(self) -> None:
        self.bus = StreamBus()
        self.dispatcher = NotificationDispatcher()
        self.consumer = f"notifier-{socket.gethostname()}-{os.getpid()}"
        self._stop = asyncio.Event()

    async def _handle(self, fields: dict) -> None:
        event = DealEvent.model_validate_json(fields["data"])
        async with AsyncSessionLocal() as db:
            user = await db.get(User, event.user_id)
            if user is None or not user.is_active:
                return
            recipients = _build_recipients(user, event.channels)
            status = await self.dispatcher.dispatch(event, recipients)

            # Record delivery outcome on the matching alert.
            alert = (
                await db.execute(
                    select(Alert).where(
                        Alert.user_id == event.user_id,
                        Alert.listing_id == event.listing_id,
                        Alert.search_id == event.search_id,
                    )
                )
            ).scalar_one_or_none()
            if alert is not None:
                alert.delivery_status = status
                alert.sent_at = datetime.now(UTC)
            await db.commit()
        logger.info("alert_dispatched", user_id=event.user_id, status=status)

    async def run(self) -> None:
        logger.info("notifier_started", consumer=self.consumer)
        stream, group = settings.STREAM_DEAL_EVENTS, settings.GROUP_NOTIFIER
        await self.bus.ensure_group(stream, group)
        async for message_id, fields in self.bus.consume(stream, group, self.consumer):
            if self._stop.is_set():
                break
            try:
                await self._handle(fields)
            except Exception:
                logger.exception("notifier_message_failed", message_id=message_id)
            finally:
                await self.bus.ack(stream, group, message_id)
        await self.dispatcher.aclose()
        logger.info("notifier_stopped")

    def request_stop(self) -> None:
        self._stop.set()


async def main() -> None:
    setup_logging()
    consumer = NotifierConsumer()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGTERM, signal.SIGINT):
        loop.add_signal_handler(sig, consumer.request_stop)
    await consumer.run()


if __name__ == "__main__":
    asyncio.run(main())
