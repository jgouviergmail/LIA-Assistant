"""The per-event notification channels of an account (ADR-406).

Always mounted: every account receives notifications, whatever the instance offers. A
switch is ONE channel of ONE event per request, merged atomically server-side, so a
phone and a computer flipping two switches at the same instant never undo each other.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.dependencies import get_db
from src.core.session_dependencies import get_current_active_session
from src.domains.notifications.preference_service import NotificationPreferenceService
from src.domains.notifications.preferences_schemas import (
    EventChannelsView,
    NotificationChannelUpdate,
    NotificationPreferencesView,
)
from src.domains.users.models import User

router = APIRouter(prefix="/notifications/preferences", tags=["notifications"])


@router.get(
    "",
    response_model=NotificationPreferencesView,
    summary="The account's notification channels, per event",
)
async def get_notification_preferences(
    current_user: User = Depends(get_current_active_session),
    db: AsyncSession = Depends(get_db),
) -> NotificationPreferencesView:
    """Every event the account can receive, with its push, toast and banner switches."""
    return await NotificationPreferenceService(db).grid(
        current_user.id, superuser=current_user.is_superuser
    )


@router.patch(
    "",
    response_model=EventChannelsView,
    summary="Switch one channel of one event",
)
async def update_notification_channel(
    request: NotificationChannelUpdate,
    current_user: User = Depends(get_current_active_session),
    db: AsyncSession = Depends(get_db),
) -> EventChannelsView:
    """Flip one switch; the answer is the event's row as stored."""
    row = await NotificationPreferenceService(db).switch(
        current_user.id, request, superuser=current_user.is_superuser
    )
    await db.commit()
    return row


__all__ = ["router"]
