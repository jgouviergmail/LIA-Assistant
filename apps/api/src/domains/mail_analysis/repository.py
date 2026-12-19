"""The inbox analysis' queries: the rows of one mailbox, and the person's rules on senders.

A row's identity is (account, provider, account binding, provider id), held by a unique key:
rows are added with ``INSERT … ON CONFLICT DO NOTHING``, so two reads of the mailbox racing
add each mail once and neither fails. A mail no longer found is never deleted here: its row
is marked left (hidden, never analysed) and given back as it was when the mail comes back;
rows left past the grace period are purged. Rows of another mailbox are marked left the same
way. Every update names the person and the mailbox it is about.

CLAIMS (ADR-263): a row is claimed before a model is asked — locked ``FOR UPDATE SKIP LOCKED``
and given an owner token in that same transaction —, the work runs with no transaction open
(ADR-304), and every write that follows is conditioned on that token: a run taken over (its
claim gone stale) writes nothing. The person's preferences and the state of the mailbox read
are ``preferences_repository``'s.
"""

from __future__ import annotations

from collections.abc import Collection, Iterable, Sequence
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import and_, case, delete, exists, func, literal, or_, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import defer
from sqlalchemy.sql.elements import ColumnElement

from src.core.exceptions import raise_not_found_or_unauthorized
from src.core.repository import BaseRepository
from src.core.security.authorization import check_resource_ownership_by_user_id
from src.domains.mail_analysis.models import (
    MailAnalysisItem,
    MailAnalysisPreferences,
    MailAnalysisSenderRule,
)
from src.domains.mail_analysis.record import open_record, seal_record
from src.domains.mail_analysis.source import MailSource
from src.domains.mail_analysis.vocabulary import (
    MailAnalysisStatus,
    MailCategory,
    MailNature,
    MailPriority,
)

#: The steps a row may be due for: its sort, then its brief.
_DUE: tuple[MailAnalysisStatus, ...] = (MailAnalysisStatus.PENDING, MailAnalysisStatus.SORTED)
#: The rows a panel shows: the ones being analysed, analysed, or whose analysis failed.
_SHOWN: tuple[MailAnalysisStatus, ...] = (
    *_DUE,
    MailAnalysisStatus.READY,
    MailAnalysisStatus.FAILED,
)


@dataclass(frozen=True, slots=True)
class NewRow:
    """A row to add for a mail the rows did not know.

    Attributes:
        message_id: The provider's id.
        thread_id: Its conversation, when the provider names one.
        received_at: When it arrived.
        sender_digest: The keyed digest of its sender's address.
        header_encrypted: Who wrote and the subject, encrypted; None when set aside.
        status: Where its analysis starts.
        person_category: The category a rule on its sender gives it, if any.
        answered_at: When it was seen answered already, if it was.
    """

    message_id: str
    thread_id: str | None
    received_at: datetime
    sender_digest: str
    header_encrypted: str | None
    status: MailAnalysisStatus
    person_category: MailCategory | None
    answered_at: datetime | None


@dataclass(frozen=True, slots=True)
class ClaimedRow:
    """A row claimed for its due step, and what that step reads of it.

    Attributes:
        id: The row.
        message_id: Its mail's provider id.
        status: Its due step: ``pending`` (the sort) or ``sorted`` (the brief).
        received_at: When its mail arrived.
        attempts: The calls of that step that failed so far.
        nature: What the sort said it is (a row due for its brief).
        priority: How much the sort said it presses.
        deadline_on: The date the sort read.
        analysis_encrypted: What the sort said (a row due for its brief).
    """

    id: UUID
    message_id: str
    status: MailAnalysisStatus
    received_at: datetime
    attempts: int
    nature: MailNature | None
    priority: MailPriority | None
    deadline_on: date | None
    analysis_encrypted: str | None


@dataclass(frozen=True, slots=True)
class Settlement:
    """What a step that succeeded writes on its row.

    Attributes:
        status: ``sorted`` (its brief is due) or ``ready``.
        nature: What the mail is to its reader.
        priority: How much it pressed when it arrived.
        deadline_on: The date it asks something by.
        event_on: The day of the appointment it sets or moves.
        event_was_on: The day that appointment had before.
        analysis_encrypted: The record, encrypted (``record.seal_record``).
        attempts: The failed calls of the step now due (a brief that failed after its sort).
        retry_at: When that step may be tried, when not at once.
        error_code: Why it did not end, as a code.
    """

    status: MailAnalysisStatus
    nature: MailNature
    priority: MailPriority
    deadline_on: date | None
    event_on: date | None
    event_was_on: date | None
    analysis_encrypted: str
    attempts: int = 0
    retry_at: datetime | None = None
    error_code: str | None = None


def _of(user_id: UUID, source: MailSource) -> Any:
    return and_(
        MailAnalysisItem.user_id == user_id,
        MailAnalysisItem.provider == source.provider,
        MailAnalysisItem.source_binding == source.binding,
    )


def _written(settlement: Settlement, now: datetime) -> dict[str, Any]:
    """The columns a step's settlement writes: every one carries a sort, dated when it is the
    sort just asked (a row due for its sort: a first one, or a re-analysis), kept at its brief."""
    stamp = literal(now, MailAnalysisItem.sorted_at.type)
    return {
        "status": settlement.status,
        "nature": settlement.nature,
        "priority": settlement.priority,
        "deadline_on": settlement.deadline_on,
        "event_on": settlement.event_on,
        "event_was_on": settlement.event_was_on,
        "analysis_encrypted": settlement.analysis_encrypted,
        "attempts": settlement.attempts,
        "next_attempt_at": settlement.retry_at,
        "error_code": settlement.error_code,
        "sorted_at": case(
            (MailAnalysisItem.status == MailAnalysisStatus.PENDING, stamp),
            else_=func.coalesce(MailAnalysisItem.sorted_at, stamp),
        ),
        "updated_at": now,
    }


def _reanalysable(user_id: UUID) -> Any:
    """A row a complete re-analysis sorts again: in the inbox, analysed or failed, no run holding
    it — never one the person set apart (removed, called noise) nor one answered, which nothing
    is left to decide about (the rules a first analysis follows)."""
    return and_(
        MailAnalysisItem.user_id == user_id,
        MailAnalysisItem.left_at.is_(None),
        MailAnalysisItem.claim_token.is_(None),
        MailAnalysisItem.answered_at.is_(None),
        or_(
            MailAnalysisItem.status == MailAnalysisStatus.FAILED,
            and_(
                MailAnalysisItem.status == MailAnalysisStatus.READY,
                MailAnalysisItem.analysis_encrypted.is_not(None),
            ),
        ),
        or_(
            MailAnalysisItem.person_category.is_(None),
            MailAnalysisItem.person_category != MailCategory.NOISE,
        ),
    )


def _running(user_id: UUID) -> Any:
    """The person has not stopped their analysis (``MailAnalysisPreferences.stopped_at``)."""
    return ~exists().where(
        MailAnalysisPreferences.user_id == user_id,
        MailAnalysisPreferences.stopped_at.is_not(None),
    )


def due_now(now: datetime, stale_before: datetime) -> Any:
    """A row whose step may be tried now: due, its mail in the inbox, unclaimed or stale."""
    return and_(
        MailAnalysisItem.status.in_(_DUE),
        MailAnalysisItem.left_at.is_(None),
        or_(MailAnalysisItem.next_attempt_at.is_(None), MailAnalysisItem.next_attempt_at <= now),
        or_(MailAnalysisItem.claim_token.is_(None), MailAnalysisItem.claimed_at < stale_before),
    )


class MailAnalysisItemRepository(BaseRepository[MailAnalysisItem]):
    """The rows of a person's mailboxes."""

    def __init__(self, db: AsyncSession) -> None:
        super().__init__(db, MailAnalysisItem)

    async def known(self, user_id: UUID, source: MailSource) -> dict[str, bool]:
        """Every row of this mailbox by provider id, and whether it is marked left."""
        rows = await self.db.execute(
            select(MailAnalysisItem.message_id, MailAnalysisItem.left_at).where(
                _of(user_id, source)
            )
        )
        return {row.message_id: row.left_at is not None for row in rows}

    async def add(
        self, user_id: UUID, source: MailSource, rows: Sequence[NewRow], *, now: datetime
    ) -> int:
        """Add one row per new mail; a mail another read added meanwhile is left as it is.

        Returns:
            The rows added.
        """
        if not rows:
            return 0
        values = [
            {
                # A Core insert: the model's own defaults are written here.
                "id": uuid4(),
                "user_id": user_id,
                "provider": source.provider,
                "source_binding": source.binding,
                "message_id": row.message_id,
                "thread_id": row.thread_id,
                "received_at": row.received_at,
                "sender_digest": row.sender_digest,
                "header_encrypted": row.header_encrypted,
                "status": row.status,
                "person_category": row.person_category,
                "answered_at": row.answered_at,
                "created_at": now,
                "updated_at": now,
            }
            for row in rows
        ]
        statement = (
            pg_insert(MailAnalysisItem)
            .values(values)
            .on_conflict_do_nothing(constraint="uq_mail_analysis_items_message")
            .returning(MailAnalysisItem.id)
        )
        added = await self.db.execute(statement)
        return len(added.all())

    async def settle_labels(
        self, user_id: UUID, source: MailSource, message_ids: Collection[str], *, now: datetime
    ) -> int:
        """Settle the label proposed for these mails: a label of the person's own was put.

        The proposal rests in the sealed record: each one holding a proposal is written again
        without it, conditioned on the record it was read as, so a run writing that row
        meanwhile is never overwritten (the proposal it brings back can be settled again).

        Returns:
            The rows whose proposal was settled.
        """
        if not message_ids:
            return 0
        sealed_rows = await self.db.execute(
            select(MailAnalysisItem.id, MailAnalysisItem.analysis_encrypted).where(
                _of(user_id, source),
                MailAnalysisItem.message_id.in_(list(message_ids)),
                MailAnalysisItem.analysis_encrypted.is_not(None),
            )
        )
        settled = 0
        for row_id, sealed in sealed_rows.all():
            record = open_record(sealed)
            if record is None or record.label is None:
                continue
            settled += await self._rowcount(
                update(MailAnalysisItem)
                .where(MailAnalysisItem.id == row_id, MailAnalysisItem.analysis_encrypted == sealed)
                .values(
                    analysis_encrypted=seal_record(record.model_copy(update={"label": None})),
                    updated_at=now,
                )
            )
        return settled

    async def mark_left(
        self, user_id: UUID, source: MailSource, message_ids: Collection[str], *, now: datetime
    ) -> int:
        """Mark left the rows of these mails, the ones not left already."""
        if not message_ids:
            return 0
        return await self._rowcount(
            update(MailAnalysisItem)
            .where(
                _of(user_id, source),
                MailAnalysisItem.message_id.in_(list(message_ids)),
                MailAnalysisItem.left_at.is_(None),
            )
            .values(left_at=now, updated_at=now)
        )

    async def bring_back(
        self,
        user_id: UUID,
        source: MailSource,
        message_ids: Collection[str],
        *,
        now: datetime,
        left_by: datetime | None = None,
    ) -> int:
        """Give back the rows of these mails, found again, as they were.

        Args:
            user_id: The person.
            source: Their mailbox.
            message_ids: The mails found again.
            now: The instant written on the rows.
            left_by: Give back only the rows left no later than this instant: a read of the
                inbox passes the instant it started, so a mail the person moved out while it
                listed the inbox — still in its listing — is not given back by it.

        Returns:
            The rows given back.
        """
        if not message_ids:
            return 0
        left: ColumnElement[bool] = MailAnalysisItem.left_at.is_not(None)
        if left_by is not None:
            left = MailAnalysisItem.left_at <= left_by
        return await self._rowcount(
            update(MailAnalysisItem)
            .where(
                _of(user_id, source),
                MailAnalysisItem.message_id.in_(list(message_ids)),
                left,
            )
            .values(left_at=None, updated_at=now)
        )

    async def leave_other_mailboxes(
        self, user_id: UUID, source: MailSource, *, now: datetime
    ) -> int:
        """Mark left every row of the person's OTHER mailboxes, never shown through this one."""
        return await self._rowcount(
            update(MailAnalysisItem)
            .where(
                MailAnalysisItem.user_id == user_id,
                or_(
                    MailAnalysisItem.provider != source.provider,
                    MailAnalysisItem.source_binding != source.binding,
                ),
                MailAnalysisItem.left_at.is_(None),
            )
            .values(left_at=now, updated_at=now)
        )

    async def any_due(self, user_id: UUID, *, now: datetime, stale_before: datetime) -> bool:
        """Whether any row of the person's may be tried now, whatever its mailbox.

        Asked before the mailbox is opened, so a run with nothing due opens nothing.
        """
        return bool(
            await self.db.scalar(
                select(
                    exists().where(
                        MailAnalysisItem.user_id == user_id,
                        due_now(now, stale_before),
                        _running(user_id),
                    )
                )
            )
        )

    async def claim_due(
        self,
        user_id: UUID,
        source: MailSource,
        *,
        token: UUID,
        now: datetime,
        stale_before: datetime,
        limit: int,
    ) -> list[ClaimedRow]:
        """Claim the rows of this mailbox whose step may be tried now, the newest mail first.

        Locked ``FOR UPDATE SKIP LOCKED`` and given ``token`` in this one transaction: a row
        another run holds is skipped, a claim older than ``stale_before`` is taken over. Nothing
        is claimed once the person stopped the analysis: a run finishes the mails it holds.

        Returns:
            The rows claimed.
        """
        locked = await self.db.execute(
            select(MailAnalysisItem)
            .where(_of(user_id, source), due_now(now, stale_before), _running(user_id))
            .order_by(MailAnalysisItem.received_at.desc(), MailAnalysisItem.id.asc())
            .limit(limit)
            .with_for_update(skip_locked=True)
        )
        rows = list(locked.scalars().all())
        if not rows:
            return []
        await self.db.execute(
            update(MailAnalysisItem)
            .where(MailAnalysisItem.id.in_([row.id for row in rows]))
            .values(claim_token=token, claimed_at=now, updated_at=now)
        )
        return [
            ClaimedRow(
                id=row.id,
                message_id=row.message_id,
                status=row.status,
                received_at=row.received_at,
                attempts=row.attempts,
                nature=row.nature,
                priority=row.priority,
                deadline_on=row.deadline_on,
                analysis_encrypted=row.analysis_encrypted,
            )
            for row in rows
        ]

    def _claimed(self, row_ids: Collection[UUID], token: UUID) -> Any:
        return and_(MailAnalysisItem.id.in_(list(row_ids)), MailAnalysisItem.claim_token == token)

    async def settle(
        self, row_id: UUID, token: UUID, settlement: Settlement, *, now: datetime
    ) -> bool:
        """Write what a step said on its row, and give the claim back, if it is still this run's.

        Returns:
            Whether it was written (False: the claim was taken over, nothing written).
        """
        written = await self._rowcount(
            update(MailAnalysisItem)
            .where(self._claimed([row_id], token))
            .values(**_written(settlement, now), claim_token=None, claimed_at=None)
        )
        return written == 1

    async def record_step(
        self, row_id: UUID, token: UUID, settlement: Settlement, *, now: datetime
    ) -> bool:
        """Write what a step said and KEEP the claim, renewed, for the step that follows.

        A sort is paid for once it is answered: written at once, it is never paid again
        whatever happens to its brief, and the row shows it meanwhile.

        Returns:
            Whether it was written (False: the claim was taken over, nothing written).
        """
        written = await self._rowcount(
            update(MailAnalysisItem)
            .where(self._claimed([row_id], token))
            .values(**_written(settlement, now), claimed_at=now)
        )
        return written == 1

    async def fail(
        self,
        row_id: UUID,
        token: UUID,
        *,
        code: str,
        now: datetime,
        retry_at: datetime | None,
        exhausted: MailAnalysisStatus = MailAnalysisStatus.FAILED,
    ) -> bool:
        """Count a failed call of the row's step: due again at ``retry_at``, else ``exhausted``.

        Args:
            row_id: The row.
            token: The claim this run holds on it.
            code: Why the step failed, as a code.
            now: The instant of the failure.
            retry_at: When the step may be tried again; None when no attempt is left.
            exhausted: The status written when no attempt is left: ``failed``, or ``ready``
                for a row whose sort is kept and whose brief will not come.

        Returns:
            Whether it was written (False: the claim was taken over).
        """
        status = MailAnalysisItem.status if retry_at is not None else exhausted
        written = await self._rowcount(
            update(MailAnalysisItem)
            .where(self._claimed([row_id], token))
            .values(
                status=status,
                attempts=MailAnalysisItem.attempts + 1,
                next_attempt_at=retry_at,
                error_code=code,
                claim_token=None,
                claimed_at=None,
                updated_at=now,
            )
        )
        return written == 1

    async def release(self, row_ids: Collection[UUID], token: UUID, *, now: datetime) -> int:
        """Give back claimed rows untouched, still due: no attempt is counted.

        A run stopped by a spending ceiling, or cancelled, releases what it did not finish this
        way; the next run takes them up when the ceiling lifts.

        Returns:
            The rows released.
        """
        if not row_ids:
            return 0
        return await self._rowcount(
            update(MailAnalysisItem)
            .where(self._claimed(row_ids, token))
            .values(claim_token=None, claimed_at=None, updated_at=now)
        )

    async def mark_left_claimed(self, row_id: UUID, token: UUID, *, now: datetime) -> bool:
        """Mark left a claimed row whose mail its provider no longer finds."""
        return (
            await self._rowcount(
                update(MailAnalysisItem)
                .where(self._claimed([row_id], token))
                .values(left_at=now, claim_token=None, claimed_at=None, updated_at=now)
            )
            == 1
        )

    async def shown(
        self, user_id: UUID, source: MailSource, *, since: datetime | None = None
    ) -> list[MailAnalysisItem]:
        """The rows of this mailbox the panel may show: in the inbox, neither removed nor set
        aside — the newest first, every one (the categories are judged at the reading),
        or every one received since ``since`` for a reader of a window (the feed, ADR-422).

        Their words are NOT loaded (:meth:`words` reads the page's): a panel judges every row
        and decrypts one page.
        """
        statement = (
            select(MailAnalysisItem)
            .options(
                defer(MailAnalysisItem.header_encrypted, raiseload=True),
                defer(MailAnalysisItem.analysis_encrypted, raiseload=True),
            )
            .where(
                _of(user_id, source),
                MailAnalysisItem.left_at.is_(None),
                MailAnalysisItem.status.in_(_SHOWN),
            )
        )
        if since is not None:
            statement = statement.where(MailAnalysisItem.received_at >= since)
        found = await self.db.execute(
            statement.order_by(MailAnalysisItem.received_at.desc(), MailAnalysisItem.id.asc())
        )
        return list(found.scalars().all())

    async def shown_of(
        self, user_id: UUID, source: MailSource, message_ids: Collection[str]
    ) -> list[MailAnalysisItem]:
        """The rows of these mails of this mailbox the panel may show (as :meth:`shown`),
        their words NOT loaded: a list's marks are categories, never words."""
        if not message_ids:
            return []
        found = await self.db.execute(
            select(MailAnalysisItem)
            .options(
                defer(MailAnalysisItem.header_encrypted, raiseload=True),
                defer(MailAnalysisItem.analysis_encrypted, raiseload=True),
            )
            .where(
                _of(user_id, source),
                MailAnalysisItem.message_id.in_(list(dict.fromkeys(message_ids))),
                MailAnalysisItem.left_at.is_(None),
                MailAnalysisItem.status.in_(_SHOWN),
            )
            .order_by(MailAnalysisItem.received_at.desc(), MailAnalysisItem.id.asc())
        )
        return list(found.scalars().all())

    async def words(
        self, user_id: UUID, row_ids: Collection[UUID]
    ) -> dict[UUID, tuple[str | None, str | None]]:
        """The sealed header and analysis of these rows of the person's, by row."""
        if not row_ids:
            return {}
        found = await self.db.execute(
            select(
                MailAnalysisItem.id,
                MailAnalysisItem.header_encrypted,
                MailAnalysisItem.analysis_encrypted,
            ).where(MailAnalysisItem.user_id == user_id, MailAnalysisItem.id.in_(list(row_ids)))
        )
        return {row.id: (row.header_encrypted, row.analysis_encrypted) for row in found}

    async def mark_answered(
        self, user_id: UUID, source: MailSource, answered: dict[str, datetime], *, now: datetime
    ) -> int:
        """Say when these mails were answered, for the rows that did not know it yet.

        Returns:
            The rows marked.
        """
        marked = 0
        for message_id, at in answered.items():
            marked += await self._rowcount(
                update(MailAnalysisItem)
                .where(
                    _of(user_id, source),
                    MailAnalysisItem.message_id == message_id,
                    MailAnalysisItem.answered_at.is_(None),
                )
                .values(answered_at=at, updated_at=now)
            )
        return marked

    async def owned(self, user_id: UUID, row_id: UUID, *, lock: bool = False) -> MailAnalysisItem:
        """The person's row (404 for a row that is not theirs, as for one that does not exist).

        Raises:
            ResourceNotFoundError: No such row of this person's.
        """
        statement = select(MailAnalysisItem).where(MailAnalysisItem.id == row_id)
        if lock:
            statement = statement.with_for_update()
        row = (await self.db.execute(statement)).scalar_one_or_none()
        check_resource_ownership_by_user_id(row, user_id, "mail_analysis_item")
        if row is None:  # refused by the check above; said again for the type
            raise_not_found_or_unauthorized("mail_analysis_item", row_id)
        return row

    async def owned_rows(self, user_id: UUID, row_ids: Sequence[UUID]) -> list[MailAnalysisItem]:
        """The person's rows among ``row_ids``, locked in one order (two acts never wait on
        each other's locks); another person's row is no row of theirs, and is not read."""
        statement = (
            select(MailAnalysisItem)
            .where(MailAnalysisItem.user_id == user_id, MailAnalysisItem.id.in_(set(row_ids)))
            .order_by(MailAnalysisItem.id)
            .with_for_update()
        )
        return list((await self.db.execute(statement)).scalars())

    async def dismiss(self, row: MailAnalysisItem, *, now: datetime) -> None:
        """Remove a row from the analysis: it keeps no words, and is never analysed again while
        its mail stays in the inbox; a run holding it writes nothing more on it."""
        row.status = MailAnalysisStatus.DISMISSED
        row.header_encrypted = None
        row.analysis_encrypted = None
        row.nature = None
        row.priority = None
        row.deadline_on = None
        row.event_on = None
        row.event_was_on = None
        row.error_code = None
        row.next_attempt_at = None
        row.claim_token = None
        row.claimed_at = None
        row.updated_at = now
        await self.db.flush()

    async def retry(self, row: MailAnalysisItem, *, now: datetime) -> None:
        """Make a failed row due again, its attempts forgotten."""
        row.status = MailAnalysisStatus.PENDING
        row.attempts = 0
        row.error_code = None
        row.next_attempt_at = None
        row.updated_at = now
        await self.db.flush()

    async def categorise_sender(
        self,
        user_id: UUID,
        digest: str,
        category: MailCategory,
        *,
        now: datetime,
    ) -> int:
        """Give every shown row of this sender the person's category; a sender called noise
        has every mail no run holds set aside from any model — one awaiting its sort shows
        no analysis, one awaiting its brief shows its sort (already paid). A row a run holds
        is the run's to settle: its writes are conditioned on its claim.

        Returns:
            The rows changed.
        """
        of_sender = and_(
            MailAnalysisItem.user_id == user_id,
            MailAnalysisItem.sender_digest == digest,
            MailAnalysisItem.status.in_(_SHOWN),
        )
        changed = await self._rowcount(
            update(MailAnalysisItem)
            .where(of_sender)
            .values(person_category=category, updated_at=now)
        )
        if category is MailCategory.NOISE:
            await self._rowcount(
                update(MailAnalysisItem)
                .where(
                    of_sender,
                    MailAnalysisItem.status.in_(_DUE),
                    MailAnalysisItem.claim_token.is_(None),
                )
                .values(status=MailAnalysisStatus.READY, updated_at=now)
            )
        return changed

    async def reanalysable(self, user_id: UUID) -> int:
        """How many of the person's rows a complete re-analysis would sort again."""
        found = await self.db.scalar(
            select(func.count()).select_from(MailAnalysisItem).where(_reanalysable(user_id))
        )
        return int(found or 0)

    async def reanalyse(self, user_id: UUID, *, now: datetime) -> int:
        """Make every row a complete re-analysis covers due for its sort again, its attempts
        forgotten — the analysis it shows stays until the new sort replaces it, or stays for good
        when that sort cannot be done (the executor's ``_holds_sort``).

        Returns:
            The rows made due.
        """
        return await self._rowcount(
            update(MailAnalysisItem)
            .where(_reanalysable(user_id))
            .values(
                status=MailAnalysisStatus.PENDING,
                attempts=0,
                error_code=None,
                next_attempt_at=None,
                updated_at=now,
            )
        )

    async def sorted_since(self, user_id: UUID, since: datetime) -> int:
        """How many of the person's mails were analysed since ``since``, whatever became of
        their rows since (removed, left, of another mailbox): what the analysis did."""
        found = await self.db.scalar(
            select(func.count())
            .select_from(MailAnalysisItem)
            .where(MailAnalysisItem.user_id == user_id, MailAnalysisItem.sorted_at >= since)
        )
        return int(found or 0)

    async def purge_left(self, user_id: UUID, *, before: datetime) -> int:
        """Delete the rows whose mail left the inbox before ``before`` (the grace period)."""
        return await self._rowcount(
            delete(MailAnalysisItem).where(
                MailAnalysisItem.user_id == user_id,
                MailAnalysisItem.left_at.is_not(None),
                MailAnalysisItem.left_at < before,
            )
        )

    async def _rowcount(self, statement: Any) -> int:
        result = await self.db.execute(statement)
        return int(getattr(result, "rowcount", 0) or 0)


class MailAnalysisSenderRuleRepository(BaseRepository[MailAnalysisSenderRule]):
    """The categories a person gave senders."""

    def __init__(self, db: AsyncSession) -> None:
        super().__init__(db, MailAnalysisSenderRule)

    async def put(
        self,
        user_id: UUID,
        digest: str,
        sender_encrypted: str,
        category: MailCategory,
        *,
        now: datetime,
    ) -> None:
        """Give a sender a category: one rule per sender, the last word kept."""
        statement = pg_insert(MailAnalysisSenderRule).values(
            id=uuid4(),
            user_id=user_id,
            sender_digest=digest,
            sender_encrypted=sender_encrypted,
            category=category,
            created_at=now,
            updated_at=now,
        )
        await self.db.execute(
            statement.on_conflict_do_update(
                constraint="uq_mail_analysis_sender_rules_sender",
                set_={
                    "category": statement.excluded.category,
                    "sender_encrypted": statement.excluded.sender_encrypted,
                    "updated_at": now,
                },
            )
        )

    async def listed(self, user_id: UUID) -> list[MailAnalysisSenderRule]:
        """The person's rules, the newest first."""
        found = await self.db.execute(
            select(MailAnalysisSenderRule)
            .where(MailAnalysisSenderRule.user_id == user_id)
            .order_by(MailAnalysisSenderRule.created_at.desc(), MailAnalysisSenderRule.id.asc())
        )
        return list(found.scalars().all())

    async def remove(self, user_id: UUID, rule_id: UUID) -> None:
        """Delete one of the person's rules (404 for a rule that is not theirs).

        Raises:
            ResourceNotFoundError: No such rule of this person's.
        """
        rule = await self.db.get(MailAnalysisSenderRule, rule_id)
        check_resource_ownership_by_user_id(rule, user_id, "mail_analysis_sender_rule")
        await self.db.delete(rule)
        await self.db.flush()

    async def categories_of(self, user_id: UUID, digests: Iterable[str]) -> dict[str, MailCategory]:
        """The category of each sender the person gave one to, by sender digest."""
        wanted = sorted(set(digests))
        if not wanted:
            return {}
        rows = await self.db.execute(
            select(MailAnalysisSenderRule.sender_digest, MailAnalysisSenderRule.category).where(
                MailAnalysisSenderRule.user_id == user_id,
                MailAnalysisSenderRule.sender_digest.in_(wanted),
            )
        )
        return {row.sender_digest: row.category for row in rows}


__all__ = [
    "due_now",
    "ClaimedRow",
    "MailAnalysisItemRepository",
    "MailAnalysisSenderRuleRepository",
    "NewRow",
    "Settlement",
]
