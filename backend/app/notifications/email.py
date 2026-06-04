"""Email notification provider — sends an HTML/plain multipart email via SMTP."""
from __future__ import annotations

import textwrap
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText

import aiosmtplib

from app.core.config import settings
from app.core.logging import get_logger
from app.domain.dto import DealEvent
from app.domain.enums import NotificationChannel
from app.notifications.formatting import format_html, format_plaintext, format_title
from app.ports.notifier import DeliveryResult, NotificationProvider

logger = get_logger(__name__)


class EmailProvider(NotificationProvider):
    """Delivers deal alerts as HTML emails (with plain-text fallback) via aiosmtplib.

    ``recipient`` must contain ``{"email": "user@example.com"}``.
    SMTP credentials are read from settings (SMTP_HOST, SMTP_PORT, SMTP_USER,
    SMTP_PASSWORD, SMTP_FROM, SMTP_TLS).
    """

    channel: NotificationChannel = NotificationChannel.EMAIL

    @property
    def is_enabled(self) -> bool:
        return bool(settings.SMTP_USER and settings.SMTP_PASSWORD)

    async def send(self, event: DealEvent, recipient: dict) -> DeliveryResult:
        to_address: str | None = recipient.get("email")
        if not to_address:
            logger.warning(
                "email_send_skipped",
                reason="no recipient email address",
                listing_id=event.listing_id,
            )
            return DeliveryResult(
                channel=NotificationChannel.EMAIL,
                success=False,
                detail="no recipient email address",
            )

        if not settings.SMTP_USER or not settings.SMTP_PASSWORD:
            logger.warning(
                "email_send_skipped",
                reason="SMTP credentials not configured",
                listing_id=event.listing_id,
            )
            return DeliveryResult(
                channel=NotificationChannel.EMAIL,
                success=False,
                detail="SMTP credentials not configured",
            )

        subject = format_title(event)
        plain_body = format_plaintext(event)
        html_body = format_html(event)

        msg = MIMEMultipart("alternative")
        msg["Subject"] = subject
        msg["From"] = settings.SMTP_FROM
        msg["To"] = to_address

        msg.attach(MIMEText(plain_body, "plain", "utf-8"))
        msg.attach(MIMEText(html_body, "html", "utf-8"))

        try:
            await aiosmtplib.send(
                msg,
                hostname=settings.SMTP_HOST,
                port=settings.SMTP_PORT,
                username=settings.SMTP_USER,
                password=settings.SMTP_PASSWORD,
                start_tls=settings.SMTP_TLS,
            )
            logger.info(
                "email_sent",
                listing_id=event.listing_id,
                to=to_address,
                subject=subject,
            )
            return DeliveryResult(
                channel=NotificationChannel.EMAIL,
                success=True,
                detail=f"delivered to {to_address}",
            )
        except aiosmtplib.SMTPConnectError as exc:
            logger.error(
                "email_smtp_connect_error",
                listing_id=event.listing_id,
                host=settings.SMTP_HOST,
                port=settings.SMTP_PORT,
                error=str(exc),
            )
            return DeliveryResult(
                channel=NotificationChannel.EMAIL,
                success=False,
                detail=f"SMTP connect error: {exc}",
            )
        except aiosmtplib.SMTPAuthenticationError as exc:
            logger.error(
                "email_smtp_auth_error",
                listing_id=event.listing_id,
                error=str(exc),
            )
            return DeliveryResult(
                channel=NotificationChannel.EMAIL,
                success=False,
                detail=f"SMTP auth error: {exc}",
            )
        except aiosmtplib.SMTPException as exc:
            logger.error(
                "email_smtp_error",
                listing_id=event.listing_id,
                error=str(exc),
            )
            return DeliveryResult(
                channel=NotificationChannel.EMAIL,
                success=False,
                detail=f"SMTP error: {exc}",
            )
        except OSError as exc:
            # Catch network-level errors (e.g. connection refused)
            logger.error(
                "email_network_error",
                listing_id=event.listing_id,
                error=str(exc),
            )
            return DeliveryResult(
                channel=NotificationChannel.EMAIL,
                success=False,
                detail=f"network error: {exc}",
            )

    async def aclose(self) -> None:
        # aiosmtplib.send() opens and closes its own connection per call; nothing to clean up.
        return None
