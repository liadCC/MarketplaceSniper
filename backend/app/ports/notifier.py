"""Notification provider port — one adapter per channel (Discord, Telegram, ...)."""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass

from app.domain.dto import DealEvent
from app.domain.enums import NotificationChannel


@dataclass(slots=True)
class DeliveryResult:
    channel: NotificationChannel
    success: bool
    detail: str | None = None


class NotificationProvider(ABC):
    """Sends a deal alert through one channel.

    Adapters receive resolved, per-user credentials at construction time so the
    dispatcher can build the right provider set for each recipient.
    """

    channel: NotificationChannel

    @abstractmethod
    async def send(self, event: DealEvent, recipient: dict) -> DeliveryResult:
        """Deliver an alert. ``recipient`` carries channel-specific routing/creds
        (e.g. chat id, email address, webhook url)."""
        raise NotImplementedError

    @property
    def is_enabled(self) -> bool:
        return True

    async def aclose(self) -> None:
        return None
