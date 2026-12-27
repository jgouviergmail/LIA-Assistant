"""The grid's door for the assistant's tools: the settings' own service (ADR-406).

``agents`` cannot import this domain (it imports ``agents``: F009), so the boot installs
this door into ``domains/shared/notification_grid`` and the tools read and switch the
grid through it — the same service, the same rows and the same refusals as the
settings screen.
"""

from __future__ import annotations

from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from src.domains.notifications.preference_repository import NotificationPreferenceRepository
from src.domains.notifications.preference_service import NotificationPreferenceService
from src.domains.notifications.preferences_schemas import (
    NotificationChannelUpdate,
    NotificationPreferencesView,
)
from src.domains.shared.notification_events import NotificationChannel, NotificationEvent


class AssistantGridDoor:
    """The settings' grid service, behind the shared port."""

    async def grid(
        self, db: AsyncSession, user_id: UUID, *, superuser: bool
    ) -> NotificationPreferencesView:
        """Every event the account receives, with its channels.

        Args:
            db: The caller's session.
            user_id: The account.
            superuser: Whether it is an administrator's.

        Returns:
            The grid the settings show.
        """
        return await NotificationPreferenceService(db).grid(user_id, superuser=superuser)

    async def lock(self, db: AsyncSession, user_id: UUID) -> None:
        """Hold the account's grid row, once it exists, until the caller commits.

        Args:
            db: The caller's session, inside its transaction.
            user_id: The account.
        """
        await NotificationPreferenceRepository(db).lock_for(user_id)

    async def switch(
        self,
        db: AsyncSession,
        user_id: UUID,
        *,
        event: NotificationEvent,
        channel: NotificationChannel,
        enabled: bool,
        superuser: bool,
    ) -> None:
        """Flip one channel of one event through the settings' own door.

        Args:
            db: The caller's session.
            user_id: The account.
            event: The event switched.
            channel: The channel switched.
            enabled: The channel's new state.
            superuser: Whether it is an administrator's.

        Raises:
            ValidationError: The event is one this account never receives, or the e-mail
                is switched on for an account with no active mailbox for LIA.
        """
        await NotificationPreferenceService(db).switch(
            user_id,
            NotificationChannelUpdate(event=event, channel=channel, enabled=enabled),
            superuser=superuser,
        )


__all__ = ["AssistantGridDoor"]
