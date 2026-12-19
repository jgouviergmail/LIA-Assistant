"""The feed's entries (ADR-422): when each card was first met, and whether it was removed.

Every statement names the account: one account never reads, removes or purges another's
entries. Registering is idempotent — ``ON CONFLICT DO NOTHING`` keeps the FIRST date an update
met a card, so two concurrent updates never date one card twice — and a reader always reads the
dates back from the table rather than trusting its own instant.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Final
from uuid import UUID, uuid4

from sqlalchemy import ColumnElement, CursorResult, delete, func, select, tuple_, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.repository import BaseRepository
from src.domains.feed.constants import FeedKind
from src.domains.feed.models import FeedEntry
from src.domains.feed.schemas import FeedEntryRef

#: Rows per INSERT and keys per IN list: far under asyncpg's 32 767 bound parameters.
_CHUNK: Final = 1000

EntryKey = tuple[FeedKind, str]


@dataclass(frozen=True, slots=True)
class EntryState:
    """When an update first met a card, and when the person removed it (None while shown)."""

    added_at: datetime
    dismissed_at: datetime | None


def _chunks(keys: Sequence[EntryKey]) -> list[Sequence[EntryKey]]:
    return [keys[start : start + _CHUNK] for start in range(0, len(keys), _CHUNK)]


class FeedEntryRepository(BaseRepository[FeedEntry]):
    """Reads and writes of one account's feed entries."""

    def __init__(self, db: AsyncSession) -> None:
        """Bind the repository to the caller's session (the caller commits)."""
        super().__init__(db, FeedEntry)

    async def register(self, user_id: UUID, keys: Sequence[EntryKey], at: datetime) -> None:
        """Register the cards an update met, dated ``at`` — a card already met keeps its date.

        Args:
            user_id: The account.
            keys: The cards' kinds and occurrence keys.
            at: The update's instant (UTC).
        """
        # One canonical order for every writer: two updates inserting the same keys take their
        # row locks in the same order, so they never deadlock (measured: two updates registering
        # one pair of keys in opposite orders deadlocked on the unique index).
        unique = sorted(set(keys), key=lambda key: (key[0].value, key[1]))
        for chunk in _chunks(unique):
            await self.db.execute(
                pg_insert(FeedEntry)
                .values(
                    [
                        {
                            "id": uuid4(),
                            "user_id": user_id,
                            "kind": kind.value,
                            "item_key": item_key,
                            "added_at": at,
                        }
                        for kind, item_key in chunk
                    ]
                )
                .on_conflict_do_nothing(constraint="uq_feed_entries_item")
            )

    async def states(self, user_id: UUID, keys: Sequence[EntryKey]) -> dict[EntryKey, EntryState]:
        """The entries of these cards, as the table holds them.

        Args:
            user_id: The account.
            keys: The cards asked about.

        Returns:
            Each registered card's dates; a card never met is absent.
        """
        found: dict[EntryKey, EntryState] = {}
        for chunk in _chunks(list(dict.fromkeys(keys))):
            rows = await self.db.execute(
                select(
                    FeedEntry.kind, FeedEntry.item_key, FeedEntry.added_at, FeedEntry.dismissed_at
                ).where(
                    FeedEntry.user_id == user_id,
                    tuple_(FeedEntry.kind, FeedEntry.item_key).in_(
                        [(kind.value, item_key) for kind, item_key in chunk]
                    ),
                )
            )
            for kind, item_key, added_at, dismissed_at in rows.all():
                found[(FeedKind(kind), item_key)] = EntryState(added_at, dismissed_at)
        return found

    async def dismiss(self, user_id: UUID, ref: FeedEntryRef, at: datetime) -> bool:
        """Remove a card from the person's feed; a second removal keeps the first date.

        Args:
            user_id: The account.
            ref: The card.
            at: The instant of the removal (UTC).

        Returns:
            Whether the account's feed holds this card.
        """
        result = await self.db.execute(
            update(FeedEntry)
            .where(*self._of(user_id, ref))
            .values(dismissed_at=func.coalesce(FeedEntry.dismissed_at, at))
        )
        return _touched(result)

    async def restore(self, user_id: UUID, ref: FeedEntryRef) -> bool:
        """Bring a removed card back into the person's feed.

        Args:
            user_id: The account.
            ref: The card.

        Returns:
            Whether the account's feed holds this card.
        """
        result = await self.db.execute(
            update(FeedEntry).where(*self._of(user_id, ref)).values(dismissed_at=None)
        )
        return _touched(result)

    async def dismissed_keys(self, user_id: UUID) -> set[EntryKey]:
        """The cards the person removed and the table still remembers.

        Args:
            user_id: The account.

        Returns:
            Their kinds and occurrence keys.
        """
        rows = await self.db.execute(
            select(FeedEntry.kind, FeedEntry.item_key).where(
                FeedEntry.user_id == user_id, FeedEntry.dismissed_at.is_not(None)
            )
        )
        return {(FeedKind(kind), item_key) for kind, item_key in rows.all()}

    async def purge_before(self, user_id: UUID, cutoff: datetime) -> int:
        """Forget the account's cards first met before ``cutoff``.

        Args:
            user_id: The account.
            cutoff: The oldest date kept (UTC).

        Returns:
            How many entries were forgotten.
        """
        result = await self.db.execute(
            delete(FeedEntry).where(FeedEntry.user_id == user_id, FeedEntry.added_at < cutoff)
        )
        return _rowcount(result)

    @staticmethod
    def _of(user_id: UUID, ref: FeedEntryRef) -> tuple[ColumnElement[bool], ...]:
        return (
            FeedEntry.user_id == user_id,
            FeedEntry.kind == ref.kind.value,
            FeedEntry.item_key == ref.item_key,
        )


def _rowcount(result: object) -> int:
    return result.rowcount if isinstance(result, CursorResult) else 0


def _touched(result: object) -> bool:
    return _rowcount(result) > 0
