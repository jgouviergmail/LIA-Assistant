"""The rows of a lived-in account: its state, what is due, its sessions and their claim.

Whether an account may run is never decided here: every statement that needs it embeds
the one clause of ``authority.lived_in_clause``. « Due » has ONE statement too
(:func:`_due`): lived in, not paused, not claimed, and its instant has come.

**A session is a durable claim on its account (ADR-378).** The sweep claims the due rows
``FOR UPDATE SKIP LOCKED`` and opens each session's journal row in the same transaction;
the claim carries an owner token, the worker boot that took it, and whether the SERVER
attested that boot alive at that instant. Only the owner's token releases it
(:meth:`ResidentRepository.release`), and the release writes, in one transaction, how the
session ended, how many failed in a row and when the account wakes next. A claim is never
freed on its age: one a dead worker left is freed on the server's word alone
(:func:`free_dead_sessions`, through ``worker_liveness.dead_boots``), and only if the
server attested that worker when it claimed. One THIS worker holds and no longer runs —
its release could not be written — is freed by this worker, which knows what it runs
(:func:`free_lost_sessions`).

**Whatever wakes an account sooner than it asked writes its next wake**, through one
conditional statement (:meth:`ResidentRepository.bring_wake_forward`): only towards
earlier, never under the minimal rest after its last session.
"""

from __future__ import annotations

from collections.abc import Collection
from dataclasses import dataclass
from datetime import datetime, timedelta
from functools import partial
from typing import Final
from uuid import UUID, uuid4

from sqlalchemy import ColumnElement, DateTime, func, literal, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.constants import RESIDENT_RUN_PREFIX
from src.core.orphan_work import OrphanWork
from src.core.repository import BaseRepository
from src.core.security.utils import encrypt_data
from src.core.worker_identity import WORKER_BOOT_ID
from src.domains.resident.authority import lived_in_clause
from src.domains.resident.models import Resident, ResidentSession
from src.domains.resident.rest import failures_after, held_rest, next_wake
from src.domains.resident.vocabulary import SessionEnd, WakeTrigger
from src.infrastructure.database.session import get_db_context
from src.infrastructure.database.worker_liveness import (
    boot_holds_its_lock,
    dead_boots,
    note_orphan_work_recovered,
    recover_or_leave,
)
from src.infrastructure.observability.logging import get_logger

logger = get_logger(__name__)

#: The largest rest the column of what was asked can hold (a PostgreSQL integer).
_STORED_REST_MAX_SECONDS: Final = 2**31 - 1


@dataclass(frozen=True, slots=True)
class Claimed:
    """A session a sweep claimed: what its runner is handed, fixed at the claim.

    Attributes:
        user_id: The lived-in account.
        session_id: The session's journal row: stamped on every row a turn of it writes.
        claim_token: The claim's owner token: every later write of the session names it.
        trigger: Why the account woke.
        run_id: The run its own model calls are billed under.
        due_at: When the wake was due: how late it is.
    """

    user_id: UUID
    session_id: UUID
    claim_token: UUID
    trigger: WakeTrigger
    run_id: str
    due_at: datetime


@dataclass(frozen=True, slots=True)
class SessionReport:
    """How a session ended, as its release writes it.

    Attributes:
        ending: How it ended.
        steps: Replies its model was asked for.
        turns: Turns it started with LIA.
        cards: Cards it answered.
        rest_asked_seconds: The rest it asked for; read only when it rested.
        rest_line: The sentence it left itself for its next wake; read only when it rested.
    """

    ending: SessionEnd
    steps: int = 0
    turns: int = 0
    cards: int = 0
    rest_asked_seconds: int | None = None
    rest_line: str | None = None


def _soonest(now: datetime) -> ColumnElement[datetime]:
    """The soonest an account may wake: now, or once its minimal rest is over."""
    return func.greatest(
        literal(now, DateTime(timezone=True)),
        Resident.last_ended_at + timedelta(seconds=settings.resident_min_rest_seconds),
    )


def _may_wake_sooner(now: datetime) -> tuple[ColumnElement[bool], ...]:
    """The accounts something may still wake sooner than they asked: the one statement of it.

    One whose sessions fail keeps the rest its failures lengthened: a first call that failed
    read nothing, and what arrived once would bring it back at every minimal rest.
    """
    return (
        lived_in_clause(),
        Resident.paused_at.is_(None),
        Resident.claim_token.is_(None),
        Resident.failures_in_a_row == 0,
        Resident.next_wake_at > _soonest(now),
    )


def _due(now: datetime) -> tuple[ColumnElement[bool], ...]:
    """The accounts whose session is due at ``now``: the one statement of « due »."""
    return (
        lived_in_clause(),
        Resident.paused_at.is_(None),
        Resident.claim_token.is_(None),
        Resident.next_wake_at <= now,
    )


class ResidentRepository(BaseRepository[Resident]):
    """Reads and writes of the lived-in accounts' rows."""

    def __init__(self, db: AsyncSession) -> None:
        super().__init__(db, Resident)

    async def get(self, user_id: UUID, *, for_update: bool = False) -> Resident | None:
        """The row of an account, whatever its switch says.

        Args:
            user_id: The account.
            for_update: Hold the row until the caller's transaction ends: a writer waits
                for a claim or a release in flight instead of crossing it, then reads the
                row as the table holds it, whatever this session remembered of it.

        Returns:
            The row, or None when the account was never declared lived in.
        """
        statement = select(Resident).where(Resident.user_id == user_id)
        if for_update:
            statement = statement.with_for_update().execution_options(populate_existing=True)
        row: Resident | None = await self.db.scalar(statement)
        return row

    async def ensure(self, user_id: UUID, *, now: datetime) -> Resident:
        """The row of an account, created switched off when it has none, held for a write.

        Two administrators declaring one account at once write one row: the second insert
        changes nothing and reads the first.

        Args:
            user_id: The account.
            now: The instant of the declaration: nothing that arrived before it is told.

        Returns:
            The row, locked until the caller's transaction ends.
        """
        await self.db.execute(
            pg_insert(Resident)
            .values(
                user_id=user_id, enabled=False, last_read_at=now, created_at=now, updated_at=now
            )
            .on_conflict_do_nothing(constraint="uq_residents_user")
        )
        row = await self.get(user_id, for_update=True)
        if row is None:  # pragma: no cover — the insert above guarantees it
            raise RuntimeError("the resident row vanished under its own insert")
        return row

    async def due(self, now: datetime) -> list[Resident]:
        """The accounts whose session is due, the longest overdue first.

        Args:
            now: The present instant.

        Returns:
            Their rows: lived in, not paused, not claimed, their instant come.
        """
        rows = await self.db.scalars(
            select(Resident).where(*_due(now)).order_by(Resident.next_wake_at, Resident.id)
        )
        return list(rows.all())

    async def claim_due(
        self,
        now: datetime,
        boot: UUID,
        limit: int,
        *,
        among: Collection[UUID] | None = None,
    ) -> list[Claimed]:
        """Claim the accounts whose session is due, the longest overdue first.

        Each row is locked ``FOR UPDATE SKIP LOCKED`` — one another worker is claiming is
        skipped, never waited for — and its session's journal row is opened in this same
        transaction; the caller commits. The claim records the worker's boot and whether
        the server attests it alive now: the only claims a later worker may ever free.

        Args:
            now: The instant of the claim.
            boot: The claiming worker's boot.
            limit: The most accounts to claim; nothing is claimed for none.
            among: The accounts it may claim, when its caller left some out (a ceiling
                blocks them: they stay due); None for any of them.

        Returns:
            One claim per account taken, in the order they were due.
        """
        if limit <= 0:
            return []
        rows = (
            await self.db.scalars(
                select(Resident)
                .where(*_due(now), *([] if among is None else [Resident.user_id.in_(among)]))
                .order_by(Resident.next_wake_at, Resident.id)
                .limit(limit)
                .with_for_update(skip_locked=True, of=Resident)
            )
        ).all()
        if not rows:
            return []
        attested = await boot_holds_its_lock(self.db, boot)
        claimed: list[Claimed] = []
        for row in rows:
            # A journal row left open (a claim an operator ended by hand) must not keep
            # the account from ever opening another: one open session per account.
            await self._close_open_session(row.user_id, SessionEnd.ABANDONED, now)
            session_id = uuid4()
            claim = Claimed(
                user_id=row.user_id,
                session_id=session_id,
                claim_token=uuid4(),
                # Whoever brought the wake forward said why; otherwise it is its own clock.
                trigger=row.wake_trigger or WakeTrigger.CLOCK,
                run_id=f"{RESIDENT_RUN_PREFIX}{session_id.hex}",
                due_at=row.next_wake_at or now,
            )
            self.db.add(
                ResidentSession(
                    id=claim.session_id,
                    user_id=claim.user_id,
                    trigger=claim.trigger,
                    started_at=now,
                    run_id=claim.run_id,
                )
            )
            row.claim_token = claim.claim_token
            row.claimed_at = now
            row.worker_boot_id = boot
            row.liveness_attested = attested
            row.wake_trigger = None
            claimed.append(claim)
        await self.db.flush()
        return claimed

    async def may_go_on(self, claim: Claimed) -> bool:
        """Whether a session may ask its model for one more reply, as its account stands.

        Args:
            claim: The claim the session was handed.

        Returns:
            False once the claim was released, or freed and taken by another worker, and
            once the account is no longer lived in (switched off, deactivated, deleted,
            made an administrator's) or is paused.
        """
        found = await self.db.scalar(
            select(Resident.id).where(
                Resident.user_id == claim.user_id,
                Resident.claim_token == claim.claim_token,
                Resident.paused_at.is_(None),
                lived_in_clause(),
            )
        )
        return found is not None

    async def resting(self, now: datetime) -> list[tuple[UUID, datetime]]:
        """The accounts something may still wake sooner than they asked.

        Args:
            now: The present instant.

        Returns:
            Each account with the mark of its last reading: lived in, not paused, not in
            session, its sessions not failing, its wake later than the soonest one its
            minimal rest allows.
        """
        rows = await self.db.execute(
            select(Resident.user_id, Resident.last_read_at)
            .where(*_may_wake_sooner(now))
            .order_by(Resident.next_wake_at, Resident.id)
        )
        return [(user_id, last_read_at) for user_id, last_read_at in rows]

    async def most_failures_in_a_row(self) -> int:
        """The most sessions one of the accounts that may run has failed in a row.

        Returns:
            The count; 0 when none failed its last session, or when no account may run.
        """
        most: int | None = await self.db.scalar(
            select(func.max(Resident.failures_in_a_row)).where(
                lived_in_clause(), Resident.paused_at.is_(None)
            )
        )
        return most or 0

    async def rests_since(self, user_id: UUID, now: datetime) -> datetime | None:
        """When a resting account last woke: what reached it since may wake it again.

        Args:
            user_id: The account.
            now: The present instant.

        Returns:
            The start of its last session, or its birth when it lived none; None when
            nothing may wake it sooner (see :meth:`resting`).
        """
        last_start = (
            select(func.max(ResidentSession.started_at))
            .where(ResidentSession.user_id == Resident.user_id)
            .correlate(Resident)
            .scalar_subquery()
        )
        since: datetime | None = await self.db.scalar(
            select(func.coalesce(last_start, Resident.born_at, Resident.created_at)).where(
                Resident.user_id == user_id, *_may_wake_sooner(now)
            )
        )
        return since

    async def bring_wake_forward(self, user_id: UUID, now: datetime, trigger: WakeTrigger) -> bool:
        """Wake an account sooner than it asked: the ONE statement that does.

        Only towards earlier, and never sooner than the minimal rest after its last
        session ended. An account that may not run, that is in session, whose sessions
        fail, or whose wake is already as soon, is left alone. The caller commits.

        Args:
            user_id: The account.
            now: The present instant.
            trigger: Why: told to the session the wake starts.

        Returns:
            Whether its wake was moved.
        """
        moved = await self.db.scalar(
            update(Resident)
            .where(Resident.user_id == user_id, *_may_wake_sooner(now))
            .values(next_wake_at=_soonest(now), wake_trigger=trigger, updated_at=now)
            .returning(Resident.id)
            .execution_options(synchronize_session=False)
        )
        return moved is not None

    async def release(self, claim: Claimed, report: SessionReport, *, now: datetime) -> bool:
        """End a session: give its claim back and write what became of it, in one transaction.

        Conditioned on the claim's owner token: a session whose claim was freed since
        (its worker was read dead, an operator ended it) writes nothing. The caller
        commits.

        Args:
            claim: The claim the session was handed.
            report: How it ended.
            now: The instant it ended.

        Returns:
            False when the claim is no longer this one: nothing was written.
        """
        row: Resident | None = await self.db.scalar(
            select(Resident)
            .where(Resident.user_id == claim.user_id, Resident.claim_token == claim.claim_token)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        if row is None:
            return False
        rested = report.ending is SessionEnd.RESTED
        await self._end(
            row,
            report.ending,
            now,
            asked=report.rest_asked_seconds if rested else None,
            line=report.rest_line if rested else None,
        )
        await self.db.execute(
            update(ResidentSession)
            .where(ResidentSession.id == claim.session_id, ResidentSession.ended_at.is_(None))
            .values(
                ended_at=now,
                ending=report.ending,
                steps=report.steps,
                turns=report.turns,
                cards=report.cards,
                updated_at=now,
            )
        )
        await self.db.flush()
        return True

    async def free_claims_of(self, boots: frozenset[UUID], now: datetime) -> int:
        """Close ``abandoned`` every session the given dead boots left, and wake their accounts.

        Only claims the server attested at their creation. The caller decided the boots
        are dead through ``worker_liveness.dead_boots``, and commits.

        Args:
            boots: The boots the server attests are gone.
            now: The instant of the recovery.

        Returns:
            How many claims were freed.
        """
        if not boots:
            return 0
        return await self._abandon(
            now, Resident.liveness_attested.is_(True), Resident.worker_boot_id.in_(boots)
        )

    async def free_claims_not_run(self, boot: UUID, held: Collection[UUID], now: datetime) -> int:
        """Close ``abandoned`` the sessions a worker claimed and no longer runs.

        Only that worker may ask: it knows what it runs, so its word needs no attestation.
        The caller commits.

        Args:
            boot: The asking worker's own boot.
            held: The claims whose session it is running now.
            now: The instant of the recovery.

        Returns:
            How many claims were freed.
        """
        return await self._abandon(
            now, Resident.worker_boot_id == boot, Resident.claim_token.not_in(held)
        )

    async def _abandon(self, now: datetime, *which: ColumnElement[bool]) -> int:
        """Close the claimed sessions some conditions name, and wake their accounts again."""
        rows = (
            await self.db.scalars(
                select(Resident)
                .where(Resident.claim_token.is_not(None), *which)
                .with_for_update(skip_locked=True)
                .execution_options(populate_existing=True)
            )
        ).all()
        for row in rows:
            await self._close_open_session(row.user_id, SessionEnd.ABANDONED, now)
            await self._end(row, SessionEnd.ABANDONED, now, asked=None, line=None)
        await self.db.flush()
        return len(rows)

    async def _end(
        self,
        row: Resident,
        ending: SessionEnd,
        now: datetime,
        *,
        asked: int | None,
        line: str | None,
    ) -> None:
        """Write the end of a session on its account's row: unclaimed, and due again.

        Args:
            row: The account's row, held by the caller.
            ending: How the session ended.
            now: When.
            asked: The rest it asked for, when it rested.
            line: The sentence it left itself, when it rested.
        """
        failures = failures_after(ending, row.failures_in_a_row)
        rest = held_rest(
            asked,
            failures,
            minimum=settings.resident_min_rest_seconds,
            maximum=settings.resident_max_rest_seconds,
        )
        row.claim_token = None
        row.claimed_at = None
        row.worker_boot_id = None
        row.liveness_attested = False
        row.last_ending = ending
        row.last_ended_at = now
        row.failures_in_a_row = failures
        # What was asked is kept as a fact, within what its column holds; the wake is
        # counted from the rest the bounds held.
        row.rest_asked_seconds = (
            None if asked is None else max(0, min(asked, _STORED_REST_MAX_SECONDS))
        )
        row.rest_line_encrypted = encrypt_data(line) if line else None
        row.next_wake_at = next_wake(now, rest)

    async def _close_open_session(self, user_id: UUID, ending: SessionEnd, now: datetime) -> None:
        """Close the journal row an account still has open, if it has one."""
        await self.db.execute(
            update(ResidentSession)
            .where(ResidentSession.user_id == user_id, ResidentSession.ended_at.is_(None))
            .values(ended_at=now, ending=ending, updated_at=now)
        )

    async def sessions_page(
        self, user_id: UUID, *, page: int, page_size: int
    ) -> tuple[list[ResidentSession], int]:
        """One page of an account's sessions, newest first, with their exact total.

        Args:
            user_id: The account.
            page: The page, from 1.
            page_size: Its size.

        Returns:
            The page's rows and the exact number of sessions the account ever ran.
        """
        of_the_account = ResidentSession.user_id == user_id
        total = await self.db.scalar(
            select(func.count()).select_from(ResidentSession).where(of_the_account)
        )
        rows = await self.db.scalars(
            select(ResidentSession)
            .where(of_the_account)
            .order_by(ResidentSession.started_at.desc(), ResidentSession.id.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        return list(rows.all()), total or 0


async def free_dead_sessions() -> int:
    """Free the sessions dead workers left running, before a sweep looks for work.

    Owned through cancellation and never raising (``recover_or_leave``): a recovery that
    cannot run leaves every claim exactly as it was.

    Returns:
        How many sessions were closed ``abandoned``; 0 switched off, or when none could be.
    """
    return await recover_or_leave(OrphanWork.RESIDENT_SESSION, _free_dead)


async def free_lost_sessions(held: Collection[UUID]) -> int:
    """Free the sessions THIS worker claimed and no longer runs, before a sweep looks for work.

    A session gives its claim back as its last act; one whose release could not be
    written (the database was gone) would otherwise hold its account until this worker
    stops. Owned through cancellation and never raising, like :func:`free_dead_sessions`.

    Args:
        held: The claims whose session this worker is running now.

    Returns:
        How many sessions were closed ``abandoned``.
    """
    return await recover_or_leave(OrphanWork.RESIDENT_SESSION, partial(_free_lost, held))


async def _free_lost(held: Collection[UUID]) -> int:
    """Close what this worker holds and does not run, in one transaction; then say it."""
    async with get_db_context() as db:
        now: datetime = (await db.execute(select(func.clock_timestamp()))).scalar_one()
        freed = await ResidentRepository(db).free_claims_not_run(WORKER_BOOT_ID, held, now)
    if freed:
        logger.warning("resident_lost_sessions_freed", count=freed)
    return freed


async def _free_dead() -> int:
    """Close what the dead boots held, in one transaction; then count it."""
    async with get_db_context() as db:
        holders = set(
            await db.scalars(
                select(Resident.worker_boot_id)
                .where(
                    Resident.claim_token.is_not(None),
                    Resident.liveness_attested.is_(True),
                    Resident.worker_boot_id != WORKER_BOOT_ID,
                )
                .distinct()
            )
        )
        dead = await dead_boots(db, (boot for boot in holders if boot is not None))
        if not dead:
            return 0
        now: datetime = (await db.execute(select(func.clock_timestamp()))).scalar_one()
        freed = await ResidentRepository(db).free_claims_of(dead, now)
    # Counted once the rows are committed: a count a failed transaction made would lie.
    note_orphan_work_recovered(
        OrphanWork.RESIDENT_SESSION,
        count=freed,
        worker_ids=",".join(sorted(str(boot) for boot in dead)),
    )
    return freed
