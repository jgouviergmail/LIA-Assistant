"""A conversation keeps of its checkpoint history only what its next turn reads (ADR-022).

Every step of every turn saves a checkpoint, and nothing removed one before its
conversation was reset: in production the history weighed a thousand times the state the
turns actually read. The history of a runtime nothing runs on is pruned to its latest
checkpoint, through a fence that shares ONE snapshot and ONE transaction with the prune.

These tests hold that fence on real PostgreSQL, against a twin that was never pruned:
what waits for the person still waits, what a later turn saves meanwhile survives, a
runtime in use or retired is left alone, a retirement waits for a prune in flight and is
never waited for, and nothing a turn writes on its conversation waits for a prune.
"""

from __future__ import annotations

import asyncio
import operator
from collections.abc import AsyncIterator
from typing import Annotated, Any, TypedDict
from uuid import UUID, uuid4

import pytest
import pytest_asyncio
from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph
from langgraph.types import Command, interrupt
from psycopg import AsyncConnection
from psycopg.rows import DictRow, dict_row
from sqlalchemy.ext.asyncio import AsyncEngine

from src.core.conversation_target import ConversationRef
from src.domains.conversations.checkpoint_pruning import (
    PruneOutcome,
    prunable_runtimes,
    prune_idle_runtime,
)
from src.domains.conversations.instrumented_checkpointer import InstrumentedAsyncPostgresSaver
from src.domains.conversations.runtime_identity import checkpoint_config
from src.domains.conversations.runtime_persistence import idle_runtime_snapshot
from tests.fixtures.persisted_runtimes import admitted_runtime, persist_runtime_targets

pytestmark = pytest.mark.integration

#: More candidates than any run of this suite leaves behind.
_EVERY_CANDIDATE = 100_000


class _Turn(TypedDict):
    """A turn of three steps: each one saves a checkpoint and a value of its own."""

    trail: Annotated[list[str], operator.add]
    answer: str


def _step(name: str) -> Any:
    def node(_state: _Turn) -> dict[str, list[str]]:
        return {"trail": [name]}

    return node


def _confirm(_state: _Turn) -> dict[str, Any]:
    return {"trail": ["c"], "answer": str(interrupt("ok?"))}


def _graph(saver: AsyncPostgresSaver, *, asks: bool = False) -> CompiledStateGraph[Any, Any]:
    """Three steps in a row; the last one asks the person when ``asks``."""
    builder = StateGraph(_Turn)
    builder.add_node("a", _step("a"))
    builder.add_node("b", _step("b"))
    builder.add_node("c", _confirm if asks else _step("c"))
    builder.add_edge(START, "a")
    builder.add_edge("a", "b")
    builder.add_edge("b", "c")
    builder.add_edge("c", END)
    return builder.compile(checkpointer=saver)


def _asking_in_a_subgraph(saver: AsyncPostgresSaver) -> CompiledStateGraph[Any, Any]:
    """A step, then a subgraph that asks the person: its checkpoints live in a namespace."""
    child = StateGraph(_Turn)
    child.add_node("c", _confirm)
    child.add_edge(START, "c")
    child.add_edge("c", END)
    parent = StateGraph(_Turn)
    parent.add_node("a", _step("a"))
    parent.add_node("question", child.compile())
    parent.add_edge(START, "a")
    parent.add_edge("a", "question")
    parent.add_edge("question", END)
    return parent.compile(checkpointer=saver)


@pytest_asyncio.fixture
async def saver(
    native_connection: AsyncConnection[DictRow],
) -> AsyncIterator[InstrumentedAsyncPostgresSaver]:
    """LIA's own saver, on a connection of the disposable database."""
    yield InstrumentedAsyncPostgresSaver(native_connection)


@pytest_asyncio.fixture
async def targets(
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
    saver: InstrumentedAsyncPostgresSaver,
) -> AsyncIterator[list[ConversationRef]]:
    """Three conversations of three accounts, their threads removed afterwards."""
    created = await persist_runtime_targets(async_engine, committed_user_ids, count=3)
    removed: list[UUID] = [target.runtime_id for target in created]
    try:
        yield created
    finally:
        for runtime_id in removed:
            await saver.adelete_thread(str(runtime_id))


async def _turn(
    engine: AsyncEngine, graph: CompiledStateGraph[Any, Any], target: ConversationRef, given: Any
) -> dict[str, Any]:
    """One turn, admitted and closed like a real one."""
    async with admitted_runtime(engine, target):
        result = await graph.ainvoke(given, checkpoint_config(target))
    assert isinstance(result, dict)
    return result


async def _lived(
    engine: AsyncEngine, saver: AsyncPostgresSaver, target: ConversationRef, *, turns: int = 2
) -> None:
    """``turns`` whole turns on ``target``."""
    for _ in range(turns):
        await _turn(engine, _graph(saver), target, {"trail": [], "answer": ""})


async def _rows(connection: AsyncConnection[DictRow], runtime_id: UUID) -> dict[str, int]:
    """How many rows of each checkpoint table the thread holds, and its root points."""
    cursor = await connection.execute(
        "SELECT "
        "(SELECT count(*) FROM checkpoints WHERE thread_id = %(t)s) AS checkpoints, "
        "(SELECT count(*) FROM checkpoints WHERE thread_id = %(t)s AND checkpoint_ns = '') "
        "AS root, "
        "(SELECT count(*) FROM checkpoint_blobs WHERE thread_id = %(t)s) AS blobs, "
        "(SELECT count(*) FROM checkpoint_writes WHERE thread_id = %(t)s) AS writes",
        {"t": str(runtime_id)},
    )
    row = await cursor.fetchone()
    assert row is not None
    return dict(row)


async def _blocked(observer: AsyncConnection[DictRow], waiting: AsyncConnection[Any]) -> bool:
    """Whether PostgreSQL holds ``waiting`` behind another transaction's lock."""
    cursor = await observer.execute(
        "SELECT cardinality(pg_blocking_pids(%s)) AS n", (waiting.info.backend_pid,)
    )
    row = await cursor.fetchone()
    return bool(row is not None and row["n"])


class TestWhatAPruneKeeps:
    async def test_a_pruned_conversation_lives_on_like_its_unpruned_twin(
        self,
        async_engine: AsyncEngine,
        native_connection: AsyncConnection[DictRow],
        saver: InstrumentedAsyncPostgresSaver,
        targets: list[ConversationRef],
    ) -> None:
        """Two turns, then a third that stops on a question: only one of the two is pruned."""
        pruned, twin, _ = targets
        asking = _graph(saver, asks=True)
        for target in (pruned, twin):
            await _lived(async_engine, saver, target)
            await _turn(async_engine, asking, target, {"trail": [], "answer": ""})
        before = await _rows(native_connection, pruned.runtime_id)

        assert await prune_idle_runtime(saver, pruned.runtime_id) is PruneOutcome.PRUNED

        after = await _rows(native_connection, pruned.runtime_id)
        assert before["root"] > 2 and after["root"] == 1
        assert after["blobs"] < before["blobs"]
        waiting, expected = [
            await asking.aget_state(checkpoint_config(target)) for target in (pruned, twin)
        ]
        assert waiting.values == expected.values and waiting.next == expected.next == ("c",)
        # An interrupt's id is drawn from its thread: the question is what must be the same.
        assert [[asked.value for asked in task.interrupts] for task in waiting.tasks] == [
            [asked.value for asked in task.interrupts] for task in expected.tasks
        ]
        assert [asked.value for task in waiting.tasks for asked in task.interrupts] == ["ok?"]
        answered = [
            await _turn(async_engine, asking, target, Command(resume="yes"))
            for target in (pruned, twin)
        ]
        assert answered[0] == answered[1] and answered[0]["answer"] == "yes"
        later = [
            await _turn(async_engine, _graph(saver), target, {"trail": [], "answer": ""})
            for target in (pruned, twin)
        ]
        assert later[0] == later[1]

    async def test_a_question_asked_in_a_subgraph_still_waits(
        self,
        async_engine: AsyncEngine,
        native_connection: AsyncConnection[DictRow],
        saver: InstrumentedAsyncPostgresSaver,
        targets: list[ConversationRef],
    ) -> None:
        """The subgraph's own namespace keeps what the answer resumes from."""
        pruned, twin, _ = targets
        asking = _asking_in_a_subgraph(saver)
        for target in (pruned, twin):
            await _lived(async_engine, saver, target)
            await _turn(async_engine, asking, target, {"trail": [], "answer": ""})
        before = await _rows(native_connection, pruned.runtime_id)
        assert before["checkpoints"] > before["root"], "the subgraph saved in no namespace"

        assert await prune_idle_runtime(saver, pruned.runtime_id) is PruneOutcome.PRUNED

        assert (await _rows(native_connection, pruned.runtime_id))["root"] == 1
        waiting, expected = [
            await asking.aget_state(checkpoint_config(target), subgraphs=True)
            for target in (pruned, twin)
        ]
        assert waiting.values == expected.values and waiting.next == expected.next
        assert [asked.value for task in waiting.tasks for asked in task.interrupts] == ["ok?"]
        answered = [
            await _turn(async_engine, asking, target, Command(resume="yes"))
            for target in (pruned, twin)
        ]
        assert answered[0] == answered[1] and answered[0]["answer"] == "yes"
        later = [
            await _turn(async_engine, _graph(saver), target, {"trail": [], "answer": ""})
            for target in (pruned, twin)
        ]
        assert later[0] == later[1]

    @pytest.mark.parametrize(
        "pruned_first",
        [False, True],
        ids=["before the prune removes anything", "while the prune holds its locks"],
    )
    async def test_what_a_turn_saves_during_a_prune_survives_it(
        self,
        async_engine: AsyncEngine,
        native_connection: AsyncConnection[DictRow],
        saver: InstrumentedAsyncPostgresSaver,
        targets: list[ConversationRef],
        test_database_url_sync: str,
        pruned_first: bool,
    ) -> None:
        """A turn admitted after the prune's snapshot runs whole, and never waits for it."""
        pruned, twin, _ = targets
        for target in (pruned, twin):
            await _lived(async_engine, saver, target)
        async with await AsyncConnection.connect(
            test_database_url_sync, autocommit=True, row_factory=dict_row
        ) as other:
            meanwhile = _graph(InstrumentedAsyncPostgresSaver(other))
            async with idle_runtime_snapshot(
                saver.conn, saver.lock, runtime_id=pruned.runtime_id
            ) as connection:
                native = AsyncPostgresSaver(connection, serde=saver.serde)
                if pruned_first:
                    await native.aprune([str(pruned.runtime_id)], strategy="keep_latest")
                async with asyncio.timeout(20):
                    for target in (pruned, twin):
                        await _turn(async_engine, meanwhile, target, {"trail": [], "answer": ""})
                grown = await _rows(other, pruned.runtime_id)
                if not pruned_first:
                    await native.aprune([str(pruned.runtime_id)], strategy="keep_latest")

        left = await _rows(native_connection, pruned.runtime_id)
        assert 1 < left["root"] < grown["root"]
        states = [
            await _graph(saver).aget_state(checkpoint_config(target)) for target in (pruned, twin)
        ]
        assert states[0].values == states[1].values
        assert states[0].values["trail"] == ["a", "b", "c"] * 3
        later = [
            await _turn(async_engine, _graph(saver), target, {"trail": [], "answer": ""})
            for target in (pruned, twin)
        ]
        assert later[0] == later[1]


class TestWhatAPruneLeavesAlone:
    async def test_a_runtime_a_turn_runs_on(
        self,
        async_engine: AsyncEngine,
        native_connection: AsyncConnection[DictRow],
        saver: InstrumentedAsyncPostgresSaver,
        targets: list[ConversationRef],
    ) -> None:
        target = targets[0]
        await _lived(async_engine, saver, target)
        before = await _rows(native_connection, target.runtime_id)

        async with admitted_runtime(async_engine, target):
            outcome = await prune_idle_runtime(saver, target.runtime_id)

        assert outcome is PruneOutcome.IN_USE
        assert await _rows(native_connection, target.runtime_id) == before

    @pytest.mark.parametrize(
        "retirement",
        [
            "UPDATE conversations SET runtime_id = gen_random_uuid(), revision = revision + 1 "
            "WHERE id = %s",
            "UPDATE conversations SET deleted_at = now(), title = 'retired' WHERE id = %s",
        ],
        ids=["reset", "deleted"],
    )
    async def test_a_runtime_its_conversation_retired(
        self,
        async_engine: AsyncEngine,
        native_connection: AsyncConnection[DictRow],
        saver: InstrumentedAsyncPostgresSaver,
        targets: list[ConversationRef],
        retirement: str,
    ) -> None:
        """A reset names a new runtime, a delete none: the thread is its cleanup's, whole."""
        target = targets[0]
        await _lived(async_engine, saver, target)
        before = await _rows(native_connection, target.runtime_id)
        await native_connection.execute(retirement, (target.id,))

        assert await prune_idle_runtime(saver, target.runtime_id) is PruneOutcome.RETIRED
        assert await _rows(native_connection, target.runtime_id) == before

    async def test_a_runtime_nobody_names(self, saver: InstrumentedAsyncPostgresSaver) -> None:
        assert await prune_idle_runtime(saver, uuid4()) is PruneOutcome.RETIRED


class TestAPruneBesideARetirement:
    async def test_a_retirement_in_flight_is_never_waited_for(
        self,
        async_engine: AsyncEngine,
        native_connection: AsyncConnection[DictRow],
        saver: InstrumentedAsyncPostgresSaver,
        targets: list[ConversationRef],
        test_database_url_sync: str,
    ) -> None:
        """A reset holds the conversation: the prune says so at once and tries again later."""
        target = targets[0]
        await _lived(async_engine, saver, target)
        before = await _rows(native_connection, target.runtime_id)
        async with await AsyncConnection.connect(
            test_database_url_sync, autocommit=True, row_factory=dict_row
        ) as resetting:
            async with resetting.transaction():
                await resetting.execute(
                    "SELECT id FROM conversations WHERE id = %s FOR UPDATE", (target.id,)
                )
                async with asyncio.timeout(5):
                    outcome = await prune_idle_runtime(saver, target.runtime_id)

        assert outcome is PruneOutcome.CONTENDED
        assert await _rows(native_connection, target.runtime_id) == before
        assert await prune_idle_runtime(saver, target.runtime_id) is PruneOutcome.PRUNED

    async def test_a_retirement_waits_for_a_prune_in_flight(
        self,
        async_engine: AsyncEngine,
        saver: InstrumentedAsyncPostgresSaver,
        targets: list[ConversationRef],
        test_database_url_sync: str,
    ) -> None:
        """As it waits for a native write: it cannot slip between the fence and the commit."""
        target = targets[0]
        await _lived(async_engine, saver, target)
        async with (
            await AsyncConnection.connect(
                test_database_url_sync, autocommit=True, row_factory=dict_row
            ) as resetting,
            await AsyncConnection.connect(
                test_database_url_sync, autocommit=True, row_factory=dict_row
            ) as observer,
        ):

            async def reset() -> None:
                await resetting.execute(
                    "UPDATE conversations SET runtime_id = %s, revision = revision + 1 "
                    "WHERE id = %s",
                    (uuid4(), target.id),
                )

            task: asyncio.Task[None] | None = None
            try:
                async with idle_runtime_snapshot(
                    saver.conn, saver.lock, runtime_id=target.runtime_id
                ):
                    task = asyncio.create_task(reset())
                    async with asyncio.timeout(5):
                        while not await _blocked(observer, resetting):
                            assert not task.done(), "A reset crossed a prune in flight"
                            await asyncio.sleep(0.01)
                await task
            finally:
                if task is not None and not task.done():
                    task.cancel()
                if task is not None:
                    await asyncio.gather(task, return_exceptions=True)

    async def test_what_a_turn_writes_on_its_conversation_never_waits_for_a_prune(
        self,
        async_engine: AsyncEngine,
        native_connection: AsyncConnection[DictRow],
        saver: InstrumentedAsyncPostgresSaver,
        targets: list[ConversationRef],
        test_database_url_sync: str,
    ) -> None:
        """A message count, a title: the row's ordinary columns stay free while a prune runs."""
        target = targets[0]
        await _lived(async_engine, saver, target)
        async with await AsyncConnection.connect(
            test_database_url_sync, autocommit=True, row_factory=dict_row
        ) as writing:
            async with idle_runtime_snapshot(
                saver.conn, saver.lock, runtime_id=target.runtime_id
            ) as connection:
                async with asyncio.timeout(5):
                    await writing.execute(
                        "UPDATE conversations SET message_count = message_count + 1 WHERE id = %s",
                        (target.id,),
                    )
                await AsyncPostgresSaver(connection, serde=saver.serde).aprune(
                    [str(target.runtime_id)], strategy="keep_latest"
                )

        assert (await _rows(native_connection, target.runtime_id))["root"] == 1


class TestWhichRuntimesAreOffered:
    async def test_idle_current_runtimes_that_hold_a_history_and_no_other(
        self,
        async_engine: AsyncEngine,
        native_connection: AsyncConnection[DictRow],
        saver: InstrumentedAsyncPostgresSaver,
        targets: list[ConversationRef],
    ) -> None:
        idle, busy, retired = targets
        mine = {target.runtime_id for target in targets}
        for target in targets:
            await _lived(async_engine, saver, target)
        await native_connection.execute(
            "UPDATE conversations SET deleted_at = now(), title = 'retired' WHERE id = %s",
            (retired.id,),
        )

        async with admitted_runtime(async_engine, busy):
            offered = set(await prunable_runtimes(saver, limit=_EVERY_CANDIDATE))

        assert offered & mine == {idle.runtime_id}

    async def test_a_pruned_runtime_is_not_offered_again(
        self,
        async_engine: AsyncEngine,
        saver: InstrumentedAsyncPostgresSaver,
        targets: list[ConversationRef],
    ) -> None:
        """Whole turns or a turn stopped on a question: one prune leaves nothing to prune."""
        whole, asked, _ = targets
        await _lived(async_engine, saver, whole)
        await _lived(async_engine, saver, asked)
        await _turn(async_engine, _graph(saver, asks=True), asked, {"trail": [], "answer": ""})
        mine = {whole.runtime_id, asked.runtime_id}
        assert set(await prunable_runtimes(saver, limit=_EVERY_CANDIDATE)) >= mine

        for runtime_id in mine:
            assert await prune_idle_runtime(saver, runtime_id) is PruneOutcome.PRUNED

        assert not set(await prunable_runtimes(saver, limit=_EVERY_CANDIDATE)) & mine

    async def test_no_more_than_asked(
        self,
        async_engine: AsyncEngine,
        saver: InstrumentedAsyncPostgresSaver,
        targets: list[ConversationRef],
    ) -> None:
        for target in targets:
            await _lived(async_engine, saver, target)

        assert len(await prunable_runtimes(saver, limit=2)) == 2
