"""Atomic native statistics increments, including delayed usage from a previous cycle."""

from collections.abc import Mapping
from datetime import datetime
from decimal import Decimal
from uuid import UUID

from sqlalchemy import case, func
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from src.domains.chat.models import UserStatistics


async def add_statistics(
    db: AsyncSession,
    owner: UUID,
    cycle: datetime,
    deltas: Mapping[str, int | float | Decimal],
) -> UserStatistics:
    """Increment totals once and compare cycle boundaries inside the database.

    Args:
        db: The caller's short ledger transaction.
        owner: Billing account, including retained accounts.
        cycle: The cycle where the received usage belongs.
        deltas: Suffixes shared by total_* and cycle_* columns.

    Returns:
        The current statistics row after its atomic update.
    """
    table = UserStatistics.__table__
    counters = {
        column.name.removeprefix("cycle_")
        for column in table.columns
        if column.name.startswith("cycle_")
    }
    unknown = set(deltas) - counters
    if unknown:
        raise ValueError("unknown_statistics_counter")
    values = {
        prefix + name: deltas.get(name, 0) for name in counters for prefix in ("total_", "cycle_")
    }
    incoming = insert(UserStatistics).values(user_id=owner, current_cycle_start=cycle, **values)
    updates = {
        "total_" + name: table.c["total_" + name] + incoming.excluded["total_" + name]
        for name in counters
    }
    for name in counters:
        column = "cycle_" + name
        updates[column] = case(
            (table.c.current_cycle_start < cycle, incoming.excluded[column]),
            (table.c.current_cycle_start == cycle, table.c[column] + incoming.excluded[column]),
            else_=table.c[column],
        )
    updates["current_cycle_start"] = func.greatest(table.c.current_cycle_start, cycle)
    updates["last_updated_at"] = func.clock_timestamp()
    statement = incoming.on_conflict_do_update(
        index_elements=[table.c.user_id], set_=updates
    ).returning(UserStatistics)
    return (await db.scalars(statement, execution_options={"populate_existing": True})).one()
