"""Checkpoint threads nothing names leave with revision ``53508c84d3c1`` (ADR-022).

A sub-loop once saved its checkpoints under a thread of its own, and a thread could outlive
what named it. Nothing reads those threads and no door removes them: the write fence refuses
any thread that is not a conversation's runtime (``runtime_identity.checkpoint_identity``),
and the prune and the cleanup both start from a conversation.

What must hold on real PostgreSQL: a thread no conversation runs on and no unfinished
operation still owes leaves the three tables; every other thread stays whole.

The revision runs here inside a transaction that is rolled back: the database is shared with
the rest of the suite, and the threads another test left behind are not this test's to remove.
"""

from __future__ import annotations

import operator
from collections.abc import AsyncIterator, Callable
from datetime import UTC, datetime
from typing import Annotated, Any, TypedDict
from uuid import UUID, uuid4

import pytest
import pytest_asyncio
from alembic.migration import MigrationContext
from alembic.operations import Operations
from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from langgraph.graph import END, START, StateGraph
from psycopg import AsyncConnection
from psycopg.rows import DictRow
from sqlalchemy import text, update
from sqlalchemy.engine import Connection
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from src.core.conversation_target import ConversationRef
from src.domains.conversations.cleanup_contracts import (
    CleanupPhase,
    CleanupState,
    ConversationAction,
)
from src.domains.conversations.cleanup_models import ConversationOperation
from src.domains.conversations.models import Conversation
from tests.fixtures.persisted_runtimes import persist_runtime_targets
from tests.helpers.alembic_migrations import load_migration

pytestmark = pytest.mark.integration

REVISION = load_migration("2026_12_23_1320-53508c84d3c1_remove_unnamed_checkpoint_threads.py")
TABLES = ("checkpoints", "checkpoint_blobs", "checkpoint_writes")
UNFINISHED = tuple(state for state in CleanupState if state is not CleanupState.SUCCEEDED)


class _Trail(TypedDict):
    trail: Annotated[list[str], operator.add]


def _step(name: str) -> Callable[[_Trail], dict[str, list[str]]]:
    def node(_state: _Trail) -> dict[str, list[str]]:
        return {"trail": [name]}

    return node


async def _save_a_turn(connection: AsyncConnection[DictRow], thread: str) -> None:
    """Two steps under ``thread``, saved by the library's own saver as a sub-loop saved them."""
    builder = StateGraph(_Trail)
    builder.add_node("a", _step("a"))
    builder.add_node("b", _step("b"))
    builder.add_edge(START, "a")
    builder.add_edge("a", "b")
    builder.add_edge("b", END)
    graph = builder.compile(checkpointer=AsyncPostgresSaver(connection))
    await graph.ainvoke({"trail": []}, {"configurable": {"thread_id": thread}})


class _Threads:
    """The threads one test saves, removed afterwards whatever the revision left."""

    def __init__(self, connection: AsyncConnection[DictRow]) -> None:
        self._connection = connection
        self.saved: list[str] = []

    async def save(self, thread: str) -> str:
        self.saved.append(thread)
        await _save_a_turn(self._connection, thread)
        return thread

    async def remove(self) -> None:
        for table in TABLES:
            await self._connection.execute(
                f"DELETE FROM {table} WHERE thread_id = ANY(%s)",  # noqa: S608 - a constant table
                (self.saved,),
            )


@pytest_asyncio.fixture
async def threads(native_connection: AsyncConnection[DictRow]) -> AsyncIterator[_Threads]:
    saved = _Threads(native_connection)
    try:
        yield saved
    finally:
        await saved.remove()


@pytest_asyncio.fixture
async def conversations(
    async_engine: AsyncEngine, committed_user_ids: list[UUID]
) -> list[ConversationRef]:
    """Three conversations of three accounts, removed with their accounts."""
    return await persist_runtime_targets(async_engine, committed_user_ids, count=3)


@pytest_asyncio.fixture
async def operations(async_engine: AsyncEngine) -> AsyncIterator[list[UUID]]:
    """The operations a test files, removed afterwards: no account's removal erases one."""
    filed: list[UUID] = []
    try:
        yield filed
    finally:
        async with AsyncSession(async_engine) as db:
            await db.execute(
                text("DELETE FROM conversation_operations WHERE id = ANY(:ids)"), {"ids": filed}
            )
            await db.commit()


async def _file_operation(
    engine: AsyncEngine, filed: list[UUID], *, runtime_id: UUID, state: CleanupState
) -> None:
    """A reset's receipt for the runtime it retired, in the state given."""
    finished = state is CleanupState.SUCCEEDED
    claimed = state is CleanupState.RUNNING
    operation = ConversationOperation(
        id=uuid4(),
        user_id=uuid4(),
        request_id=uuid4(),
        conversation_id=uuid4(),
        action=ConversationAction.RESET,
        conversation_kind="secondary",
        old_revision=1,
        new_revision=2,
        runtime_id=runtime_id,
        attachment_ids=[],
        state=state,
        phase=CleanupPhase.COMPLETE if finished else CleanupPhase.CHECKPOINT,
        owner_token=uuid4() if claimed else None,
        claim_until=datetime.now(UTC) if claimed else None,
        completed_at=datetime.now(UTC) if finished else None,
    )
    filed.append(operation.id)
    async with AsyncSession(engine) as db:
        db.add(operation)
        await db.commit()


async def _left_after(
    engine: AsyncEngine, step: Callable[[], None], threads: list[str], *, times: int = 1
) -> dict[str, set[str]]:
    """Which of ``threads`` each table still holds once ``step`` ran, nothing being kept."""

    def run(connection: Connection) -> dict[str, set[str]]:
        context = MigrationContext.configure(connection)
        with Operations.context(context):
            for _ in range(times):
                step()
        return {
            table: set(
                connection.execute(
                    text(
                        f"SELECT DISTINCT thread_id FROM {table} WHERE thread_id = ANY(:t)"
                    ),  # noqa: S608
                    {"t": threads},
                ).scalars()
            )
            for table in TABLES
        }

    async with engine.connect() as connection:
        transaction = await connection.begin()
        try:
            return await connection.run_sync(run)
        finally:
            await transaction.rollback()


def _everywhere(*threads: str) -> dict[str, set[str]]:
    return dict.fromkeys(TABLES, set(threads))


@pytest.mark.parametrize("shape", ["subagent_{}", "skill_react_{}", "{}"])
async def test_a_thread_nothing_names_leaves_the_three_tables(
    async_engine: AsyncEngine, threads: _Threads, conversations: list[ConversationRef], shape: str
) -> None:
    unnamed = await threads.save(shape.format(uuid4()))
    kept = await threads.save(str(conversations[0].runtime_id))
    before = await _left_after(async_engine, lambda: None, threads.saved)
    assert before == _everywhere(unnamed, kept), "a saved turn writes the three tables"

    assert await _left_after(async_engine, REVISION.upgrade, threads.saved) == _everywhere(kept)


async def test_the_thread_of_a_conversation_stays_once_the_conversation_is_deleted(
    async_engine: AsyncEngine, threads: _Threads, conversations: list[ConversationRef]
) -> None:
    """A deleted conversation keeps its row, and its thread is its cleanup's to remove."""
    deleted = conversations[1]
    async with AsyncSession(async_engine) as db:
        await db.execute(
            update(Conversation)
            .where(Conversation.id == deleted.id)
            .values(deleted_at=datetime.now(UTC))
        )
        await db.commit()
    kept = await threads.save(str(deleted.runtime_id))

    assert await _left_after(async_engine, REVISION.upgrade, threads.saved) == _everywhere(kept)


@pytest.mark.parametrize("state", UNFINISHED)
async def test_a_thread_an_unfinished_operation_still_owes_stays(
    async_engine: AsyncEngine, threads: _Threads, operations: list[UUID], state: CleanupState
) -> None:
    retired = uuid4()
    await _file_operation(async_engine, operations, runtime_id=retired, state=state)
    owed = await threads.save(str(retired))

    assert await _left_after(async_engine, REVISION.upgrade, threads.saved) == _everywhere(owed)


async def test_a_thread_only_a_finished_operation_names_leaves(
    async_engine: AsyncEngine, threads: _Threads, operations: list[UUID]
) -> None:
    retired = uuid4()
    await _file_operation(
        async_engine, operations, runtime_id=retired, state=CleanupState.SUCCEEDED
    )
    await threads.save(str(retired))

    assert await _left_after(async_engine, REVISION.upgrade, threads.saved) == _everywhere()


async def test_a_thread_named_by_a_conversation_s_id_alone_leaves(
    async_engine: AsyncEngine, threads: _Threads, conversations: list[ConversationRef]
) -> None:
    """A conversation's own identifier names no thread: only its runtime does (ADR-378)."""
    conversation = conversations[2]
    assert conversation.id != conversation.runtime_id
    await threads.save(str(conversation.id))

    assert await _left_after(async_engine, REVISION.upgrade, threads.saved) == _everywhere()


async def test_values_and_writes_left_without_a_checkpoint_leave_too(
    async_engine: AsyncEngine,
    native_connection: AsyncConnection[DictRow],
    threads: _Threads,
) -> None:
    unnamed = await threads.save(f"browser_{uuid4()}")
    await native_connection.execute("DELETE FROM checkpoints WHERE thread_id = %s", (unnamed,))
    before = await _left_after(async_engine, lambda: None, threads.saved)
    assert before == {**_everywhere(unnamed), "checkpoints": set()}

    assert await _left_after(async_engine, REVISION.upgrade, threads.saved) == _everywhere()


async def test_a_second_run_and_the_downgrade_change_nothing(
    async_engine: AsyncEngine, threads: _Threads, conversations: list[ConversationRef]
) -> None:
    await threads.save(f"mcp_react_{uuid4()}")
    kept = await threads.save(str(conversations[0].runtime_id))

    def twice_then_back() -> None:
        REVISION.upgrade()
        REVISION.upgrade()
        REVISION.downgrade()

    left: dict[str, Any] = await _left_after(async_engine, twice_then_back, threads.saved)
    assert left == _everywhere(kept)
