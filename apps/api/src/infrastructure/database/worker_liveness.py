"""Each worker boot holds a PostgreSQL session lock for its whole life (ADR-378 amendment 2026-12-04).

A death is never inferred from a delay (ADR-378). When a process dies, its kernel closes
its sockets, the server ends its session, and PostgreSQL releases the session's advisory
locks: the SERVER attests the end — measured 22 ms after a SIGKILL. So every worker boot
takes, on a connection of its own, a session lock keyed by its boot identity, and work
whose boot no longer holds it has lost its session.

What the reading proves is that the boot's liveness SESSION is gone, not that its process
is: a worker can outlive its connection (a network cut, a terminated backend, a restarted
server). Three things keep a false reading rare, and harmless:

* the holder never touches its connection once the lock is taken. Each period it asks
  the SERVER, from the application's pool, whether its key is still held, and takes the
  lock back at once when it is not; a frozen event loop, a slow answer or a question
  nobody answered leaves the session — hence the lock — exactly as it was;
* a worker attests another boot's death only while the server attests its OWN lock, in
  the same transaction, and only once it has held that lock without a loss for
  ``WORKER_LIVENESS_SETTLE_PERIODS`` periods: a server restart frees every lock at once,
  and each living holder has that time to take its own back (:func:`dead_boots`);
* every claim this reading frees refuses its former owner's guarded writes, so a false
  reading interrupts work; it never corrupts it.

Lock discipline, each point measured on PostgreSQL 16 (design « 6 bis » of 2026-12-04):

* every acquisition is a TRY: a session WAITING on an advisory lock holds a snapshot,
  which ``CREATE INDEX CONCURRENTLY`` waits for — the deadlock ``setup_lock.py`` records;
* the key is two int4, ``(WORKER_LIVENESS_LOCK_SPACE, hashtext(boot))``: a key space no
  bigint key of the application's other advisory locks can overlap;
* the reading takes the key SHARED for its transaction: two concurrent readings of one
  dead boot would otherwise see each other, and the second would read « alive »;
* the holder's connection belongs to no pool (``NullPool``): a pool's reset (asyncpg's
  runs ``pg_advisory_unlock_all()``) would release the lock behind its back. It runs in
  autocommit, so its session holds no transaction and retains no snapshot (VACUUM,
  index builds).
"""

import asyncio
import time
from collections.abc import Callable, Coroutine, Iterable
from contextlib import AbstractAsyncContextManager, suppress
from typing import Final
from uuid import UUID

import structlog
from sqlalchemy import Integer, String, bindparam, func, literal, select, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncSession, create_async_engine
from sqlalchemy.pool import NullPool

from src.core.config import settings
from src.core.constants import (
    WORKER_LIVENESS_CHECK_SECONDS,
    WORKER_LIVENESS_KEEPALIVE_COUNT,
    WORKER_LIVENESS_KEEPALIVE_IDLE_SECONDS,
    WORKER_LIVENESS_KEEPALIVE_INTERVAL_SECONDS,
    WORKER_LIVENESS_LOCK_SPACE,
    WORKER_LIVENESS_SETTLE_PERIODS,
)
from src.core.orphan_work import OrphanWork
from src.core.worker_identity import WORKER_BOOT_ID
from src.infrastructure.async_utils import cancel_and_join, finish_owned_task
from src.infrastructure.database.server_bounds import engine_server_settings
from src.infrastructure.database.session import get_db_context
from src.infrastructure.observability.metrics_conversation_lifecycle import (
    lia_orphan_work_recovered_total,
)

logger = structlog.get_logger(__name__)

#: A short transaction on the application's pool, committed when it is left.
SessionFactory = Callable[[], AbstractAsyncContextManager[AsyncSession]]

#: The holder's acquisition: a try, never a wait (see the module docstring).
_TAKE: Final = text("SELECT pg_try_advisory_lock(:space, hashtext(:boot))").bindparams(
    bindparam("space", type_=Integer), bindparam("boot", type_=String)
)


async def boot_holds_its_lock(db: AsyncSession, worker_id: UUID) -> bool:
    """Whether a session holds ``worker_id``'s liveness lock now, as the server reads it.

    The key is taken SHARED for the caller's transaction when no session holds it, and
    given back at its commit or rollback: nothing leaks on a pooled connection, and two
    concurrent readings of one dead boot both read it gone. It never waits, so it can
    enter no deadlock cycle.

    Args:
        db: The caller's session; its transaction carries the reading.
        worker_id: The worker boot asked about.

    Returns:
        True while a session holds the key: the boot itself, or — a 32-bit collision —
        another live boot, which reads « alive » and frees nothing.
    """
    free = await db.scalar(
        select(
            func.pg_try_advisory_xact_lock_shared(
                literal(WORKER_LIVENESS_LOCK_SPACE, Integer),
                func.hashtext(literal(str(worker_id), String)),
            )
        )
    )
    return not free


async def dead_boots(db: AsyncSession, boots: Iterable[UUID]) -> frozenset[UUID]:
    """The boots among ``boots`` whose liveness session PostgreSQL attests is gone: one door.

    A worker attests nothing while it could itself be the one cut off. Its own boot is
    never returned: a worker that lost its session must never free its own work. And no
    death is attested unless this process's holder has held its lock, without a loss,
    for its settle time, AND the server attests that lock in this very transaction.
    Switched off (``ORPHAN_WORK_RECOVERY_ENABLED``), it attests nothing at all.

    Args:
        db: The caller's session; its transaction carries every reading.
        boots: The worker boots holding the claims the caller needs.

    Returns:
        The boots that hold no lock any more; none while this worker cannot attest.
    """
    candidates = sorted(set(boots) - {WORKER_BOOT_ID})
    if not candidates or not settings.orphan_work_recovery_enabled:
        return frozenset()
    attester = _attester
    if attester is None or not attester.settled:
        logger.debug(
            "orphan_attestation_deferred",
            reason="settling" if attester is not None else "no_holder",
            boots=len(candidates),
        )
        return frozenset()
    if not await boot_holds_its_lock(db, WORKER_BOOT_ID):
        logger.debug("orphan_attestation_deferred", reason="own_lock_free", boots=len(candidates))
        return frozenset()
    gone: set[UUID] = set()
    for boot in candidates:
        if not await boot_holds_its_lock(db, boot):
            gone.add(boot)
    return frozenset(gone)


def note_orphan_work_recovered(
    work: OrphanWork, *, count: int = 1, **facts: str | int | bool
) -> None:
    """Count and tell that claims of ``work`` held by dead workers were freed: one door.

    Each is a worker that died outright holding work (ADR-378 amendment 2026-12-04):
    the resource is usable again, the work was interrupted, and an act already sent to
    a provider stays unresolved, never replayed.

    Args:
        work: What the freed claims held.
        count: How many this caller freed; nothing is told for none.
        **facts: Identifiers only (accounts, activities, boots), never content.
    """
    if count <= 0:
        return
    lia_orphan_work_recovered_total.labels(work=work).inc(count)
    logger.warning(
        "orphan_work_recovered",
        work=work.value,
        count=count,
        provider_outcome="unresolved",
        **facts,
    )


async def recover_or_leave(
    work: OrphanWork, release: Callable[[], Coroutine[object, object, int]], **facts: str
) -> int:
    """Run a recovery of ``work``, owned through cancellation; one that cannot run changes nothing.

    Once started, a recovery finishes its bounded steps even if its caller stops asking.
    It never raises but that cancellation: a recovery that fails leaves what the caller
    needs exactly as the caller found it — occupied, as it was before anyone asked.

    Args:
        work: What the recovery frees.
        release: Starts the recovery; it returns how many claims it freed.
        **facts: Identifiers told if it fails (accounts), never content.

    Returns:
        How many claims were freed; 0 switched off, or when the recovery failed.
    """
    if not settings.orphan_work_recovery_enabled:
        return 0
    try:
        return await finish_owned_task(asyncio.create_task(release()))
    except Exception as exc:  # noqa: BLE001 — the resource stays as the caller found it
        logger.warning(
            "orphan_work_recovery_failed",
            work=work.value,
            error_type=type(exc).__name__,
            **facts,
        )
        return 0


def _session_settings() -> dict[str, str]:
    """The liveness session's settings: the application's bounds, no idle cut, keepalives."""
    return {
        **engine_server_settings(),
        "application_name": "lia-worker-liveness",
        # An idle session is this one's whole life: a server-wide idle cut would end it.
        "idle_session_timeout": "0",
        "tcp_keepalives_idle": str(WORKER_LIVENESS_KEEPALIVE_IDLE_SECONDS),
        "tcp_keepalives_interval": str(WORKER_LIVENESS_KEEPALIVE_INTERVAL_SECONDS),
        "tcp_keepalives_count": str(WORKER_LIVENESS_KEEPALIVE_COUNT),
    }


class WorkerLiveness:
    """This boot's liveness lock, held on a connection of its own for the worker's life.

    Started by the lifespan, which never waits for it: until the lock is held, what the
    worker claims is simply not attested — the server decides it at each claim
    (:func:`boot_holds_its_lock`). Once taken, the holding connection is never used
    again: each period the server is asked, from the application's pool, whether the key
    is still held, and a lock it reports free is taken again at once, under the SAME
    boot. The holder of this process's own boot is the one :func:`dead_boots` attests
    through.
    """

    def __init__(
        self,
        worker_id: UUID,
        database_url: str,
        *,
        check_seconds: float = WORKER_LIVENESS_CHECK_SECONDS,
        settle_seconds: float | None = None,
        probe_sessions: SessionFactory | None = None,
    ) -> None:
        """Prepare the holder; nothing connects before :meth:`start`.

        Args:
            worker_id: The boot whose life the lock stands for.
            database_url: The application's async database URL.
            check_seconds: How often the server is asked about the lock, and the bound
                of each step (asking, connecting, taking).
            settle_seconds: How long the lock must be held without a loss before this
                holder attests another boot's death; ``WORKER_LIVENESS_SETTLE_PERIODS``
                periods by default.
            probe_sessions: Where the server is asked; the application's pool by default.
        """
        self._worker_id = worker_id
        self._check_seconds = check_seconds
        self._settle_seconds = (
            WORKER_LIVENESS_SETTLE_PERIODS * check_seconds
            if settle_seconds is None
            else settle_seconds
        )
        self._probe_sessions = probe_sessions
        self._engine = create_async_engine(
            database_url,
            poolclass=NullPool,
            isolation_level="AUTOCOMMIT",
            hide_parameters=True,
            connect_args={"server_settings": _session_settings(), "timeout": check_seconds},
        )
        self._connection: AsyncConnection | None = None
        self._task: asyncio.Task[None] | None = None
        self._held_since: float | None = None
        self._failing = False
        self._busy_told = False

    @property
    def held(self) -> bool:
        """Whether this boot's session held its lock when the server last answered."""
        return self._held_since is not None

    @property
    def settled(self) -> bool:
        """Whether the lock has been held, without a loss, for the settle time."""
        return (
            self._held_since is not None
            and time.monotonic() - self._held_since >= self._settle_seconds
        )

    def start(self) -> None:
        """Begin holding, in a task of this loop the lifespan owns."""
        global _attester
        if self._task is None:
            self._task = asyncio.create_task(self._hold(), name="worker-liveness")
            if self._worker_id == WORKER_BOOT_ID:
                _attester = self

    async def stop(self) -> None:
        """Release the lock by ending its session; the shutdown's last database act."""
        global _attester
        if _attester is self:
            _attester = None
        if self._task is not None:
            await cancel_and_join(self._task)
            self._task = None
        released = self.held
        self._held_since = None
        await self._end_session()
        await self._engine.dispose()
        logger.info("worker_liveness_released", worker_id=str(self._worker_id), held=released)

    async def check(self) -> bool:
        """One period: take the lock when none is held, else ask the server about it.

        A lock the server reports free is taken again at once, under the same boot; a
        question nobody answered within a period changes nothing.

        Returns:
            Whether this boot holds its lock after the check, as far as the server said.
        """
        if self.held:
            if await self._still_held() is not False:
                return True
            await self._lose()
        await self._take()
        return self.held

    async def _hold(self) -> None:
        """Check every period, for the worker's life."""
        while True:
            await self.check()
            await asyncio.sleep(self._check_seconds)

    async def _still_held(self) -> bool | None:
        """Ask the server, from the application's pool, whether a session holds the key.

        Returns:
            The server's reading; None when it could not be asked within a period —
            nothing is known then, and the holding session is left untouched.
        """
        sessions = self._probe_sessions or get_db_context
        try:
            async with asyncio.timeout(self._check_seconds), sessions() as db:
                return await boot_holds_its_lock(db, self._worker_id)
        except Exception as exc:  # noqa: BLE001 — an unanswered question proves nothing
            logger.debug(
                "worker_liveness_unanswered",
                worker_id=str(self._worker_id),
                error_type=type(exc).__name__,
            )
            return None

    async def _take(self) -> None:
        """Open the session if needed, then take the lock: a try, bounded by one period."""
        try:
            async with asyncio.timeout(self._check_seconds):
                if self._connection is None:
                    self._connection = await self._engine.connect()
                took = await self._connection.scalar(
                    _TAKE, {"space": WORKER_LIVENESS_LOCK_SPACE, "boot": str(self._worker_id)}
                )
        except Exception as exc:  # noqa: BLE001 — whatever raised, no session holds the key
            await self._end_session()
            if self._failing:
                logger.debug("worker_liveness_still_failing", error_type=type(exc).__name__)
            else:
                logger.warning(
                    "worker_liveness_take_failed",
                    worker_id=str(self._worker_id),
                    error_type=type(exc).__name__,
                )
            self._failing = True
            return
        self._failing = False
        if took:
            self._held_since = time.monotonic()
            self._busy_told = False
            logger.info("worker_liveness_held", worker_id=str(self._worker_id))
        elif not self._busy_told:
            # Another live session holds this key — a 32-bit collision, or a reading of
            # this boot in progress elsewhere — never a wait. The boot claims without
            # attesting until a later period takes it.
            self._busy_told = True
            logger.warning("worker_liveness_key_busy", worker_id=str(self._worker_id))

    async def _lose(self) -> None:
        """The server reports the key free: the holding session is gone, and is forgotten."""
        self._held_since = None
        await self._end_session()
        logger.warning("worker_liveness_lost", worker_id=str(self._worker_id))

    async def _end_session(self) -> None:
        """End the session at once: invalidated, its socket is closed without a goodbye.

        Nothing in the session needs finishing, and a graceful close could wait on a
        server that no longer answers.
        """
        connection, self._connection = self._connection, None
        if connection is None:
            return
        # A connection already broken may refuse even that; it is gone either way.
        with suppress(SQLAlchemyError, OSError):
            await connection.invalidate()


#: The holder of THIS process's boot: the only one through which it attests deaths.
_attester: WorkerLiveness | None = None
