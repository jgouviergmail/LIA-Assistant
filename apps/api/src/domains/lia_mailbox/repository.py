"""The ledger of LIA's own mailbox: every transition, each one atomic (spec 2026-12-23).

CLAIMS (ADR-263): an e-mail of the person's is claimed before its turn runs — the oldest
waiting one, locked ``FOR UPDATE SKIP LOCKED``, given an owner token, the worker's boot and
the server's word on that boot, in one transaction — and settled only by the claim that
holds it. An e-mail LIA sends is written before it leaves and closed once, from the
provider's explicit result.

A turn is run ONCE. The claim of a worker that died is never taken over on an age: the
row is closed ``failed`` / ``interrupted`` once the server attests its boot gone
(:func:`release_dead_turns`, ADR-378) — an answer may have left, so it never waits again.
A claim the server never attested waits for an operator.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from functools import partial
from typing import Final
from uuid import UUID

from sqlalchemy import (
    ColumnElement,
    CursorResult,
    String,
    Update,
    any_,
    delete,
    func,
    literal,
    select,
    update,
)
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.orphan_work import OrphanWork
from src.core.repository import BaseRepository
from src.core.worker_identity import WORKER_BOOT_ID
from src.domains.lia_mailbox.models import (
    LiaMailboxMessage,
    LiaMailboxSent,
    ReceivedStatus,
    SentKind,
    SentStatus,
)
from src.infrastructure.database.session import get_db_context
from src.infrastructure.database.worker_liveness import (
    boot_holds_its_lock,
    dead_boots,
    note_orphan_work_recovered,
    recover_or_leave,
)

#: Why a turn whose worker died is closed: its outcome is unknown.
REASON_INTERRUPTED = "interrupted"
#: The statuses an e-mail of the person's waits in: nothing is settled yet.
_UNSETTLED = (ReceivedStatus.PENDING, ReceivedStatus.RUNNING)
#: The provider's ids of a listing, bound as one parameter whatever their number.
_MESSAGE_IDS: Final = ARRAY(String)


async def _rowcount(db: AsyncSession, statement: Update) -> int:
    """How many rows a conditional update wrote: the answer every transition returns."""
    result = await db.execute(statement)
    return result.rowcount if isinstance(result, CursorResult) else 0


class LiaMailboxMessageRepository(BaseRepository[LiaMailboxMessage]):
    """The e-mails that arrived in a person's mailbox for LIA."""

    def __init__(self, db: AsyncSession) -> None:
        super().__init__(db, LiaMailboxMessage)

    async def record_received(
        self,
        user_id: UUID,
        *,
        gmail_message_id: str,
        gmail_thread_id: str,
        received_at: datetime,
        status: ReceivedStatus,
        now: datetime,
        reason: str | None = None,
        answers_sent_id: UUID | None = None,
    ) -> bool:
        """Record an e-mail that arrived, once: a second reading of it changes nothing.

        Args:
            user_id: The account whose mailbox it arrived in.
            gmail_message_id: The provider's id of the e-mail.
            gmail_thread_id: The provider's id of its thread.
            received_at: When the mailbox received it.
            status: ``pending`` for the person's own, ``discarded`` for anything else.
            now: The instant of this record.
            reason: Why it is set aside: a code.
            answers_sent_id: The e-mail of LIA's it replies to, when it names one.

        Returns:
            True when the row was written; False when the e-mail was already known.
        """
        written = await self.db.scalar(
            pg_insert(LiaMailboxMessage)
            .values(
                user_id=user_id,
                gmail_message_id=gmail_message_id,
                gmail_thread_id=gmail_thread_id,
                received_at=received_at,
                status=status,
                reason=reason,
                answers_sent_id=answers_sent_id,
                settled_at=None if status in _UNSETTLED else now,
                created_at=now,
                updated_at=now,
            )
            .on_conflict_do_nothing(constraint="uq_lia_mailbox_messages_message")
            .returning(LiaMailboxMessage.id)
        )
        return written is not None

    async def known_ids(self, user_id: UUID, gmail_message_ids: Sequence[str]) -> set[str]:
        """Which of these e-mails the ledger already holds: they are not read again.

        Args:
            user_id: The account whose mailbox listed them.
            gmail_message_ids: The provider's ids a read of the mailbox listed.

        Returns:
            The ids already recorded for this account.
        """
        if not gmail_message_ids:
            return set()
        found = await self.db.scalars(
            select(LiaMailboxMessage.gmail_message_id).where(
                LiaMailboxMessage.user_id == user_id,
                # ONE array parameter: a flood's listing holds more ids than a statement
                # may bind one by one.
                LiaMailboxMessage.gmail_message_id
                == any_(literal(list(gmail_message_ids), _MESSAGE_IDS)),
            )
        )
        return set(found.all())

    async def claim_next(
        self, user_id: UUID, *, token: UUID, now: datetime
    ) -> LiaMailboxMessage | None:
        """Claim the person's oldest waiting e-mail for a turn, in this one transaction.

        The row is locked ``FOR UPDATE SKIP LOCKED``: one another worker is claiming is
        skipped, never waited for. The claim records this worker's boot and whether the
        server attests it alive now — the only claims a later worker may ever free.

        Args:
            user_id: The account.
            token: The claim's owner token: every later write names it.
            now: The instant of the claim.

        Returns:
            The claimed row, or None when nothing waits.
        """
        row = await self.db.scalar(
            select(LiaMailboxMessage)
            .where(
                LiaMailboxMessage.user_id == user_id,
                LiaMailboxMessage.status == ReceivedStatus.PENDING,
            )
            .order_by(LiaMailboxMessage.received_at.asc(), LiaMailboxMessage.id.asc())
            .limit(1)
            .with_for_update(skip_locked=True)
        )
        if row is None:
            return None
        row.status = ReceivedStatus.RUNNING
        row.claim_token = token
        row.claimed_at = now
        row.worker_boot_id = WORKER_BOOT_ID
        row.liveness_attested = await boot_holds_its_lock(self.db, WORKER_BOOT_ID)
        row.updated_at = now
        await self.db.flush()
        return row

    async def settle(
        self,
        message_id: UUID,
        *,
        token: UUID,
        status: ReceivedStatus,
        now: datetime,
        reason: str | None = None,
        run_id: str | None = None,
    ) -> bool:
        """Say what became of a claimed e-mail, if the claim is still this one's.

        Args:
            message_id: The row.
            token: The claim's owner token.
            status: Its outcome: ``answered``, ``asked``, ``refused`` or ``failed``.
            now: The instant it is settled.
            reason: Why it was refused or failed: a code.
            run_id: The turn that ran for it, when one did.

        Returns:
            Whether it was written (False: the claim is no longer held, nothing written).
        """
        return (
            await _rowcount(
                self.db,
                update(LiaMailboxMessage)
                .where(self._held(message_id, token))
                .values(
                    status=status, reason=reason, run_id=run_id, settled_at=now, **_unclaimed(now)
                ),
            )
            == 1
        )

    async def release(self, message_id: UUID, *, token: UUID, now: datetime) -> bool:
        """Give a claimed e-mail back untouched: it waits again, nothing ran for it.

        Args:
            message_id: The row.
            token: The claim's owner token.
            now: The instant it is given back.

        Returns:
            Whether it was given back (False: the claim is no longer held).
        """
        return (
            await _rowcount(
                self.db,
                update(LiaMailboxMessage)
                .where(self._held(message_id, token))
                .values(status=ReceivedStatus.PENDING, **_unclaimed(now)),
            )
            == 1
        )

    def _held(self, message_id: UUID, token: UUID) -> ColumnElement[bool]:
        # The table's CHECK ties a claim token to a running row: the token says both.
        return (LiaMailboxMessage.id == message_id) & (LiaMailboxMessage.claim_token == token)

    async def still_held(self, message_id: UUID, *, token: UUID) -> bool:
        """Whether a claim is still this one's: asked before an effect it would sign.

        Args:
            message_id: The row.
            token: The claim's owner token.

        Returns:
            True while the row is running under this token.
        """
        found = await self.db.scalar(
            select(LiaMailboxMessage.id).where(self._held(message_id, token))
        )
        return found is not None

    async def turns_since(self, user_id: UUID, since: datetime) -> int:
        """How many turns the account's e-mails ran since an instant.

        A row a turn ran for carries its run: every such row settled since then counts,
        whatever became of the turn.

        Args:
            user_id: The account.
            since: The instant the count starts at, included.

        Returns:
            The exact count.
        """
        count = await self.db.scalar(
            select(func.count())
            .select_from(LiaMailboxMessage)
            .where(
                LiaMailboxMessage.user_id == user_id,
                LiaMailboxMessage.run_id.is_not(None),
                LiaMailboxMessage.settled_at >= since,
            )
        )
        return int(count or 0)

    async def note_waiting(
        self, user_id: UUID, *, reason: str, now: datetime
    ) -> LiaMailboxMessage | None:
        """Say why the person's oldest waiting e-mail waits, once.

        Args:
            user_id: The account.
            reason: Why it waits: a code.
            now: The instant it is said.

        Returns:
            The row when THIS call said it — its caller tells the person, once —; None
            when nothing waits, another worker holds it, or it was already said.
        """
        row = await self.db.scalar(
            select(LiaMailboxMessage)
            .where(
                LiaMailboxMessage.user_id == user_id,
                LiaMailboxMessage.status == ReceivedStatus.PENDING,
            )
            .order_by(LiaMailboxMessage.received_at.asc(), LiaMailboxMessage.id.asc())
            .limit(1)
            .with_for_update(skip_locked=True)
        )
        if row is None or row.reason == reason:
            return None
        row.reason = reason
        row.updated_at = now
        await self.db.flush()
        return row

    async def untrashed(self, user_id: UUID, *, limit: int) -> list[LiaMailboxMessage]:
        """What was set aside and is not in the mailbox's trash yet, the oldest first.

        Args:
            user_id: The account.
            limit: The most rows one sweep moves.

        Returns:
            The rows to move.
        """
        rows = await self.db.scalars(
            select(LiaMailboxMessage)
            .where(
                LiaMailboxMessage.user_id == user_id,
                LiaMailboxMessage.status == ReceivedStatus.DISCARDED,
                LiaMailboxMessage.trashed_at.is_(None),
            )
            .order_by(LiaMailboxMessage.received_at.asc(), LiaMailboxMessage.id.asc())
            .limit(limit)
        )
        return list(rows.all())

    async def mark_trashed(self, message_id: UUID, *, now: datetime) -> bool:
        """Say an e-mail set aside was moved to the trash: said once.

        Args:
            message_id: The row.
            now: The instant the mailbox moved it.

        Returns:
            Whether it was written (False: it was already said, or is not set aside).
        """
        return (
            await _rowcount(
                self.db,
                update(LiaMailboxMessage)
                .where(
                    LiaMailboxMessage.id == message_id,
                    LiaMailboxMessage.status == ReceivedStatus.DISCARDED,
                    LiaMailboxMessage.trashed_at.is_(None),
                )
                .values(trashed_at=now, updated_at=now),
            )
            == 1
        )

    async def status_counts(self, user_id: UUID) -> dict[tuple[ReceivedStatus, str | None], int]:
        """How many e-mails stand in each status, by reason: ONE aggregate, exact (ADR-185).

        Args:
            user_id: The account.

        Returns:
            The count of every (status, reason) the account's rows hold.
        """
        rows = await self.db.execute(
            select(LiaMailboxMessage.status, LiaMailboxMessage.reason, func.count())
            .where(LiaMailboxMessage.user_id == user_id)
            .group_by(LiaMailboxMessage.status, LiaMailboxMessage.reason)
        )
        return {(status, reason): int(count) for status, reason, count in rows}


def _unclaimed(now: datetime) -> dict[str, object]:
    """The columns of a row that gives its claim back."""
    return {
        "claim_token": None,
        "claimed_at": None,
        "worker_boot_id": None,
        "liveness_attested": False,
        "updated_at": now,
    }


class LiaMailboxSentRepository(BaseRepository[LiaMailboxSent]):
    """The e-mails LIA sent from a person's mailbox for it."""

    def __init__(self, db: AsyncSession) -> None:
        super().__init__(db, LiaMailboxSent)

    async def claim(
        self,
        user_id: UUID,
        *,
        kind: SentKind,
        rfc_message_id: str,
        now: datetime,
        run_id: str | None = None,
    ) -> UUID:
        """Write an e-mail LIA is about to send, before it leaves.

        Args:
            user_id: The account it is sent to.
            kind: Why LIA writes.
            rfc_message_id: The ``Message-ID`` it leaves under.
            now: The instant of the claim.
            run_id: The turn it belongs to, when it has one.

        Returns:
            The row's id: its result is written on it.
        """
        row = LiaMailboxSent(
            user_id=user_id,
            kind=kind,
            status=SentStatus.CLAIMED,
            rfc_message_id=rfc_message_id,
            run_id=run_id,
            created_at=now,
            updated_at=now,
        )
        self.db.add(row)
        await self.db.flush()
        return row.id

    async def claim_within(
        self,
        user_id: UUID,
        *,
        kind: SentKind,
        rfc_message_id: str,
        now: datetime,
        since: datetime,
        ceiling: int,
        run_id: str | None = None,
    ) -> UUID | None:
        """Write an e-mail LIA is about to send, unless the account reached its ceiling.

        An account's claims are taken one after the other, under a lock this transaction
        holds until it ends: two senders at once never both take the last place. The
        caller commits at once — nothing is asked of a provider meanwhile.

        Args:
            user_id: The account it is sent to.
            kind: Why LIA writes.
            rfc_message_id: The ``Message-ID`` it leaves under.
            now: The instant of the claim.
            since: The instant the ceiling counts from, included.
            ceiling: The most e-mails LIA may set out to send the account since then.
            run_id: The turn it belongs to, when it has one.

        Returns:
            The row's id, or None when the ceiling is reached (nothing written).
        """
        await self.db.execute(
            select(
                func.pg_advisory_xact_lock(func.hashtextextended(f"lia-mailbox-send:{user_id}", 0))
            )
        )
        if await self.claimed_since(user_id, since) >= ceiling:
            return None
        return await self.claim(
            user_id, kind=kind, rfc_message_id=rfc_message_id, now=now, run_id=run_id
        )

    async def settle(
        self,
        sent_id: UUID,
        *,
        status: SentStatus,
        now: datetime,
        gmail_message_id: str | None = None,
        gmail_thread_id: str | None = None,
        rfc_message_id: str | None = None,
        reason: str | None = None,
    ) -> bool:
        """Close a claimed send from its result: written once.

        Args:
            sent_id: The row.
            status: ``sent``, ``failed``, or ``unknown`` when the answer was lost.
            now: The instant it is closed.
            gmail_message_id: The provider's id of the e-mail, once sent.
            gmail_thread_id: The provider's id of its thread, once sent.
            rfc_message_id: The ``Message-ID`` the provider kept, when it changed it.
            reason: Why it failed or is unknown: a code.

        Returns:
            Whether it was written (False: it was already closed).
        """
        values: dict[str, object] = {
            "status": status,
            "reason": reason,
            "gmail_message_id": gmail_message_id,
            "gmail_thread_id": gmail_thread_id,
            "sent_at": now if status is SentStatus.SENT else None,
            "updated_at": now,
        }
        if rfc_message_id is not None:
            values["rfc_message_id"] = rfc_message_id
        return (
            await _rowcount(
                self.db,
                update(LiaMailboxSent)
                .where(LiaMailboxSent.id == sent_id, LiaMailboxSent.status == SentStatus.CLAIMED)
                .values(**values),
            )
            == 1
        )

    async def named_by(self, user_id: UUID, rfc_ids: Sequence[str]) -> LiaMailboxSent | None:
        """The newest e-mail of LIA's a reply names, among this person's.

        A reply names its whole chain (``References``): the newest of LIA's e-mails in it
        is the one answered. A send whose answer was lost is found too — a reply that
        names it proves it arrived.

        Args:
            user_id: The account.
            rfc_ids: The ``Message-ID``s the reply names.

        Returns:
            That e-mail, or None when the reply names none of LIA's.
        """
        if not rfc_ids:
            return None
        row: LiaMailboxSent | None = await self.db.scalar(
            select(LiaMailboxSent)
            .where(
                LiaMailboxSent.user_id == user_id,
                LiaMailboxSent.rfc_message_id.in_(list(rfc_ids)),
            )
            .order_by(LiaMailboxSent.created_at.desc(), LiaMailboxSent.id.desc())
            .limit(1)
        )
        return row

    async def settle_question(self, sent_id: UUID, *, now: datetime) -> bool:
        """Say a question was answered, or given up: said once.

        Args:
            sent_id: The e-mail that asked.
            now: The instant it is settled.

        Returns:
            Whether it was written (False: no question, or one already settled).
        """
        return (
            await _rowcount(
                self.db,
                update(LiaMailboxSent)
                .where(
                    LiaMailboxSent.id == sent_id,
                    LiaMailboxSent.kind == SentKind.QUESTION,
                    LiaMailboxSent.question_settled_at.is_(None),
                )
                .values(question_settled_at=now, updated_at=now),
            )
            == 1
        )

    async def claimed_since(self, user_id: UUID, since: datetime) -> int:
        """How many e-mails LIA set out to send to this person since an instant.

        Whatever became of them: a ceiling is asked before anything leaves, so a claimed
        send counts before its result is known.

        Args:
            user_id: The account.
            since: The instant the count starts at, included.

        Returns:
            The exact count.
        """
        count = await self.db.scalar(
            select(func.count())
            .select_from(LiaMailboxSent)
            .where(LiaMailboxSent.user_id == user_id, LiaMailboxSent.created_at >= since)
        )
        return int(count or 0)


# --- a worker that died holding a turn -----------------------------------------------


@dataclass(frozen=True, slots=True)
class ClosedTurn:
    """A turn a dead worker left, closed: whose it was and which e-mail it answered."""

    user_id: UUID
    gmail_message_id: str


async def release_dead_turns() -> list[ClosedTurn]:
    """Close the turns dead workers left running, before the sweep looks for work.

    Only turns the server attested at their claim, of boots it now attests gone. Each is
    closed ``failed`` / ``interrupted`` and never waits again: its answer may have left.

    Returns:
        The turns closed, so that each person can be told; empty when none could be.
    """
    closed: list[ClosedTurn] = []
    await recover_or_leave(OrphanWork.LIA_MAILBOX_TURN, partial(_release, closed))
    return closed


async def _release(told: list[ClosedTurn]) -> int:
    """Close what the dead boots held, in one transaction; then tell it."""
    async with get_db_context() as db:
        holders = set(
            await db.scalars(
                select(LiaMailboxMessage.worker_boot_id)
                .where(
                    LiaMailboxMessage.status == ReceivedStatus.RUNNING,
                    LiaMailboxMessage.liveness_attested.is_(True),
                    LiaMailboxMessage.worker_boot_id != WORKER_BOOT_ID,
                )
                .distinct()
            )
        )
        dead = await dead_boots(db, (boot for boot in holders if boot is not None))
        if not dead:
            return 0
        now: datetime = (await db.execute(select(func.clock_timestamp()))).scalar_one()
        rows = await db.execute(
            update(LiaMailboxMessage)
            .where(
                LiaMailboxMessage.status == ReceivedStatus.RUNNING,
                LiaMailboxMessage.liveness_attested.is_(True),
                LiaMailboxMessage.worker_boot_id.in_(dead),
            )
            .values(
                status=ReceivedStatus.FAILED,
                reason=REASON_INTERRUPTED,
                settled_at=now,
                **_unclaimed(now),
            )
            .returning(LiaMailboxMessage.user_id, LiaMailboxMessage.gmail_message_id)
        )
        closed = [ClosedTurn(user_id, gmail_message_id) for user_id, gmail_message_id in rows]
    # Said once the rows are committed: a list a failed transaction filled would lie.
    told.extend(closed)
    note_orphan_work_recovered(
        OrphanWork.LIA_MAILBOX_TURN,
        count=len(closed),
        worker_ids=",".join(sorted(str(boot) for boot in dead)),
    )
    return len(closed)


# --- a mailbox that is disconnected --------------------------------------------------


async def forget_exchanges(db: AsyncSession, user_id: UUID) -> None:
    """Remove everything an account exchanged through LIA's mailbox, and commit nothing.

    The caller's transaction decides: the rows go with the connector that gave them a
    meaning, or stay with it. What arrived goes first — a reply names the e-mail of LIA's
    it answers, and removing that e-mail first would rewrite each reply before it goes.

    Args:
        db: The caller's session.
        user_id: The account.
    """
    await db.execute(delete(LiaMailboxMessage).where(LiaMailboxMessage.user_id == user_id))
    await db.execute(delete(LiaMailboxSent).where(LiaMailboxSent.user_id == user_id))


__all__ = [
    "REASON_INTERRUPTED",
    "ClosedTurn",
    "LiaMailboxMessageRepository",
    "LiaMailboxSentRepository",
    "forget_exchanges",
    "release_dead_turns",
]
