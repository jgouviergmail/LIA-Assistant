"""The person's preferences of the inbox analysis, and the state of the mailbox read.

One row per person (``mail_analysis_preferences``): their switch and choices, and where the read
of their mailbox stands — asked, done, mails left for the next read, claimed by one run with an
owner token (ADR-263): the claim is one atomic update, a stale one taken over, and every write
of the read is conditioned on it. The sweep's pages of the people with something to do are read
here too (:meth:`MailAnalysisPreferencesRepository.due_people`).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Final
from uuid import UUID

from sqlalchemy import and_, exists, func, or_, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.repository import BaseRepository
from src.domains.mail_analysis.models import MailAnalysisItem, MailAnalysisPreferences
from src.domains.mail_analysis.repository import due_now
from src.domains.push_channels.models import PushChannelProvider, WebhookChannel

#: Before any read: what a mailbox never read compares as (an instant, like the column).
_NEVER: Final = datetime(1970, 1, 1, tzinfo=UTC)


@dataclass(frozen=True, slots=True)
class DuePerson:
    """A person the sweep has something to do for.

    Attributes:
        user_id: The person.
        read_due: Whether their mailbox is to be read (else only rows are due).
    """

    user_id: UUID
    read_due: bool


class MailAnalysisPreferencesRepository(BaseRepository[MailAnalysisPreferences]):
    """A person's preferences of the analysis, and the state of the mailbox read."""

    def __init__(self, db: AsyncSession) -> None:
        super().__init__(db, MailAnalysisPreferences)

    async def of(self, user_id: UUID) -> MailAnalysisPreferences | None:
        """The person's row, or None before their first change."""
        return await self.db.get(MailAnalysisPreferences, user_id)

    async def locked(self, user_id: UUID) -> MailAnalysisPreferences:
        """The person's row, created off when they have none, locked for a change.

        Two first changes racing create ONE row (``ON CONFLICT DO NOTHING``), then each takes
        its turn on its lock.
        """
        await self.db.execute(
            pg_insert(MailAnalysisPreferences)
            .values(user_id=user_id, enabled=False)
            .on_conflict_do_nothing(index_elements=[MailAnalysisPreferences.user_id])
        )
        locked = await self.db.execute(
            select(MailAnalysisPreferences)
            .where(MailAnalysisPreferences.user_id == user_id)
            .with_for_update()
        )
        return locked.scalar_one()

    async def request_read(self, user_id: UUID, *, now: datetime) -> bool:
        """Ask a read of the mailbox now; False when the analysis is off."""
        return (
            await self._rowcount(
                update(MailAnalysisPreferences)
                .where(
                    MailAnalysisPreferences.user_id == user_id,
                    MailAnalysisPreferences.enabled.is_(True),
                )
                .values(sync_requested_at=now, updated_at=now)
            )
            == 1
        )

    async def ask_whole_inbox(self, user_id: UUID, *, now: datetime) -> bool:
        """Ask for the whole inbox, read now — an analysis the person stopped runs again;
        False when the analysis is off."""
        return (
            await self._rowcount(
                update(MailAnalysisPreferences)
                .where(
                    MailAnalysisPreferences.user_id == user_id,
                    MailAnalysisPreferences.enabled.is_(True),
                )
                .values(whole_inbox=True, stopped_at=None, sync_requested_at=now, updated_at=now)
            )
            == 1
        )

    async def stop(self, user_id: UUID, *, now: datetime) -> bool:
        """Stop the analysis under way: no mail is claimed any more until it is resumed (a run
        finishes the mails it holds); the mailbox is still read.

        Returns:
            Whether it was running (False: off, or stopped already).
        """
        return (
            await self._rowcount(
                update(MailAnalysisPreferences)
                .where(
                    MailAnalysisPreferences.user_id == user_id,
                    MailAnalysisPreferences.enabled.is_(True),
                    MailAnalysisPreferences.stopped_at.is_(None),
                )
                .values(stopped_at=now, updated_at=now)
            )
            == 1
        )

    async def resume(self, user_id: UUID, *, now: datetime) -> bool:
        """Resume an analysis the person stopped, its mailbox read now.

        Returns:
            Whether it was stopped (False: off, or running already).
        """
        return (
            await self._rowcount(
                update(MailAnalysisPreferences)
                .where(
                    MailAnalysisPreferences.user_id == user_id,
                    MailAnalysisPreferences.enabled.is_(True),
                    MailAnalysisPreferences.stopped_at.is_not(None),
                )
                .values(stopped_at=None, sync_requested_at=now, updated_at=now)
            )
            == 1
        )

    async def _rowcount(self, statement: Any) -> int:
        result = await self.db.execute(statement)
        return int(getattr(result, "rowcount", 0) or 0)

    async def claim_sync(
        self, user_id: UUID, *, token: UUID, now: datetime, stale_before: datetime
    ) -> bool:
        """Claim the read of the person's mailbox: one atomic update, a stale claim taken over.

        Returns:
            Whether this run holds the read (False: another run does, or the analysis is off).
        """
        claimed = await self.db.execute(
            update(MailAnalysisPreferences)
            .where(
                MailAnalysisPreferences.user_id == user_id,
                MailAnalysisPreferences.enabled.is_(True),
                or_(
                    MailAnalysisPreferences.sync_claim_token.is_(None),
                    MailAnalysisPreferences.sync_claimed_at < stale_before,
                ),
            )
            .values(sync_claim_token=token, sync_claimed_at=now, updated_at=now)
            .returning(MailAnalysisPreferences.user_id)
        )
        return claimed.first() is not None

    async def holds_sync(self, user_id: UUID, token: UUID) -> bool:
        """Lock the person's row and say whether the read is still this run's.

        Taken in the transaction that writes what the read found: a run taken over writes
        nothing (ADR-263).
        """
        held = await self.db.execute(
            select(MailAnalysisPreferences.user_id)
            .where(
                MailAnalysisPreferences.user_id == user_id,
                MailAnalysisPreferences.sync_claim_token == token,
            )
            .with_for_update()
        )
        return held.first() is not None

    async def release_sync(self, user_id: UUID, token: UUID, *, now: datetime) -> None:
        """Give the read back, if this run still holds it."""
        await self.db.execute(
            update(MailAnalysisPreferences)
            .where(
                MailAnalysisPreferences.user_id == user_id,
                MailAnalysisPreferences.sync_claim_token == token,
            )
            .values(sync_claim_token=None, sync_claimed_at=None, updated_at=now)
        )

    async def record_synced(
        self, user_id: UUID, token: UUID, *, now: datetime, more_to_read: bool = False
    ) -> None:
        """A read of the mailbox succeeded: its failures forgotten, its claim given back.

        Args:
            user_id: The person.
            token: The claim the read holds.
            now: The instant of the read.
            more_to_read: The read left new mails for the next one (its bound): that read is
                due at once, never at the next poll.
        """
        await self.db.execute(
            update(MailAnalysisPreferences)
            .where(
                MailAnalysisPreferences.user_id == user_id,
                MailAnalysisPreferences.sync_claim_token == token,
            )
            .values(
                synced_at=now,
                more_to_read=more_to_read,
                sync_failures=0,
                sync_error_code=None,
                sync_claim_token=None,
                sync_claimed_at=None,
                updated_at=now,
            )
        )

    async def record_sync_failed(
        self, user_id: UUID, token: UUID, code: str, *, now: datetime
    ) -> None:
        """A read of the mailbox failed: counted, and why, as a code; its claim given back."""
        await self.db.execute(
            update(MailAnalysisPreferences)
            .where(
                MailAnalysisPreferences.user_id == user_id,
                MailAnalysisPreferences.sync_claim_token == token,
            )
            .values(
                sync_failures=MailAnalysisPreferences.sync_failures + 1,
                sync_error_code=code,
                sync_claim_token=None,
                sync_claimed_at=None,
                updated_at=now,
            )
        )

    async def due_people(
        self,
        *,
        now: datetime,
        poll_before: datetime,
        stale_before: datetime,
        after: UUID | None,
        limit: int,
    ) -> list[DuePerson]:
        """The people whose analysis is on and has something to do, a page in id order.

        Something to do: a read of the mailbox due — asked for since the last (the screen, the
        switch), never made, older than the poll (``poll_before``), a Gmail push accepted since,
        or mails the last read left for the next —; or a row whose step may be tried now, while
        the person has not stopped the analysis.

        Returns:
            Each of them, ascending by id after ``after``, and whether their read is due.
        """
        prefs = MailAnalysisPreferences
        last_read = func.coalesce(prefs.synced_at, _NEVER)
        pushed = exists().where(
            WebhookChannel.user_id == prefs.user_id,
            WebhookChannel.provider == PushChannelProvider.GOOGLE_GMAIL.value,
            WebhookChannel.last_notification_at > last_read,
        )
        # A row due is something to do only while the person has not stopped the analysis;
        # a read due is something to do either way: the panel keeps following the inbox.
        rows_due = and_(
            prefs.stopped_at.is_(None),
            exists().where(MailAnalysisItem.user_id == prefs.user_id, due_now(now, stale_before)),
        )
        read_due = or_(
            prefs.synced_at.is_(None),
            prefs.synced_at < poll_before,
            prefs.sync_requested_at > last_read,
            prefs.more_to_read.is_(True),
            pushed,
        )
        statement = (
            select(prefs.user_id, read_due.label("read_due"))
            .where(prefs.enabled.is_(True), or_(read_due, rows_due))
            .order_by(prefs.user_id.asc())
            .limit(limit)
        )
        if after is not None:
            statement = statement.where(prefs.user_id > after)
        rows = (await self.db.execute(statement)).all()
        return [DuePerson(user_id=row.user_id, read_due=bool(row.read_due)) for row in rows]


__all__ = ["DuePerson", "MailAnalysisPreferencesRepository"]
