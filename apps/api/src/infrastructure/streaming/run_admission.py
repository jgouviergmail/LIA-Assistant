"""Durable graph admission and supervision independent of the SSE transport's lifetime.

Every admission this worker reserves is HELD by one task until it is closed: the
requester, then the task it hands the admission to, then the body that owns it.
The shutdown drains what is held, then stops and joins what still runs, because
nothing of a worker runs once its lifespan has returned (ADR-117 amendment 2026-12-04).
"""

import asyncio
import contextvars
import os
import weakref
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from uuid import UUID, uuid4

import structlog

from src.core.config import settings
from src.core.constants import (
    CONVERSATION_OWNER_LOCK_SCOPE,
    EXECUTION_REPORT_TIMEOUT_SECONDS,
    EXECUTION_STOP_JOIN_SECONDS,
    HELD_EXECUTION_POLL_SECONDS,
    STREAM_TEARDOWN_WAIT_SECONDS,
)
from src.core.conversation_execution import (
    AdmissionsClosed,
    ConversationBusy,
    ExecutionRevoked,
    RunAdmission,
    RunBusy,
    RunEnd,
)
from src.core.conversation_target import ConversationRef
from src.core.run_authority import RunAuthority, current_run_authority, run_authority_scope
from src.core.worker_identity import WORKER_BOOT_ID as WORKER_BOOT_ID
from src.domains.conversations.catalogue_service import (
    ConversationCatalogueService,
    conversation_ref,
)
from src.domains.conversations.execution_repository import ConversationExecutionRepository
from src.domains.conversations.waiting_repository import (
    NOTHING_SETTLED,
    WaitingMessageRepository,
)
from src.infrastructure.async_utils import cancel_and_join, finish_owned_task, safe_fire_and_forget
from src.infrastructure.cache.redis import get_redis_cache
from src.infrastructure.database.owner_lock import hold_owner_lock
from src.infrastructure.database.session import get_db_context
from src.infrastructure.streaming.execution_release import count_settled
from src.infrastructure.streaming.orphan_recovery import recover_orphaned_execution
from src.infrastructure.streaming.release_listener import announce_release
from src.infrastructure.streaming.runtime_redis import close_runtime_writes, open_runtime_writes

logger = structlog.get_logger(__name__)


@dataclass(slots=True)
class _AdmissionGate:
    """The loop whose shutdown drain has begun stopping: on it, nothing is reserved.

    A worker runs one loop for its whole life, so in production a closed gate means
    « this worker is stopping ». Keyed by the loop, a stop never outlives it: a later
    lifespan in the same process (a test client, an embedding) starts with admissions
    open, as the first one did.
    """

    closed_on: asyncio.AbstractEventLoop | None = None

    def close(self) -> None:
        """Admit nothing more on the running loop."""
        self.closed_on = asyncio.get_running_loop()

    def is_open(self) -> bool:
        """Whether the running loop still admits."""
        return self.closed_on is not asyncio.get_running_loop()


#: The task answerable for every admission this worker reserved and has not closed,
#: by activity. A task that ends answers for nothing any more: what it still held is
#: left to SQL, which the shutdown reads last (:func:`report_executions_left_open`).
_holds: dict[UUID, asyncio.Task[object]] = {}
#: The tasks already told to forget their holds when they end: one callback per task,
#: however many admissions it holds in turn over its life.
_watched: weakref.WeakSet[asyncio.Task[object]] = weakref.WeakSet()
_gate = _AdmissionGate()


@dataclass(frozen=True, slots=True)
class HeldDrain:
    """What the shutdown drain did with the executions this worker held.

    Attributes:
        held: Executions held when the drain began.
        stopped: Executions still running when the drain's wait ran out, cancelled
            as a Stop cancels them, and joined.
        unjoined: Stopped executions whose owner had not unwound within
            ``EXECUTION_STOP_JOIN_SECONDS``: their close may never run.
    """

    held: int
    stopped: int
    unjoined: int


def _hold(admission: RunAdmission, task: asyncio.Task[object]) -> None:
    """Make ``task`` answerable for ``admission`` until it is closed or the task ends."""
    _holds[admission.activity_id] = task
    if task not in _watched:
        _watched.add(task)
        # An empty context: the callback reads none, and a copy of the caller's would
        # keep every value it holds alive for as long as the task lives.
        task.add_done_callback(_forget_task, context=contextvars.Context())


def _forget_task(task: asyncio.Task[object]) -> None:
    """A task that ended can be stopped no more; what it still held is SQL's to tell."""
    for activity_id, holder in tuple(_holds.items()):
        if holder is task:
            del _holds[activity_id]


def _give_back(admission: RunAdmission, task: asyncio.Task[object] | None = None) -> None:
    """Forget who holds ``admission``; with ``task``, only while that task still holds it."""
    holder = _holds.get(admission.activity_id)
    if holder is not None and (task is None or holder is task):
        del _holds[admission.activity_id]


def hand_over_execution(admission: RunAdmission, task: asyncio.Task[object]) -> None:
    """Make the task an admission was just transferred to answerable for it.

    Called in the step that creates ``task``, with no await between: a shutdown
    stop can never fall between the requester giving the admission up and its
    new owner taking it.

    Args:
        admission: The admission the requester reserved.
        task: The task that owns it from its first instruction.
    """
    _hold(admission, task)


def _live_holds() -> list[tuple[UUID, asyncio.Task[object]]]:
    """The holds whose task still runs on this loop, the only ones it can wait for or stop.

    A worker has one loop; a task of another one (a closed test loop) can be neither
    awaited nor cancelled from here, and cancelling it would raise mid-shutdown.
    """
    loop = asyncio.get_running_loop()
    return [
        (activity_id, holder)
        for activity_id, holder in _holds.items()
        if not holder.done() and holder.get_loop() is loop
    ]


async def await_held_executions(timeout: float) -> bool:
    """Wait until this worker holds no execution, for at most ``timeout`` seconds.

    An owner may give its execution back and keep running, which no task end
    announces: the holds are read again every ``HELD_EXECUTION_POLL_SECONDS``.

    Args:
        timeout: The longest wait, in seconds.

    Returns:
        Whether nothing is held any more.
    """
    loop = asyncio.get_running_loop()
    deadline = loop.time() + timeout
    while live := {holder for _, holder in _live_holds()}:
        remaining = deadline - loop.time()
        if remaining <= 0:
            return False
        await asyncio.wait(
            live,
            timeout=min(remaining, HELD_EXECUTION_POLL_SECONDS),
            return_when=asyncio.FIRST_COMPLETED,
        )
    return True


async def drain_held_executions(timeout: float) -> HeldDrain:
    """Wait for what this worker holds, then stop and join what still runs.

    The shutdown's door (ADR-117 amendment 2026-12-04). Uvicorn kills the worker
    with the signal it re-raises once the lifespan returns: a close that has not
    run by then never runs, and its account stays occupied until an operator
    proves the worker stopped (ADR-378). So once the wait is over, admissions
    close, and every holder still running is cancelled — as the person's Stop
    cancels a run, nothing revoked ahead of its own unwinding — and joined while
    PostgreSQL and Redis are still open: a run it stopped closes as interrupted,
    one that never began as unstarted. Only an owner that has not unwound within
    ``EXECUTION_STOP_JOIN_SECONDS`` is left to the recovery runbook.

    Args:
        timeout: How long the executions held are left to end on their own, in
            seconds; the stop of those still running then takes up to
            ``EXECUTION_STOP_JOIN_SECONDS`` more.

    Returns:
        How many executions were held, stopped, and left unjoined.
    """
    held = len(_live_holds())
    await await_held_executions(max(0.0, timeout))
    # Synchronous with every reservation's own check: a commit landing after this
    # line gives its admission back (``_reserve``); one before it is listed below.
    _gate.close()
    stopping = _live_holds()
    for _, holder in stopping:
        holder.cancel()
    unjoined: set[asyncio.Task[object]] = set()
    if stopping:
        _, unjoined = await asyncio.wait(
            {holder for _, holder in stopping}, timeout=EXECUTION_STOP_JOIN_SECONDS
        )
    drain = HeldDrain(held=held, stopped=len(stopping), unjoined=len(unjoined))
    if unjoined:
        logger.warning(
            "held_executions_unjoined",
            activity_ids=[str(activity) for activity, holder in stopping if holder in unjoined],
            join_seconds=EXECUTION_STOP_JOIN_SECONDS,
        )
    logger.info(
        "held_executions_drain_finished",
        held=drain.held,
        stopped=drain.stopped,
        unjoined=drain.unjoined,
    )
    return drain


async def report_executions_left_open() -> int:
    """Name what this worker leaves occupied, the last thing before its pools close.

    Read from SQL, not from the holds: a graph left RECOVERING by a writer that
    never joined, or anything the holds missed, outlives the process and is what
    the recovery runbook takes over.

    Returns:
        How many of this worker's graph executions are still open.

    Raises:
        TimeoutError: The database did not answer within
            ``EXECUTION_REPORT_TIMEOUT_SECONDS``; the stop goes on without the list.
    """
    async with asyncio.timeout(EXECUTION_REPORT_TIMEOUT_SECONDS), get_db_context() as db:
        left = await ConversationExecutionRepository(db).open_for_worker(WORKER_BOOT_ID)
    if left:
        logger.warning(
            "held_executions_left_open",
            worker_id=str(WORKER_BOOT_ID),
            count=len(left),
            activity_ids=[str(activity_id) for activity_id, _ in left],
            phases=sorted({phase.value for _, phase in left}),
        )
    return len(left)


@asynccontextmanager
async def execution_for_turn(
    owner_id: UUID,
    *,
    target: ConversationRef | None,
    admission: RunAdmission | None,
    run_id: str | None,
    language: str | None,
    cancellable: bool = False,
) -> AsyncIterator[RunAuthority]:
    """Legacy callers select Main; a prepared producer lends its exact admission.

    Args:
        owner_id: The authenticated or internal caller's account.
        target: Frozen target from a prior owner-checked resolution, if supplied.
        admission: The producer's private authority, never parsed from a request.
        run_id: Billing correlation; a borrowed admission already owns it.
        language: Explicit account locale for first-use Main creation.
        cancellable: Reserve an invocation the chat's Stop may end — its driver
            watches the signal; a borrowed admission keeps what its owner reserved.

    Raises:
        ConversationBusy: Another invocation still occupies the account.
        ExecutionRevoked: Supplied coordinates disagree or have been retired.
    """
    current = current_run_authority()
    if admission is None and current is not None:
        admission = current.admission
    if admission is not None:
        _require_matching_admission(owner_id, target, admission, run_id)
    else:
        admission = await _admit_legacy_turn(owner_id, target, run_id, language, cancellable)
    async with owned_execution(admission) as authority:
        yield authority


def _require_matching_admission(
    owner_id: UUID, target: ConversationRef | None, admission: RunAdmission, run_id: str | None
) -> None:
    """A borrowed authority cannot change account, generation or billing identity."""
    if admission.target.owner_id != owner_id or (target is not None and target != admission.target):
        raise ExecutionRevoked()
    if run_id is not None and run_id != admission.run_id:
        raise ExecutionRevoked()


async def _admit_legacy_turn(
    owner_id: UUID,
    target: ConversationRef | None,
    run_id: str | None,
    language: str | None,
    cancellable: bool,
) -> RunAdmission:
    """Resolve Main only for an untargeted producer, then reserve its exact runtime."""
    if target is None:
        async with get_db_context() as db:
            row = await ConversationCatalogueService(db).ensure_primary_row(owner_id, language)
            target = conversation_ref(row)
    if target.owner_id != owner_id:
        raise ExecutionRevoked()
    result = await reserve_execution(
        target,
        run_id=run_id or str(uuid4()),
        stream_id=str(uuid4()),
        relayed=False,
        cancellable=cancellable,
    )
    if isinstance(result, RunBusy):
        raise ConversationBusy(result)
    return result


async def reserve_execution(
    target: ConversationRef,
    *,
    run_id: str,
    stream_id: str,
    relayed: bool,
    cancellable: bool = False,
) -> RunAdmission | RunBusy:
    """Commit admission before any provider call or response headers leave.

    The caller holds what it is given until it hands it over
    (:func:`hand_over_execution`) or closes it: a shutdown drain stops it with
    everything else this worker holds. An account occupied by a graph whose worker
    boot PostgreSQL attests is gone is freed first, then asked once more (ADR-378
    amendment 2026-12-04); an occupant whose boot lives is never touched.

    Args:
        target: Already resolved immutable conversation generation.
        run_id: Billing correlation, shared by a question and its continuation.
        stream_id: Fresh invocation identity, never reused on a continuation.
        relayed: Whether a browser can subscribe to this invocation's stream.
        cancellable: Whether the producer observes browser cancellation.

    Returns:
        Private authority or the account's existing occupancy.

    Raises:
        AdmissionsClosed: This worker's shutdown drain has begun; nothing is reserved.
    """
    result = await _claim(
        target, run_id=run_id, stream_id=stream_id, relayed=relayed, cancellable=cancellable
    )
    if isinstance(result, RunBusy) and await recover_orphaned_execution(target.owner_id):
        result = await _claim(
            target, run_id=run_id, stream_id=stream_id, relayed=relayed, cancellable=cancellable
        )
    return result


async def _claim(
    target: ConversationRef,
    *,
    run_id: str,
    stream_id: str,
    relayed: bool,
    cancellable: bool,
) -> RunAdmission | RunBusy:
    """Reserve once; a cancelled requester never leaves an unowned committed admission."""
    if not _gate.is_open():
        raise AdmissionsClosed()
    requester = asyncio.current_task()
    assert requester is not None
    claim = asyncio.create_task(
        _reserve(
            target,
            run_id=run_id,
            stream_id=stream_id,
            relayed=relayed,
            cancellable=cancellable,
            requester=requester,
        )
    )
    try:
        return await asyncio.shield(claim)
    except asyncio.CancelledError:
        # Headers and provider work have not started. Own the commit's outcome
        # through repeated cancellation, then release only this unused claim.
        await finish_owned_task(asyncio.create_task(_abandon_reservation(claim)))
        raise


async def _reserve(
    target: ConversationRef,
    *,
    run_id: str,
    stream_id: str,
    relayed: bool,
    cancellable: bool,
    requester: asyncio.Task[object],
) -> RunAdmission | RunBusy:
    """Retain the minted authority even if the commit acknowledgment is lost."""
    result: RunAdmission | RunBusy | None = None
    try:
        async with get_db_context() as db:
            result = await ConversationExecutionRepository(db).admit(
                target,
                run_id=run_id,
                stream_id=stream_id,
                worker_id=WORKER_BOOT_ID,
                relayed=relayed,
                cancellable=cancellable,
            )
    except Exception, asyncio.CancelledError:
        if isinstance(result, RunAdmission):
            unused = RunAuthority(result, end=RunEnd.UNSTARTED)
            await finish_owned_task(asyncio.create_task(_close_execution(unused)))
        raise
    if isinstance(result, RunAdmission):
        if not _gate.is_open():
            # The drain closed admissions while this commit was in flight, after
            # listing what it stops: nobody would ever own this one. No run, so no
            # release to announce — a departure would only be refused.
            unused = RunAuthority(result, end=RunEnd.UNSTARTED)
            await finish_owned_task(asyncio.create_task(_close_execution(unused, announce=False)))
            raise AdmissionsClosed()
        _hold(result, requester)
        logger.info(
            "conversation_execution_reserved",
            activity_id=str(result.activity_id),
            worker_id=str(result.worker_id),
            process_id=os.getpid(),
        )
    return result


async def _abandon_reservation(claim: asyncio.Task[RunAdmission | RunBusy]) -> None:
    """A cancelled requester never returns with an unowned committed admission."""
    try:
        result = await claim
    except AdmissionsClosed:
        return  # The claim gave back what it committed itself.
    if isinstance(result, RunAdmission):
        await _close_execution(RunAuthority(result, end=RunEnd.UNSTARTED))


async def release_unstarted_execution(admission: RunAdmission, *, announce: bool = True) -> None:
    """Release only a producer proven cancelled before its first instruction.

    The spawn callback owns that proof. An elapsed timeout, absent Redis key
    or running producer must never use this short path. No run happened: its
    end is ``UNSTARTED``, which holds no waiting message (ADR-384).

    Args:
        admission: The unused admission.
        announce: Whether the release is handed to the release listener. The
            waiting-message departure releases its own refused attempts without
            it: it goes on with its queue, and an announcement would start a
            second departure for the same refusal.
    """
    await _close_execution(RunAuthority(admission, end=RunEnd.UNSTARTED), announce=announce)


@asynccontextmanager
async def owned_execution(admission: RunAdmission) -> AsyncIterator[RunAuthority]:
    """Own the producer and its real writers; nested callers only borrow authority.

    An SSE done chunk, elapsed TTL, or cancellation request does not close this
    activity. A writer that has not joined leaves RECOVERING behind, supervised
    by an owned finalizer. The body holds the activity: a shutdown drain cancels
    and joins it before the worker's pools close. Only a worker killed
    outright leaves it occupied for explicit recovery.
    """
    current = current_run_authority()
    if current is not None:
        current.require_current()
        if current.admission != admission:
            raise ExecutionRevoked()
        yield current
        return
    authority = RunAuthority(admission)
    body = asyncio.current_task()
    assert body is not None
    _hold(admission, body)
    with run_authority_scope(authority):
        heartbeat: asyncio.Task[None] | None = None
        try:
            await open_runtime_writes(await get_redis_cache(), admission)
            heartbeat = asyncio.create_task(_heartbeat(authority, body))
            yield authority
        except asyncio.CancelledError:
            if authority.supervision_lost:
                raise ExecutionRevoked() from None
            raise
        finally:
            authority.revoked = True
            try:
                await finish_owned_task(
                    asyncio.create_task(_finish_execution(authority, heartbeat))
                )
            finally:
                _give_back(admission, body)


async def authorize_external_work() -> None:
    """Ask durable authority immediately before a graph starts a paid call or effect.

    Independent account work has no graph admission. Graph callers retain no
    transaction while the provider answers; the marked invocation must never be
    automatically replayed after an unknown provider outcome.
    """
    authority = current_run_authority()
    if authority is None:
        return
    authority.require_current()
    async with get_db_context() as db:
        await ConversationExecutionRepository(db).require_current(authority.admission)
    authority.require_current()
    authority.external_work_started = True


async def _heartbeat(authority: RunAuthority, body: asyncio.Task[object]) -> None:
    """A failed supervision check revokes before cancelling the producer."""
    while True:
        await asyncio.sleep(settings.background_runs_heartbeat_seconds)
        try:
            async with get_db_context() as db:
                valid = await ConversationExecutionRepository(db).touch(authority.admission)
            if valid:
                await open_runtime_writes(await get_redis_cache(), authority.admission)
        except Exception as exc:
            logger.warning(
                "conversation_execution_heartbeat_failed",
                activity_id=str(authority.admission.activity_id),
                error_type=type(exc).__name__,
            )
            valid = False
        if not valid:
            authority.revoked = True
            authority.supervision_lost = True
            body.cancel()
            return


async def _finish_execution(
    authority: RunAuthority,
    heartbeat: asyncio.Task[None] | None,
) -> None:
    """Revoke, drain for the UI's bound, then retain ownership of an unknown stop."""
    if heartbeat is not None:
        await cancel_and_join(heartbeat)
    revoked = await _revoke_writes(authority)
    writers = tuple(task for task in authority.writers if not task.done())
    for task in writers:
        if not task.cancelling():
            task.cancel()
    if writers:
        _, pending = await asyncio.wait(writers, timeout=STREAM_TEARDOWN_WAIT_SECONDS)
        if pending:
            await _mark_recovering(authority)
            logger.warning(
                "conversation_execution_recovering",
                activity_id=str(authority.admission.activity_id),
                pending_writers=len(pending),
            )
            # This owner remains indexed and is drained on shutdown. Its task
            # inherits no graph authority and can only join/settle this admission.
            with run_authority_scope(None):
                safe_fire_and_forget(
                    _join_and_close(authority, writers),
                    name="conversation_execution_drain",
                )
            return
    if revoked and await _try_close(authority):
        return
    await _mark_recovering(authority)
    with run_authority_scope(None):
        safe_fire_and_forget(_retry_close(authority), name="conversation_execution_recovery")


async def _revoke_writes(authority: RunAuthority) -> bool:
    """Commit SQL revocation before Redis closure; either outage keeps the slot occupied."""
    try:
        async with get_db_context() as db:
            await ConversationExecutionRepository(db).mark_draining(authority.admission)
        # False means an even newer owner already replaced this grant. It
        # cannot authorize THIS invocation, so its writes are also revoked.
        await close_runtime_writes(await get_redis_cache(), authority.admission)
        return True
    except Exception as exc:
        logger.warning(
            "conversation_execution_revocation_failed",
            activity_id=str(authority.admission.activity_id),
            error_type=type(exc).__name__,
        )
        return False


async def _mark_recovering(authority: RunAuthority) -> None:
    """A database outage leaves the previous occupied phase, never a false closure."""
    try:
        async with get_db_context() as db:
            await ConversationExecutionRepository(db).mark_recovering(authority.admission)
    except Exception as exc:
        logger.warning(
            "conversation_execution_recovery_unrecorded",
            activity_id=str(authority.admission.activity_id),
            error_type=type(exc).__name__,
        )


async def _try_close(authority: RunAuthority) -> bool:
    """After actual joins, a lost commit acknowledgement is safe to retry conditionally."""
    try:
        await _close_execution(authority)
        return True
    except Exception as exc:
        logger.warning(
            "conversation_execution_closure_failed",
            activity_id=str(authority.admission.activity_id),
            error_type=type(exc).__name__,
        )
        return False


async def _retry_close(authority: RunAuthority) -> None:
    """Retry this owner's settlement only; cancellation leaves durable occupancy behind."""
    while True:
        if await _revoke_writes(authority) and await _try_close(authority):
            return
        await asyncio.sleep(settings.background_runs_heartbeat_seconds)


async def _join_and_close(
    authority: RunAuthority, writers: tuple[asyncio.Task[object], ...]
) -> None:
    """A second cancellation is not permission to release an unjoined writer."""

    async def join() -> None:
        await asyncio.gather(*writers, return_exceptions=True)

    await finish_owned_task(asyncio.create_task(join()))
    await _retry_close(authority)


async def _close_execution(authority: RunAuthority, *, announce: bool = True) -> None:
    """A stale finalizer cannot close another invocation, even with the same run id.

    The close writes how the run ended — an end its driver did not declare is an
    interrupted one — and settles the account's waiting messages in the same
    transaction; once committed, the release is announced (ADR-384).
    """
    authority.clear_payloads()
    admission = authority.admission
    end = authority.end or RunEnd.INTERRUPTED
    settled = NOTHING_SETTLED
    try:
        async with get_db_context() as db:
            # The keep of a waiting message decides under this lock (ADR-384): a message
            # kept while this close waits is settled by it, never left behind it.
            await hold_owner_lock(db, CONVERSATION_OWNER_LOCK_SCOPE, admission.target.owner_id)
            closed = await ConversationExecutionRepository(db).close_owned(admission, end=end)
            if closed:
                settled = await WaitingMessageRepository(db).settle_release(
                    admission.target.owner_id, admission.stream_id, end
                )
    finally:
        # Closed, or left to a retry that owns no task the drain could stop.
        _give_back(admission)
    count_settled(settled)
    logger.info(
        "conversation_execution_closed",
        activity_id=str(admission.activity_id),
        closed=closed,
        end=end.value,
    )
    if closed and announce:
        announce_release(admission.target.owner_id, end, settled.held_ids)
