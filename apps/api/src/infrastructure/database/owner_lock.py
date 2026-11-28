"""Serialise one owner's transactions in one scope (ADR-316, ADR-319, ADR-345).

Two writers must count and write under the same lock or a race slips past a
ceiling: the image shares of one sender (two daily caps, ADR-316), the files
one account keeps (two keeping ceilings, ADR-319) and the public voices the
instance pins (one ceiling, ADR-345 — an instance-wide scope, held for
:data:`INSTANCE_OWNER`). All hold a PostgreSQL
advisory lock for the length of their transaction, keyed by a scope and the
account — one implementation, so they cannot drift on the three choices
that make it correct:

- **Transaction-scoped** (``pg_advisory_xact_lock``), never session-scoped: the
  commit or the rollback releases it, including on a pooled connection that is
  reused afterwards (``setup_lock.py`` releases its session lock by hand for
  exactly that reason).
- **Hashed to 64 bits** (``hashtextextended``): the 32-bit ``hashtext`` makes a
  collision between two accounts likely at scale, and a collision serialises
  two strangers — harmless for correctness, a latency cost for nothing.
- **Named by a scope**: two features never contend with each other for one
  account.

This is not a cache key: its name never reaches Redis, a conversation reset
cannot touch it, and it disappears with the transaction that held it.
"""

from __future__ import annotations

import uuid

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

#: The owner an instance-wide scope is serialised for: there is one instance.
INSTANCE_OWNER = uuid.UUID(int=0)


async def hold_owner_lock(
    db: AsyncSession, scope: str, owner_id: uuid.UUID, *, shared: bool = False
) -> None:
    """Hold ``scope``'s lock for ``owner_id`` until the current transaction ends.

    A second transaction asking for the same scope and owner waits here until
    the first commits or rolls back; other owners and other scopes never wait.

    Args:
        db: Session whose CURRENT transaction holds the lock.
        scope: Stable name of what is serialised (``"peer_image_share"``).
        owner_id: The account the scope is serialised for.
        shared: Admit concurrent readers while fencing exclusive writers of the same key.
    """
    statement = (
        text("SELECT pg_advisory_xact_lock_shared(hashtextextended(:key, 0))")
        if shared
        else text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))")
    )
    await db.execute(statement, {"key": f"{scope}:{owner_id}"})
