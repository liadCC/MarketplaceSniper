"""Provider factory — maps NotificationChannel values to concrete provider instances.

Centralising construction here means the dispatcher (and any future callers) never
import concrete provider classes directly, making it trivial to swap or add providers.
"""
from __future__ import annotations

from app.core.logging import get_logger
from app.domain.enums import NotificationChannel
from app.ports.notifier import NotificationProvider

logger = get_logger(__name__)


def build_provider(channel: NotificationChannel) -> NotificationProvider | None:
    """Construct and return the provider for *channel*, or ``None`` for unknown channels.

    Imports are deferred inside the function to avoid circular-import issues and to
    keep the module usable even if one provider's dependency is missing.
    """
    if channel == NotificationChannel.DISCORD:
        from app.notifications.discord import DiscordProvider
        return DiscordProvider()

    if channel == NotificationChannel.TELEGRAM:
        from app.notifications.telegram import TelegramProvider
        return TelegramProvider()

    if channel == NotificationChannel.EMAIL:
        from app.notifications.email import EmailProvider
        return EmailProvider()

    if channel == NotificationChannel.PUSH:
        from app.notifications.push import PushProvider
        return PushProvider()

    # DESKTOP and any future channels not yet wired up.
    logger.warning(
        "build_provider_unknown_channel",
        channel=channel.value,
    )
    return None


def build_providers(channels: list[NotificationChannel]) -> list[NotificationProvider]:
    """Return a list of constructed providers for every known *channel* in the list.

    Channels that map to ``None`` (unknown/unimplemented) are silently skipped so
    callers get a clean list without None-guards.
    """
    providers: list[NotificationProvider] = []
    for channel in channels:
        provider = build_provider(channel)
        if provider is not None:
            providers.append(provider)
    return providers
