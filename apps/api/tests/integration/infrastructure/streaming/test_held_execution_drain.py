"""A stopping worker closes what it holds before its pools go (ADR-117 amendment 2026-12-04).

Uvicorn kills the worker once its lifespan returns: a close that has not run by
then never runs, and the account stays occupied until an operator proves the
worker stopped (ADR-378). These contracts run the shutdown drain on real
PostgreSQL and Redis; ``test_held_execution_drain_process`` proves the same on a
real uvicorn process that receives a real stop signal.
"""

import asyncio
from collections.abc import AsyncGenerator
from typing import Any
from uuid import UUID, uuid4

import pytest
from redis.asyncio import Redis
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from src.core.conversation_execution import (
    AdmissionsClosed,
    ExecutionPhase,
    RunAdmission,
    RunEnd,
)
from src.core.run_authority import track_graph_writer
from src.core.worker_identity import WORKER_BOOT_ID
from src.domains.agents.api.background_runner import spawn_chat_run_producer
from src.domains.agents.api.schemas import ChatStreamChunk
from src.domains.conversations.execution_models import ConversationExecution
from src.domains.conversations.execution_repository import ConversationExecutionRepository
from src.infrastructure.async_utils import finish_owned_task
from src.infrastructure.streaming import run_admission
from src.infrastructure.streaming.run_admission import (
    HeldDrain,
    drain_held_executions,
    execution_for_turn,
    report_executions_left_open,
    reserve_execution,
)
from src.infrastructure.streaming.run_stream_broker import RunStreamEvent, subscribe
from tests.fixtures.conversation_executions import redis_client as redis_client
from tests.fixtures.conversation_executions import reserved as reserved
from tests.fixtures.persisted_runtimes import persist_runtime_targets

pytestmark = pytest.mark.integration


@pytest.fixture
async def relayed(reserved: RunAdmission, async_engine: AsyncEngine) -> RunAdmission:
    """A reconnectable invocation on a fresh account; the fixture's own slot is closed."""
    async with AsyncSession(async_engine) as db:
        await ConversationExecutionRepository(db).close_owned(reserved, end=RunEnd.NORMAL)
        await db.commit()
    admission = await reserve_execution(
        reserved.target,
        run_id=reserved.run_id,
        stream_id=str(uuid4()),
        relayed=True,
        cancellable=True,
    )
    assert isinstance(admission, RunAdmission)
    return admission


def token(content: str) -> ChatStreamChunk:
    return ChatStreamChunk(type="token", content=content, metadata=None)


async def row_of(engine: AsyncEngine, activity_id: UUID) -> tuple[ExecutionPhase, RunEnd | None]:
    async with AsyncSession(engine) as db:
        found = (
            await db.execute(
                select(ConversationExecution.phase, ConversationExecution.end_state).where(
                    ConversationExecution.id == activity_id
                )
            )
        ).one()
    return ExecutionPhase(found.phase), RunEnd(found.end_state) if found.end_state else None


async def collect(redis: Redis, stream_id: str) -> list[RunStreamEvent]:
    async with asyncio.timeout(5):
        return [event async for event in subscribe(redis, stream_id) if event.kind != "keepalive"]


async def join(*tasks: asyncio.Task[Any]) -> None:
    """Never leave a test's task to a later loop."""
    for task in tasks:
        if not task.done():
            task.cancel()
    await asyncio.gather(*tasks, return_exceptions=True)


async def test_a_producer_still_running_at_the_stop_is_closed_as_interrupted(
    relayed: RunAdmission, async_engine: AsyncEngine, redis_client: Redis
) -> None:
    running = asyncio.Event()
    archived: list[tuple[str, str]] = []

    async def finalize(content: str, reason: str) -> None:
        archived.append((content, reason))

    async def stream() -> AsyncGenerator[ChatStreamChunk]:
        yield token("partial")
        running.set()
        await asyncio.Event().wait()

    producer = spawn_chat_run_producer(
        chat_stream=stream(), admission=relayed, session_id="s", finalize_partial=finalize
    )
    try:
        await asyncio.wait_for(running.wait(), 5)
        assert await drain_held_executions(timeout=0) == HeldDrain(held=1, stopped=1, unjoined=0)
        assert producer.cancelled()
        assert await row_of(async_engine, relayed.activity_id) == (
            ExecutionPhase.CLOSED,
            RunEnd.INTERRUPTED,
        )
        assert archived == [("partial", "killed")]
        events = await collect(redis_client, relayed.stream_id)
        assert events[-1].kind == "end" and events[-1].payload == "killed"
    finally:
        await join(producer)


async def test_an_execution_that_ends_within_the_wait_is_left_to_end_normally(
    relayed: RunAdmission, async_engine: AsyncEngine
) -> None:
    release = asyncio.Event()

    async def stream() -> AsyncGenerator[ChatStreamChunk]:
        yield token("answer")
        await release.wait()

    producer = spawn_chat_run_producer(chat_stream=stream(), admission=relayed, session_id="s")
    try:
        asyncio.get_running_loop().call_later(0.1, release.set)
        drain = await drain_held_executions(timeout=5)
        assert drain == HeldDrain(held=1, stopped=0, unjoined=0)
        assert producer.done() and not producer.cancelled()
        assert await row_of(async_engine, relayed.activity_id) == (
            ExecutionPhase.CLOSED,
            RunEnd.NORMAL,
        )
    finally:
        await join(producer)


async def test_the_wait_ends_one_account_and_the_stop_closes_the_other(
    relayed: RunAdmission, async_engine: AsyncEngine, committed_user_ids: list[UUID]
) -> None:
    (target,) = await persist_runtime_targets(async_engine, committed_user_ids, count=1)
    second = await reserve_execution(
        target, run_id=str(uuid4()), stream_id=str(uuid4()), relayed=True
    )
    assert isinstance(second, RunAdmission)
    release = asyncio.Event()

    async def stream(finished: asyncio.Event) -> AsyncGenerator[ChatStreamChunk]:
        yield token("started")
        await finished.wait()

    fast = spawn_chat_run_producer(
        chat_stream=stream(release), admission=relayed, session_id="fast"
    )
    slow = spawn_chat_run_producer(
        chat_stream=stream(asyncio.Event()), admission=second, session_id="slow"
    )
    try:
        asyncio.get_running_loop().call_later(0.1, release.set)
        drain = await drain_held_executions(timeout=1)
        assert drain == HeldDrain(held=2, stopped=1, unjoined=0)
        assert await row_of(async_engine, relayed.activity_id) == (
            ExecutionPhase.CLOSED,
            RunEnd.NORMAL,
        )
        assert await row_of(async_engine, second.activity_id) == (
            ExecutionPhase.CLOSED,
            RunEnd.INTERRUPTED,
        )
    finally:
        await join(fast, slow)


async def test_an_out_of_turn_owner_is_stopped_like_a_producer(
    reserved: RunAdmission, async_engine: AsyncEngine, committed_user_ids: list[UUID]
) -> None:
    """``execution_for_turn`` admits and owns in the caller's own task (routines, channels)."""
    (target,) = await persist_runtime_targets(async_engine, committed_user_ids, count=1)
    entered = asyncio.Event()
    owned: list[RunAdmission] = []

    async def internal_turn() -> None:
        async with execution_for_turn(
            target.owner_id, target=target, admission=None, run_id=None, language=None
        ) as authority:
            owned.append(authority.admission)
            entered.set()
            await asyncio.Event().wait()

    turn = asyncio.create_task(internal_turn())
    try:
        await asyncio.wait_for(entered.wait(), 5)
        assert await drain_held_executions(timeout=0) == HeldDrain(held=1, stopped=1, unjoined=0)
        assert turn.cancelled()
        assert await row_of(async_engine, owned[0].activity_id) == (
            ExecutionPhase.CLOSED,
            RunEnd.INTERRUPTED,
        )
    finally:
        await join(turn)


async def test_a_stopped_owner_unwinds_as_the_persons_stop_lets_it(
    reserved: RunAdmission, async_engine: AsyncEngine, committed_user_ids: list[UUID]
) -> None:
    """Cancelled as a Stop cancels: its own unwinding still acts under its authority.

    What a run files on its way out (a partial answer, a routine's settlement) asks
    its authority; revoked ahead of the cancellation, that question would raise in
    place of the cancellation and turn a stop into a failure.
    """
    (target,) = await persist_runtime_targets(async_engine, committed_user_ids, count=1)
    entered = asyncio.Event()
    unwound: list[bool] = []

    async def internal_turn() -> None:
        async with execution_for_turn(
            target.owner_id, target=target, admission=None, run_id=None, language=None
        ) as authority:
            try:
                entered.set()
                await asyncio.Event().wait()
            finally:
                authority.require_current()
                unwound.append(True)

    turn = asyncio.create_task(internal_turn())
    try:
        await asyncio.wait_for(entered.wait(), 5)
        assert await drain_held_executions(timeout=0) == HeldDrain(held=1, stopped=1, unjoined=0)
        assert turn.cancelled()
        assert unwound == [True]
    finally:
        await join(turn)


async def test_a_requester_still_holding_its_reservation_gives_it_back(
    reserved: RunAdmission, async_engine: AsyncEngine, committed_user_ids: list[UUID]
) -> None:
    """Reserved, not yet handed over: the requester's own release runs under the stop."""
    (target,) = await persist_runtime_targets(async_engine, committed_user_ids, count=1)
    holding = asyncio.Event()
    admissions: list[RunAdmission] = []

    async def requester() -> None:
        admission = await reserve_execution(
            target, run_id=str(uuid4()), stream_id=str(uuid4()), relayed=False
        )
        assert isinstance(admission, RunAdmission)
        admissions.append(admission)
        try:
            holding.set()
            await asyncio.Event().wait()  # preparing the turn, as a request does
        finally:
            await finish_owned_task(
                asyncio.create_task(run_admission.release_unstarted_execution(admission))
            )

    task = asyncio.create_task(requester())
    try:
        await asyncio.wait_for(holding.wait(), 5)
        assert await drain_held_executions(timeout=0) == HeldDrain(held=1, stopped=1, unjoined=0)
        assert task.cancelled()
        assert await row_of(async_engine, admissions[0].activity_id) == (
            ExecutionPhase.CLOSED,
            RunEnd.UNSTARTED,
        )
    finally:
        await join(task)


async def test_a_stopping_worker_reserves_nothing_even_mid_commit(
    reserved: RunAdmission,
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A commit the stop overtook gives its admission back; a later request is refused."""
    (target,) = await persist_runtime_targets(async_engine, committed_user_ids, count=1)
    actual_admit = ConversationExecutionRepository.admit

    async def admit_while_the_stop_lands(
        self: ConversationExecutionRepository, *args: Any, **kwargs: Any
    ) -> Any:
        admitted = await actual_admit(self, *args, **kwargs)
        run_admission._gate.close()  # the drain's stop, between this flush and its check
        return admitted

    monkeypatch.setattr(ConversationExecutionRepository, "admit", admit_while_the_stop_lands)
    with pytest.raises(AdmissionsClosed):
        await reserve_execution(target, run_id=str(uuid4()), stream_id=str(uuid4()), relayed=False)
    async with AsyncSession(async_engine) as db:
        assert await ConversationExecutionRepository(db).active_for_owner(target.owner_id) is None
    monkeypatch.setattr(ConversationExecutionRepository, "admit", actual_admit)
    with pytest.raises(AdmissionsClosed):
        await reserve_execution(target, run_id=str(uuid4()), stream_id=str(uuid4()), relayed=False)
    async with AsyncSession(async_engine) as db:
        assert await ConversationExecutionRepository(db).active_for_owner(target.owner_id) is None


async def test_a_writer_that_never_joins_leaves_its_account_occupied_and_named(
    relayed: RunAdmission, async_engine: AsyncEngine, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The honest unknown stays for the runbook, and the shutdown names it."""
    monkeypatch.setattr(run_admission, "STREAM_TEARDOWN_WAIT_SECONDS", 0.05)
    running, let_go = asyncio.Event(), asyncio.Event()
    writers: list[asyncio.Task[None]] = []

    async def stubborn() -> None:
        while True:
            try:
                await asyncio.sleep(3600)
            except asyncio.CancelledError:
                if let_go.is_set():
                    raise

    async def stream() -> AsyncGenerator[ChatStreamChunk]:
        writers.append(track_graph_writer(asyncio.create_task(stubborn())))
        yield token("partial")
        running.set()
        await asyncio.Event().wait()

    producer = spawn_chat_run_producer(chat_stream=stream(), admission=relayed, session_id="s")
    try:
        await asyncio.wait_for(running.wait(), 5)
        assert await drain_held_executions(timeout=0) == HeldDrain(held=1, stopped=1, unjoined=0)
        assert await row_of(async_engine, relayed.activity_id) == (
            ExecutionPhase.RECOVERING,
            None,
        )
        async with AsyncSession(async_engine) as db:
            left = await ConversationExecutionRepository(db).open_for_worker(WORKER_BOOT_ID)
        assert (relayed.activity_id, ExecutionPhase.RECOVERING) in left
        assert await report_executions_left_open() >= 1
    finally:
        let_go.set()
        await join(producer, *writers)
        # The owned joiner closes it once the writer really ended.
        async with asyncio.timeout(10):
            while (await row_of(async_engine, relayed.activity_id))[0] != ExecutionPhase.CLOSED:
                await asyncio.sleep(0.05)
