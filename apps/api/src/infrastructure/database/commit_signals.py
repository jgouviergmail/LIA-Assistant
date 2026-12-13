"""Facts announced once the transaction that wrote them has COMMITTED (ADR-320, ADR-406).

A writer that does not own its commit (``archive_message``, a notice queued beside the
archive) must not tell anyone before the row is visible: a tab told « something
changed » before the commit reads the old state and concludes nothing did. So the fact
is ARMED on the session, kept per transaction, and delivered by the session's
``after_commit``; a rollback drops what its transaction armed.

Nested transactions (savepoints) are honoured: a committed savepoint hands its batch to
its parent, a rolled-back one drops it, and only the outermost commit delivers. One
generic mechanism, several families (the conversation sync signal, the banner's
notices): each family names its ``Session.info`` slot and says how two batches merge
and how a committed batch leaves.
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any

from sqlalchemy import event
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Session, SessionTransaction

type _Batches = dict[SessionTransaction | None, dict[Any, Any]]


@dataclass(frozen=True, slots=True)
class CommitSignal[K, V]:
    """One family of facts announced after commit.

    Attributes:
        slot: The ``Session.info`` key holding the family's pending batches; unique.
        merge: Folds a batch into another, in place (the stronger fact wins).
        deliver: Sends a committed batch; called inside the running event loop, it
            schedules its own publications (fire-and-forget) and never raises.
        no_loop: Accounts for a committed batch with no event loop to send it on (a
            synchronous script): the tabs catch up at their next foreground return.
    """

    slot: str
    merge: Callable[[dict[K, V], Mapping[K, V]], None]
    deliver: Callable[[dict[K, V]], None]
    no_loop: Callable[[dict[K, V]], None]


def arm_after_commit[K, V](
    db: AsyncSession, signal: CommitSignal[K, V], facts: Mapping[K, V]
) -> None:
    """Announce ``facts`` once ``db``'s current transaction commits.

    Args:
        db: The session whose transaction wrote the facts.
        signal: The family the facts belong to.
        facts: What to announce, merged with what the transaction armed before.
    """
    session = db.sync_session
    batches: _Batches = session.info.setdefault(signal.slot, {})
    transaction = session.get_nested_transaction() or session.get_transaction()
    signal.merge(batches.setdefault(transaction, {}), facts)
    listening = f"{signal.slot}:listening"
    if not session.info.get(listening):
        session.info[listening] = True
        event.listen(session, "after_commit", lambda committed: _after_commit(committed, signal))
        event.listen(
            session, "after_rollback", lambda rolled_back: _after_rollback(rolled_back, signal)
        )


def _after_commit[K, V](session: Session, signal: CommitSignal[K, V]) -> None:
    batches: _Batches | None = session.info.get(signal.slot)
    if not batches:
        return
    nested = session.get_nested_transaction()
    if nested is not None:
        signal.merge(batches.setdefault(nested.parent, {}), batches.pop(nested, {}))
        return
    session.info.pop(signal.slot, None)
    pending: dict[K, V] = {}
    for batch in batches.values():
        signal.merge(pending, batch)
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        # Checked BEFORE any coroutine exists: one created and never awaited is a
        # warning, and nothing could send it anyway.
        signal.no_loop(pending)
        return
    signal.deliver(pending)


def _after_rollback[K, V](session: Session, signal: CommitSignal[K, V]) -> None:
    nested = session.get_nested_transaction()
    if nested is not None:
        batches: _Batches = session.info.get(signal.slot, {})
        batches.pop(nested, None)
        return
    session.info.pop(signal.slot, None)


__all__ = ["CommitSignal", "arm_after_commit"]
