"""How a graph execution nobody will close again is released, by an operator or automatically.

ONE door for « close a graph whose worker stopped » (ADR-378): the recovery runbook's
command reaches it once an operator attested the boot's stop, the automatic path once
PostgreSQL attested the boot's liveness session is gone (amendment 2026-12-04). Both have
quarantined the execution first — revoked in SQL, so its former owner can write nothing
guarded — then revoke its Redis writes, then close it here.
"""

import asyncio

from src.core.constants import CONVERSATION_OWNER_LOCK_SCOPE, STREAM_TEARDOWN_WAIT_SECONDS
from src.core.conversation_execution import RunAdmission, RunEnd
from src.domains.conversations.execution_repository import ConversationExecutionRepository
from src.domains.conversations.waiting_repository import (
    NOTHING_SETTLED,
    SettledRelease,
    WaitingMessageRepository,
)
from src.infrastructure.cache.redis import get_redis_cache
from src.infrastructure.database.owner_lock import hold_owner_lock
from src.infrastructure.database.session import get_db_context
from src.infrastructure.observability.metrics_agents import chat_waiting_messages_total
from src.infrastructure.streaming.release_listener import announce_release
from src.infrastructure.streaming.runtime_redis import close_runtime_writes


def count_settled(settled: SettledRelease) -> None:
    """Count what one release did to the account's waiting messages.

    Args:
        settled: The close's settlement: messages held, notes given back unread.
    """
    if settled.held:
        chat_waiting_messages_total.labels(event="held").inc(settled.held)
    if settled.returned:
        chat_waiting_messages_total.labels(event="note_returned").inc(settled.returned)


async def revoke_runtime_writes(admission: RunAdmission) -> None:
    """Revoke a quarantined execution's Redis writes, within the teardown bound.

    Called with no transaction open (ADR-304). A timeout leaves the execution occupied,
    to be retried; a newer Redis grant is never removed.

    Args:
        admission: The quarantined execution.

    Raises:
        TimeoutError: Redis did not acknowledge within ``STREAM_TEARDOWN_WAIT_SECONDS``.
    """
    async with asyncio.timeout(STREAM_TEARDOWN_WAIT_SECONDS):
        await close_runtime_writes(await get_redis_cache(), admission)


async def close_quarantined(admission: RunAdmission) -> bool:
    """Close a quarantined graph whose worker's end was established, and free its account.

    Conditional on the execution's whole identity and on its quarantine: a retry, or a
    close its former owner already made, changes nothing. A dead run did not end
    normally: what waited is held (ADR-384), and the release is announced once committed.

    Args:
        admission: The quarantined execution.

    Returns:
        Whether this call closed it.
    """
    settled = NOTHING_SETTLED
    async with get_db_context() as db:
        await hold_owner_lock(db, CONVERSATION_OWNER_LOCK_SCOPE, admission.target.owner_id)
        changed = await ConversationExecutionRepository(db).close_recovered(admission)
        if changed:
            settled = await WaitingMessageRepository(db).settle_release(
                admission.target.owner_id, admission.stream_id, RunEnd.INTERRUPTED
            )
    count_settled(settled)
    if changed:
        announce_release(admission.target.owner_id, RunEnd.INTERRUPTED, settled.held_ids)
    return changed
