"""Who holds an account, asked by whoever does not know the resident (spec 2026-12-22).

What leaves a lived-in account says a model wrote it. The agents, who write it, need the
answer and import nothing of the resident's domain, whose one door
(``domains/resident/authority.py``) this reads in a session of its own. The usage limits
need it too, to tell an account what its own model spent, on the session they hold: the
resident's domain reads THEM, and asking its door from there would close a cycle. Any other
holder of a session — the directory of connections, the relay of a message between two
accounts — asks the door itself.

The platform's switch is not read here, on purpose: switching the residents off stops their
sessions, and the routines, the tickets and the messages of the account still leave it
without a person behind them.
"""

from __future__ import annotations

from collections.abc import Collection
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from src.domains.resident.authority import lived_in, lived_in_among
from src.infrastructure.database.session import get_db_context


async def account_is_lived_in(user_id: UUID) -> bool:
    """Whether an account is lived in by a model right now, read in a short session.

    Args:
        user_id: The account.

    Returns:
        True for a lived-in account. A read that fails RAISES: no caller may take an
        unanswered question for « a person holds it ».
    """
    async with get_db_context() as db:
        return await lived_in(db, user_id)


async def lived_in_accounts(db: AsyncSession, user_ids: Collection[UUID]) -> set[UUID]:
    """Which of these accounts a model lives in right now, read in one statement.

    Args:
        db: The caller's session.
        user_ids: The accounts; naming none asks nothing.

    Returns:
        What the door answers for them.
    """
    return await lived_in_among(db, user_ids)
