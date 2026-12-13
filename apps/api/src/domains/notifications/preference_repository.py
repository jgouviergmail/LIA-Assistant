"""The per-event channel preferences of an account, read and switched (ADR-406)."""

from __future__ import annotations

from typing import Any
from uuid import UUID

from sqlalchemy import Boolean, String, func, literal, select
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.repository import BaseRepository
from src.domains.notifications.models import NotificationPreference
from src.domains.shared.notification_events import NotificationChannel, NotificationEvent


class NotificationPreferenceRepository(BaseRepository[NotificationPreference]):
    """One row per account, holding only the switches the person changed."""

    def __init__(self, db: AsyncSession) -> None:
        """Bind the repository to a session.

        Args:
            db: The session to read and write with.
        """
        super().__init__(db, NotificationPreference)

    async def overrides_for(self, user_id: UUID) -> dict[str, Any]:
        """What the account switched, ``{event: {channel: bool}}``.

        Args:
            user_id: The account.

        Returns:
            The stored overrides; an empty object when the account never switched one.
        """
        stored = await self.db.scalar(
            select(NotificationPreference.overrides).where(
                NotificationPreference.user_id == user_id
            )
        )
        return dict(stored) if isinstance(stored, dict) else {}

    async def lock_for(self, user_id: UUID) -> None:
        """Hold the account's row, once it exists, until the caller's transaction ends.

        A compare-and-set reads the grid under this lock, so a switch the settings write
        meanwhile waits for it rather than slipping between the read and the write.

        Args:
            user_id: The account.
        """
        await self.db.scalar(
            select(NotificationPreference.id)
            .where(NotificationPreference.user_id == user_id)
            .with_for_update()
        )

    async def set_channel(
        self,
        user_id: UUID,
        event: NotificationEvent,
        channel: NotificationChannel,
        enabled: bool,
    ) -> dict[str, Any]:
        """Switch one channel of one event, in ONE atomic statement.

        The new value is merged into the stored object by the server, under the row
        lock its upsert takes: two switches flipped at the same instant — two tabs, a
        phone and a computer — both survive, where a read then a write in Python would
        keep only the last one (lost update). Nothing else of the object is touched.

        Args:
            user_id: The account.
            event: The event switched.
            channel: The channel switched.
            enabled: Its new state.

        Returns:
            The account's overrides as stored after the switch.
        """
        table = NotificationPreference.__table__
        # Each value bound once, typed, where it is used (ADR-305).
        switch = func.jsonb_build_object(literal(channel.value, String), literal(enabled, Boolean))
        stored_event = func.coalesce(
            table.c.overrides.op("->", return_type=JSONB)(literal(event.value, String)),
            func.jsonb_build_object(),
        )
        merged = table.c.overrides.op("||", return_type=JSONB)(
            func.jsonb_build_object(
                literal(event.value, String), stored_event.op("||", return_type=JSONB)(switch)
            )
        )
        statement = (
            pg_insert(NotificationPreference)
            .values(user_id=user_id, overrides={event.value: {channel.value: enabled}})
            .on_conflict_do_update(
                index_elements=[NotificationPreference.user_id],
                set_={"overrides": merged, "updated_at": func.now()},
            )
            .returning(NotificationPreference.overrides)
        )
        stored = (await self.db.execute(statement)).scalar_one()
        return dict(stored)


__all__ = ["NotificationPreferenceRepository"]
