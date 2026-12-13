"""The proof account's journal, parked for a measurement and given back (one door).

A measurement of the journal runs on an EMPTY journal: what a case or a run writes must
not update or delete a note it did not write, and every run reads the same entries. The
proof account's active entries are archived before the run, their ids kept in a state
file BEFORE the write, and given back their active status at the end — or by a cleanup
after an interruption. Shared by ``measure_observations.py`` and ``measure_recurrence.py``.
"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from uuid import UUID

from sqlalchemy import func, select, update

from src.domains.journals.models import JournalEntry
from src.infrastructure.database.session import get_db_context


async def park(uid: UUID, state_path: Path) -> list[str]:
    """Archive the proof account's active entries, their ids kept BEFORE the write.

    Args:
        uid: The proof account.
        state_path: Where the parked ids are kept; refused when it exists.

    Returns:
        The parked entries' ids.
    """
    if await asyncio.to_thread(state_path.exists):
        raise SystemExit(f"{state_path} exists: give the parked entries back first (--cleanup)")
    async with get_db_context() as db:
        ids = [
            str(identifier)
            for identifier in (
                await db.scalars(
                    select(JournalEntry.id).where(
                        JournalEntry.user_id == uid, JournalEntry.status == "active"
                    )
                )
            ).all()
        ]
        await asyncio.to_thread(state_path.write_text, json.dumps({"parked": ids}), "utf-8")
        await db.execute(
            update(JournalEntry)
            .where(JournalEntry.id.in_([UUID(identifier) for identifier in ids]))
            .values(status="archived")
            .execution_options(synchronize_session=False)
        )
        await db.commit()
    return ids


async def give_back(uid: UUID, state_path: Path) -> int:
    """Give the parked entries back their active status, then forget the state.

    Args:
        uid: The proof account.
        state_path: Where the parked ids were kept.

    Returns:
        How many entries were given back (0 when nothing was parked).
    """
    if not await asyncio.to_thread(state_path.exists):
        return 0
    state = json.loads(await asyncio.to_thread(state_path.read_text, encoding="utf-8"))
    ids = state["parked"]
    async with get_db_context() as db:
        await db.execute(
            update(JournalEntry)
            .where(
                JournalEntry.user_id == uid,
                JournalEntry.id.in_([UUID(identifier) for identifier in ids]),
            )
            .values(status="active")
            .execution_options(synchronize_session=False)
        )
        await db.commit()
    await asyncio.to_thread(state_path.unlink)
    return len(ids)


async def active_entries(uid: UUID) -> int:
    """How many active entries the proof account's journal holds."""
    async with get_db_context() as db:
        count = await db.scalar(
            select(func.count())
            .select_from(JournalEntry)
            .where(JournalEntry.user_id == uid, JournalEntry.status == "active")
        )
    return int(count or 0)
