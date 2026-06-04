"""NotificationDispatcher — fan-out engine that delivers a DealEvent to every channel.

Design decisions
----------------
* Concurrency: asyncio.gather(return_exceptions=True) so one provider's network failure
  never blocks another channel from delivering.
* Isolation: each dispatch() call builds fresh providers for the channels in the event,
  so there is no shared mutable state between concurrent dispatches.
* Lifecycle: aclose() closes any long-lived provider clients (e.g. httpx.AsyncClient).
* Priorities: prioritize() is a lightweight pure helper the caller can inspect before
  deciding whether to put the event on an expedited path.
"""
from __future__ import annotations

import asyncio
from typing import Any

from app.core.logging import get_logger
from app.domain.dto import DealEvent
from app.domain.enums import AlertType, NotificationChannel
from app.notifications.factory import build_provider
from app.ports.notifier import DeliveryResult, NotificationProvider

logger = get_logger(__name__)


class NotificationDispatcher:
    """Fan-out a DealEvent across every channel listed in the event.

    Typical lifecycle (in an arq worker or FastAPI lifespan):

        dispatcher = NotificationDispatcher()
        status = await dispatcher.dispatch(event, recipients)
        ...
        await dispatcher.aclose()
    """

    def __init__(self) -> None:
        # Providers that survive across dispatch() calls (for connection-pool reuse).
        # Keyed by NotificationChannel so we create at most one instance per channel.
        self._providers: dict[NotificationChannel, NotificationProvider] = {}

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    async def dispatch(
        self,
        event: DealEvent,
        recipients: dict[str, dict],
    ) -> dict[str, str]:
        """Deliver *event* to every channel it requests, concurrently.

        Parameters
        ----------
        event:
            The DealEvent whose ``channels`` list drives which providers are called.
        recipients:
            Mapping from channel *value* (e.g. ``"discord"``) to a per-user credential
            dict (already decrypted by the caller).  A channel not present in the map
            will use an empty ``{}`` dict, causing the provider to fall back to global
            settings or return a graceful failure.

        Returns
        -------
        dict[str, str]
            ``{channel_value: "sent" | "failed: <reason>"}`` for every channel in the
            event.  Suitable for storing in ``Alert.delivery_status``.
        """
        channels_to_send: list[NotificationChannel] = []
        for ch_value in event.channels:
            try:
                channels_to_send.append(NotificationChannel(ch_value))
            except ValueError:
                logger.warning(
                    "dispatch_unknown_channel",
                    channel=ch_value,
                    listing_id=event.listing_id,
                )

        if not channels_to_send:
            logger.info(
                "dispatch_no_channels",
                listing_id=event.listing_id,
                user_id=event.user_id,
            )
            return {}

        # Build or reuse providers.
        tasks: list[tuple[NotificationChannel, Any]] = []
        for channel in channels_to_send:
            provider = self._get_or_build_provider(channel)
            if provider is None:
                logger.warning(
                    "dispatch_no_provider",
                    channel=channel.value,
                    listing_id=event.listing_id,
                )
                tasks.append((channel, None))
                continue
            recipient = recipients.get(channel.value, {})
            coro = provider.send(event, recipient)
            tasks.append((channel, coro))

        # Run all coroutines concurrently; exceptions are captured, not raised.
        coros = [t[1] for t in tasks if t[1] is not None]
        none_channels = [t[0] for t in tasks if t[1] is None]
        results_raw: list[DeliveryResult | BaseException] = []

        if coros:
            gathered: list[Any] = await asyncio.gather(*coros, return_exceptions=True)
            results_raw = gathered  # type: ignore[assignment]

        # Build the status map.
        status: dict[str, str] = {}
        result_iter = iter(results_raw)

        for channel, coro in tasks:
            if coro is None:
                status[channel.value] = "failed: no provider available"
                logger.error(
                    "dispatch_provider_missing",
                    channel=channel.value,
                    listing_id=event.listing_id,
                )
                continue

            outcome = next(result_iter)

            if isinstance(outcome, BaseException):
                reason = f"{type(outcome).__name__}: {outcome}"
                status[channel.value] = f"failed: {reason}"
                logger.error(
                    "dispatch_provider_exception",
                    channel=channel.value,
                    listing_id=event.listing_id,
                    error=reason,
                )
            else:
                result: DeliveryResult = outcome
                if result.success:
                    status[channel.value] = "sent"
                    logger.info(
                        "dispatch_channel_sent",
                        channel=channel.value,
                        listing_id=event.listing_id,
                        user_id=event.user_id,
                        detail=result.detail,
                    )
                else:
                    detail = result.detail or "unknown failure"
                    status[channel.value] = f"failed: {detail}"
                    logger.warning(
                        "dispatch_channel_failed",
                        channel=channel.value,
                        listing_id=event.listing_id,
                        user_id=event.user_id,
                        detail=detail,
                    )

        logger.info(
            "dispatch_complete",
            listing_id=event.listing_id,
            user_id=event.user_id,
            alert_type=event.alert_type,
            status=status,
        )
        return status

    async def aclose(self) -> None:
        """Close all provider clients (e.g. httpx connection pools)."""
        close_coros = [p.aclose() for p in self._providers.values()]
        if close_coros:
            await asyncio.gather(*close_coros, return_exceptions=True)
        self._providers.clear()

    # ------------------------------------------------------------------
    # Helper
    # ------------------------------------------------------------------

    def prioritize(self, event: DealEvent) -> bool:
        """Return True if this event warrants expedited delivery.

        Callers may use this to route the event onto a high-priority queue, send
        it via a faster channel first, or skip rate-limiting back-off.
        """
        return event.alert_type == AlertType.HIGH_VALUE_DEAL.value

    # ------------------------------------------------------------------
    # Internal
    # ------------------------------------------------------------------

    def _get_or_build_provider(
        self, channel: NotificationChannel
    ) -> NotificationProvider | None:
        """Return a cached provider for *channel*, building one if necessary."""
        if channel not in self._providers:
            provider = build_provider(channel)
            if provider is None:
                return None
            self._providers[channel] = provider
        return self._providers[channel]
