"""Fence native runtime writes on the same PostgreSQL connection as their commit.

A maintenance act on a runtime's working state is fenced the same way: what it checks
and what it then does share one transaction (``idle_runtime_snapshot``).
"""

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from uuid import UUID

from langgraph.checkpoint.postgres import _ainternal
from psycopg import AsyncConnection
from psycopg.rows import DictRow, dict_row
from psycopg_pool import AsyncConnectionPool

from src.core.conversation_execution import ExecutionIdentity, ExecutionRevoked
from src.core.run_authority import require_runtime_authority
from src.domains.conversations.execution_authority import (
    NATIVE_CURRENT_EXECUTION,
    NATIVE_OPEN_EXECUTION,
    authority_parameters,
)
from src.domains.conversations.runtime_identity import RuntimeIdentity


class RetiredConversationRuntime(RuntimeError):
    """A retired generation has no authority to recreate its working state."""

    def __init__(self) -> None:
        super().__init__("Conversation runtime retired or identity no longer valid")


class RuntimeInUse(RuntimeError):
    """An execution is open on the conversation: its working state is being read."""

    def __init__(self) -> None:
        super().__init__("Conversation runtime in use by an open execution")


@asynccontextmanager
async def runtime_write_connection(
    source: _ainternal.Conn,
    lock: asyncio.Lock,
    *,
    owner_id: UUID,
    runtime_id: UUID,
    identity: RuntimeIdentity | None = None,
    execution: ExecutionIdentity | None = None,
) -> AsyncIterator[AsyncConnection[DictRow]]:
    """Validate under SHARE locks and lend the SAME transaction to a native writer.

    A pool lends an exclusive connection; a directly supplied connection must
    keep its adapter's lock. No LLM, embedding or remote I/O belongs inside.
    The account lock precedes the conversation lock, including account erasure.
    """
    async with owner_write_connection(source, lock, owner_id=owner_id) as connection:
        async with connection.cursor(row_factory=dict_row) as cursor:
            await cursor.execute(
                "SELECT id, revision FROM conversations "
                "WHERE user_id = %s AND runtime_id = %s AND deleted_at IS NULL FOR SHARE",
                (owner_id, runtime_id),
            )
            row = await cursor.fetchone()
            if row is None:
                raise RetiredConversationRuntime()
            if identity is not None and (
                row["id"] != identity.conversation_id or row["revision"] != identity.revision
            ):
                raise RetiredConversationRuntime()
            authority = require_runtime_authority(owner_id, runtime_id)
            current = authority.admission.identity
            if execution is not None and execution != current:
                raise ExecutionRevoked()
            await cursor.execute(
                NATIVE_CURRENT_EXECUTION,
                authority_parameters(current, owner_id=owner_id, runtime_id=runtime_id),
            )
            if await cursor.fetchone() is None:
                raise ExecutionRevoked()
        yield connection


@asynccontextmanager
async def idle_runtime_snapshot(
    source: _ainternal.Conn, lock: asyncio.Lock, *, runtime_id: UUID
) -> AsyncIterator[AsyncConnection[DictRow]]:
    """Lend ONE snapshot in which the runtime is current and nothing runs on it.

    The fence of a maintenance act on a runtime's working state (ADR-022 amendment
    2026-12-23), as ``runtime_write_connection`` is the fence of a write: what is
    checked and what is then done share one transaction on one connection. It differs
    where a maintenance act differs from a write:

    - no execution owns it, so it requires that NONE is open, read in the snapshot every
      later statement of the transaction reads (REPEATABLE READ). An execution admitted
      afterwards is invisible to it, and so is everything that execution saves;
    - it holds the conversation's KEY, never its row: a retirement (reset, delete,
      account erasure) waits for it exactly as it waits for a write, while the row's
      ordinary columns stay free, so nothing a turn writes on its conversation waits;
    - it never waits for a retirement in flight (``NOWAIT``): a background act yields.

    Args:
        source: The saver's pool, or its single connection.
        lock: The saver's lock, kept only around a single shared connection.
        runtime_id: The runtime, which names its LangGraph thread.

    Yields:
        The connection, inside the transaction that holds the snapshot.

    Raises:
        RetiredConversationRuntime: No live conversation names this runtime.
        RuntimeInUse: An execution is open on its conversation.
        psycopg.errors.LockNotAvailable: A retirement holds the conversation.
        psycopg.errors.SerializationFailure: The conversation was retired meanwhile.
    """
    async with borrow_native_connection(source, lock) as connection:
        async with connection.transaction():
            async with connection.cursor(row_factory=dict_row) as cursor:
                await cursor.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ")
                await cursor.execute(
                    "SELECT id, user_id FROM conversations "
                    "WHERE runtime_id = %s AND deleted_at IS NULL FOR KEY SHARE NOWAIT",
                    (runtime_id,),
                )
                row = await cursor.fetchone()
                if row is None:
                    raise RetiredConversationRuntime()
                await cursor.execute(
                    NATIVE_OPEN_EXECUTION,
                    {"owner_id": row["user_id"], "conversation_id": row["id"]},
                )
                if await cursor.fetchone() is not None:
                    raise RuntimeInUse()
            yield connection


@asynccontextmanager
async def owner_write_connection(
    source: _ainternal.Conn, lock: asyncio.Lock, *, owner_id: UUID
) -> AsyncIterator[AsyncConnection[DictRow]]:
    """Keep account erasure incompatible with a short working-state write."""
    async with borrow_native_connection(source, lock) as connection:
        async with connection.transaction():
            async with connection.cursor(row_factory=dict_row) as cursor:
                await cursor.execute(
                    "SELECT id FROM users WHERE id = %s AND is_active IS TRUE FOR SHARE",
                    (owner_id,),
                )
                if await cursor.fetchone() is None:
                    raise RetiredConversationRuntime()
            yield connection


@asynccontextmanager
async def borrow_native_connection(
    source: _ainternal.Conn, lock: asyncio.Lock
) -> AsyncIterator[AsyncConnection[DictRow]]:
    """Share the adapter lock only when the source is one shared connection."""
    connection_lock = asyncio.Lock() if isinstance(source, AsyncConnectionPool) else lock
    async with connection_lock, _ainternal.get_connection(source) as connection:
        yield connection
