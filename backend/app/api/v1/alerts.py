"""Alert history + notification-preference endpoints."""
from __future__ import annotations

from fastapi import APIRouter, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.core.crypto import get_cipher
from app.core.dependencies import CurrentUser, DBSession
from app.models.alert import Alert
from app.models.listing import Listing
from app.schemas.alert import AlertRead
from app.schemas.user import NotificationPrefs, NotificationPrefsUpdate
from app.services import listing_service

router = APIRouter(prefix="/alerts", tags=["alerts"])


@router.get("", response_model=list[AlertRead])
async def list_alerts(
    current_user: CurrentUser, db: DBSession, unread_only: bool = False, limit: int = 50
) -> list[AlertRead]:
    stmt = (
        select(Alert)
        .where(Alert.user_id == current_user.id)
        .order_by(Alert.created_at.desc())
        .limit(limit)
    )
    if unread_only:
        stmt = stmt.where(Alert.is_read.is_(False))
    alerts = (await db.execute(stmt)).scalars().all()

    out: list[AlertRead] = []
    for a in alerts:
        listing = await db.execute(
            select(Listing)
            .where(Listing.id == a.listing_id)
            .options(selectinload(Listing.intelligence))
        )
        listing_row = listing.scalar_one_or_none()
        out.append(
            AlertRead(
                id=a.id,
                alert_type=a.alert_type,
                channels=a.channels or [],
                delivery_status=a.delivery_status or {},
                sent_at=a.sent_at,
                is_read=a.is_read,
                created_at=a.created_at,
                listing=listing_service.to_read(listing_row) if listing_row else None,
            )
        )
    return out


@router.put("/{alert_id}/read", status_code=204, response_model=None)
async def mark_read(alert_id: int, current_user: CurrentUser, db: DBSession) -> None:
    alert = await db.get(Alert, alert_id)
    if alert is None or alert.user_id != current_user.id:
        raise HTTPException(status_code=404, detail="Alert not found")
    alert.is_read = True


@router.get("/preferences", response_model=NotificationPrefs)
async def get_preferences(current_user: CurrentUser) -> NotificationPrefs:
    prefs = current_user.notification_prefs or {}
    # Project stored prefs; never return raw credentials, only is_configured flags.
    out = NotificationPrefs()
    for channel in ("discord", "telegram", "email", "push", "desktop"):
        cfg = prefs.get(channel, {})
        section = getattr(out, channel)
        section.enabled = bool(cfg.get("enabled", False))
        section.is_configured = bool(cfg.get("credentials"))
    return out


@router.put("/preferences", response_model=NotificationPrefs)
async def update_preferences(
    update: NotificationPrefsUpdate, current_user: CurrentUser, db: DBSession
) -> NotificationPrefs:
    prefs = dict(current_user.notification_prefs or {})
    channel = update.channel.value
    section = dict(prefs.get(channel, {}))
    section["enabled"] = update.enabled
    if update.credentials is not None:
        # Encrypt credentials at rest (ARCHITECTURE §1.10).
        section["credentials"] = get_cipher().encrypt_dict(update.credentials)
    prefs[channel] = section
    current_user.notification_prefs = prefs
    db.add(current_user)

    out = NotificationPrefs()
    for ch in ("discord", "telegram", "email", "push", "desktop"):
        cfg = prefs.get(ch, {})
        sec = getattr(out, ch)
        sec.enabled = bool(cfg.get("enabled", False))
        sec.is_configured = bool(cfg.get("credentials"))
    return out
