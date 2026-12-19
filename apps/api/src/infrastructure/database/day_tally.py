"""A set's exact total and how many of its rows fall on one day, in ONE statement.

The notifications hub badges every section with its exact total (ADR-185); the « today »
pill beside it (owner request 2026-12-18) counts the rows of the SAME set dated on the
person's local day. Both figures come from one statement over the page's own rows, so the
two can never describe different sets: ``count(*)`` and ``count(*) FILTER (WHERE …)``
read the same subquery.

The day is a half-open window of instants, ``[start, end)``, built from the person's
calendar by ``core/local_day.local_day_bounds`` — a local day is not 24 hours.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import Select, func, label, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql.elements import SQLColumnExpression

#: One local day as instants: its midnight and the next one, ``[start, end)``.
DayWindow = tuple[datetime, datetime]

#: The label of the instant a tally reads, added to the rows it counts.
_INSTANT = "day_tally_instant"


@dataclass(frozen=True)
class DayTally:
    """A set's exact total and how many of its rows are dated on the day asked.

    Attributes:
        total: Every row of the set.
        today: The rows whose instant falls inside the day's window.
    """

    total: int
    today: int


def day_tally_statement[Columns: tuple[object, ...]](
    rows: Select[Columns], instant: SQLColumnExpression[datetime | None], day: DayWindow
) -> Select[tuple[int, int]]:
    """``count(*)`` and ``count(*) FILTER (WHERE instant ∈ day)`` over ``rows``.

    Args:
        rows: The section's rows, as its page selects them (any columns).
        instant: The instant each row shows (a column or an expression of one); a
            NULL one is in no day.
        day: The local day's ``[start, end)`` window.

    Returns:
        The one statement answering both figures.
    """
    counted = rows.add_columns(label(_INSTANT, instant)).subquery()
    dated = counted.c[_INSTANT]
    start, end = day
    return select(func.count(), func.count().filter(dated >= start, dated < end)).select_from(
        counted
    )


async def read_day_tally[Columns: tuple[object, ...]](
    db: AsyncSession,
    rows: Select[Columns],
    instant: SQLColumnExpression[datetime | None],
    day: DayWindow,
) -> DayTally:
    """Run :func:`day_tally_statement` and read its two figures.

    Args:
        db: The session to read with.
        rows: The section's rows, as its page selects them.
        instant: The instant each row shows.
        day: The local day's ``[start, end)`` window.

    Returns:
        The exact total and the day's share of it.
    """
    total, today = (await db.execute(day_tally_statement(rows, instant, day))).one()
    return DayTally(total=int(total), today=int(today))


__all__ = ["DayTally", "DayWindow", "day_tally_statement", "read_day_tally"]
