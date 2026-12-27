"""Prune a conversation's checkpoint history to what its next turn reads.

LangGraph saves a checkpoint at every step of every turn, and a turn reads only the
latest one of its thread. Nothing removed the others before their conversation was
reset: in production the history weighed a thousand times the state the turns read
(ADR-022 amendment 2026-12-23). This module is the ONE door that prunes it, and the
only caller of the saver's ``aprune`` (``test_checkpoint_prune_door_guard.py``).

A prune keeps the latest checkpoint of every namespace of the thread, with its pending
writes and the values it references: a question waiting for the person still waits, and
the next turn starts from the same state. It only ever touches a runtime nothing runs
on, proven in the prune's own transaction (``idle_runtime_snapshot``): a turn's overflow
replay forks from the checkpoint the turn started from, which a prune under a running
turn would remove.
"""

from __future__ import annotations

from enum import StrEnum
from typing import Final
from uuid import UUID

from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from psycopg import errors
from psycopg.rows import dict_row

from src.core.constants import CHECKPOINT_PRUNE_KEPT_ROOT_CHECKPOINTS
from src.domains.conversations.runtime_persistence import (
    RetiredConversationRuntime,
    RuntimeInUse,
    borrow_native_connection,
    idle_runtime_snapshot,
)


class PruneOutcome(StrEnum):
    """What became of one runtime a sweep was offered."""

    PRUNED = "pruned"
    #: An execution is open on its conversation: tried again once the turn has ended.
    IN_USE = "in_use"
    #: No live conversation names it any more: its cleanup removes the thread whole.
    RETIRED = "retired"
    #: Its conversation is being retired, or the thread moved under the prune: tried again.
    CONTENDED = "contended"


#: PostgreSQL's own words for « another transaction was there »: a retirement holding
#: the conversation, a row the snapshot read and someone changed, two prunes that crossed.
_CONTENTION: Final = (
    errors.LockNotAvailable,
    errors.SerializationFailure,
    errors.DeadlockDetected,
)

#: Idle current runtimes whose thread holds more than a prune leaves. A filter, never the
#: decision: the fence decides again, in the prune's transaction. In no order, so a
#: runtime that keeps failing cannot hold the head of every batch.
_PRUNABLE_SQL: Final = """
SELECT c.runtime_id
FROM conversations c
WHERE c.deleted_at IS NULL
  AND NOT EXISTS (
      SELECT 1 FROM conversation_executions e
      WHERE e.user_id = c.user_id AND e.conversation_id = c.id AND e.phase <> 'closed'
  )
  AND EXISTS (
      SELECT 1 FROM checkpoints k
      WHERE k.thread_id = c.runtime_id::text AND k.checkpoint_ns = ''
      OFFSET %s LIMIT 1
  )
ORDER BY random()
LIMIT %s
"""


async def prunable_runtimes(saver: AsyncPostgresSaver, *, limit: int) -> list[UUID]:
    """The runtimes a sweep may offer to ``prune_idle_runtime``, ``limit`` at most.

    Args:
        saver: The checkpointer, whose connection reads its own tables.
        limit: How many runtimes one sweep prunes.

    Returns:
        Runtime ids of live conversations nothing runs on, each holding a history.
    """
    async with borrow_native_connection(saver.conn, saver.lock) as connection:
        async with connection.cursor(row_factory=dict_row) as cursor:
            await cursor.execute(_PRUNABLE_SQL, (CHECKPOINT_PRUNE_KEPT_ROOT_CHECKPOINTS, limit))
            return [row["runtime_id"] for row in await cursor.fetchall()]


async def prune_idle_runtime(saver: AsyncPostgresSaver, runtime_id: UUID) -> PruneOutcome:
    """Keep of ``runtime_id``'s history only its latest checkpoint, if nothing runs on it.

    The prune runs on the connection and in the transaction of its fence, through a
    short-lived native saver that owns no pool and uses the checkpointer's serializer.

    Args:
        saver: The checkpointer.
        runtime_id: The runtime, which names its LangGraph thread.

    Returns:
        What became of the runtime; only ``PRUNED`` removed anything.

    Raises:
        NotImplementedError: The thread uses a channel the library cannot prune.
        psycopg.Error: Any database failure that is not another transaction's presence.
    """
    try:
        async with idle_runtime_snapshot(
            saver.conn, saver.lock, runtime_id=runtime_id
        ) as connection:
            native = AsyncPostgresSaver(connection, serde=saver.serde)
            await native.aprune([str(runtime_id)], strategy="keep_latest")
    except RuntimeInUse:
        return PruneOutcome.IN_USE
    except RetiredConversationRuntime:
        return PruneOutcome.RETIRED
    except _CONTENTION:
        return PruneOutcome.CONTENDED
    return PruneOutcome.PRUNED
