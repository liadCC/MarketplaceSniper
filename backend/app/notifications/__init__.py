"""Notification engine — multi-channel deal-alert delivery.

Public surface
--------------
Dispatcher
    Fan-out engine; the main entry point for callers.

Factory helpers
    build_provider, build_providers — construct provider instances by channel.

Providers
    DiscordProvider, TelegramProvider, EmailProvider, PushProvider —
    concrete NotificationProvider implementations.

Formatting
    format_title, format_plaintext, format_markdown, format_html, discord_embed —
    pure helpers that render a DealEvent into channel-appropriate content.
"""
from __future__ import annotations

# Dispatcher (primary entry point)
from app.notifications.dispatcher import NotificationDispatcher

# Factory
from app.notifications.factory import build_provider, build_providers

# Concrete providers
from app.notifications.discord import DiscordProvider
from app.notifications.email import EmailProvider
from app.notifications.push import PushProvider
from app.notifications.telegram import TelegramProvider

# Formatting helpers
from app.notifications.formatting import (
    discord_embed,
    format_html,
    format_markdown,
    format_plaintext,
    format_title,
)

__all__ = [
    # Dispatcher
    "NotificationDispatcher",
    # Factory
    "build_provider",
    "build_providers",
    # Providers
    "DiscordProvider",
    "EmailProvider",
    "PushProvider",
    "TelegramProvider",
    # Formatting
    "discord_embed",
    "format_html",
    "format_markdown",
    "format_plaintext",
    "format_title",
]
