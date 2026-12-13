"""The grid of per-event channels, as a person reads and switches it (ADR-406).

Shared by the settings routes and the assistant's tools, so both offer the same events
in the same order and refuse the same switches.
"""

from __future__ import annotations

from collections.abc import Mapping
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.exceptions import raise_invalid_input
from src.domains.notifications.preference_repository import NotificationPreferenceRepository
from src.domains.notifications.preferences import choice_from
from src.domains.notifications.preferences_schemas import (
    EventChannelsView,
    NotificationChannelUpdate,
    NotificationPreferencesView,
)
from src.domains.shared.notification_events import EVENT_SPECS, NotificationEvent


def _row(event: NotificationEvent, overrides: Mapping[str, object]) -> EventChannelsView:
    choice = choice_from(overrides, event)
    return EventChannelsView(
        event=event,
        group=EVENT_SPECS[event].group,
        push=choice.push,
        toast=choice.toast,
        banner=choice.banner,
    )


def _offered(event: NotificationEvent, superuser: bool) -> bool:
    return superuser or not EVENT_SPECS[event].superuser_only


class NotificationPreferenceService:
    """Read and switch an account's per-event channels."""

    def __init__(self, db: AsyncSession) -> None:
        """Bind the service to a session.

        Args:
            db: The session to read and write with.
        """
        self.repository = NotificationPreferenceRepository(db)

    async def grid(self, user_id: UUID, *, superuser: bool) -> NotificationPreferencesView:
        """Every event the account can receive, with its three channels.

        Args:
            user_id: The account.
            superuser: Whether it is an administrator's (who alone receives incidents).

        Returns:
            The grid, in its order.
        """
        overrides = await self.repository.overrides_for(user_id)
        return NotificationPreferencesView(
            events=[_row(event, overrides) for event in EVENT_SPECS if _offered(event, superuser)],
            banner_enabled=settings.notification_banner_enabled,
        )

    async def switch(
        self, user_id: UUID, update: NotificationChannelUpdate, *, superuser: bool
    ) -> EventChannelsView:
        """Flip one channel of one event; the caller commits.

        Args:
            user_id: The account.
            update: The switch.
            superuser: Whether it is an administrator's.

        Returns:
            The event's row after the switch.

        Raises:
            ValidationError: The event is one this account never receives.
        """
        if not _offered(update.event, superuser):
            raise_invalid_input(
                "This notification is not offered to this account", event=update.event.value
            )
        overrides = await self.repository.set_channel(
            user_id, update.event, update.channel, update.enabled
        )
        return _row(update.event, overrides)


__all__ = ["NotificationPreferenceService"]
