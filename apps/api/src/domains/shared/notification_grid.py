"""The notification grid, offered to the assistant's tools (ADR-406).

The grid's service lives in ``domains/notifications``, which already imports ``agents``
(the broadcast translator loads its prompt there, the notification stream watches its
session there). The assistant's tools, in ``agents``, read and switch the grid: importing
its service back would close a runtime import cycle the coupling ratchet forbids (F009),
and an import moved inside a function would only hide the edge. So the grid OFFERS its
door through this named port — the ``consultation_sink`` doctrine, as
``habits/usage_ports`` applies it: the boot installs the owner's door explicitly
(``infrastructure/startup/registries.py``) and refuses to start without it
(``assert_notification_grid_installed``).

A door nobody installed is an error, never a silence: a switch the assistant reports as
written was written, by the settings' own door.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Protocol
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from src.domains.shared.notification_events import (
    NotificationChannel,
    NotificationEvent,
    NotificationGroup,
)
from src.infrastructure.startup.errors import StartupCompletenessError


class GridRow(Protocol):
    """One row of the grid: an event, its section and its channels."""

    @property
    def event(self) -> NotificationEvent:
        """The event the row is about."""
        ...

    @property
    def group(self) -> NotificationGroup:
        """The grid's section it belongs to."""
        ...

    @property
    def push(self) -> bool:
        """Outside the app: devices, the iOS relay, ntfy, Telegram."""
        ...

    @property
    def toast(self) -> bool:
        """Inside the open app: a passing toast, on any page."""
        ...

    @property
    def banner(self) -> bool:
        """Inside the app: the banner under the header, until read."""
        ...

    @property
    def email(self) -> bool:
        """Outside the app: an e-mail from LIA's own mailbox, as the person set it."""
        ...


class Grid(Protocol):
    """The grid as the settings show it."""

    @property
    def events(self) -> Sequence[GridRow]:
        """Every event the account receives, in the grid's order."""
        ...

    @property
    def banner_enabled(self) -> bool:
        """Whether this instance offers the banner at all."""
        ...

    @property
    def email_available(self) -> bool:
        """Whether the e-mail channel is offered to this account now."""
        ...


class NotificationGridDoor(Protocol):
    """What the grid's owner offers: its read, its row lock and its switch."""

    async def grid(self, db: AsyncSession, user_id: UUID, *, superuser: bool) -> Grid:
        """Every event the account receives, with its channels.

        Args:
            db: The caller's session.
            user_id: The account.
            superuser: Whether it is an administrator's (who alone receives incidents).

        Returns:
            The grid, in its order.
        """
        ...

    async def lock(self, db: AsyncSession, user_id: UUID) -> None:
        """Hold the account's grid row, once it exists, until the caller commits.

        Args:
            db: The caller's session, inside its transaction.
            user_id: The account.
        """
        ...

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
        """Flip one channel of one event, as the settings do; the caller commits.

        Args:
            db: The caller's session.
            user_id: The account.
            event: The event switched.
            channel: The channel switched.
            enabled: The channel's new state.
            superuser: Whether it is an administrator's.
        """
        ...


@dataclass(slots=True)
class _Port:
    door: NotificationGridDoor | None = None


_PORT = _Port()


def install_notification_grid(door: NotificationGridDoor) -> None:
    """Install the grid's door (``notifications`` owns it; the boot installs it).

    Args:
        door: The door.
    """
    _PORT.door = door


def notification_grid() -> NotificationGridDoor:
    """The installed door.

    Returns:
        The grid's door.

    Raises:
        RuntimeError: Nobody installed it — never read as an empty grid.
    """
    if _PORT.door is None:
        raise RuntimeError("The notification grid's door is not installed")
    return _PORT.door


def assert_notification_grid_installed() -> None:
    """Refuse to boot with no door behind the assistant's grid tools (ADR-085).

    Raises:
        StartupCompletenessError: The door is not installed.
    """
    if _PORT.door is None:
        raise StartupCompletenessError("The notification grid's door is not installed")


__all__ = [
    "Grid",
    "GridRow",
    "NotificationGridDoor",
    "assert_notification_grid_installed",
    "install_notification_grid",
    "notification_grid",
]
