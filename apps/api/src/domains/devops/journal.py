"""The runs' journal, as an administrator reads it (ADR-408).

Three readings, none of which changes a run:

- a PAGE of the journal: facts only — a state, a code, counts, instants — with
  its exact total from the same statement, newest first on an order that ends
  on the row's identity. No word of a task or of a report crosses a list;
- ONE run opened: its task and what it answered, decrypted, for the
  administrator who asks to read it;
- what WAITS: the open runs, the age of the oldest, and the closed runs whose
  outcome reached nobody yet — counted from the rows, for the screen and for
  the gauges an alert reads.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import Row, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.domains.devops.models import UNSETTLED_STATUSES, DevOpsRun
from src.domains.devops.repository import result_of, task_of
from src.domains.shared.display_queries import read_display_page

#: What a line of the journal reads: a run's facts, never its words.
_LINE_COLUMNS = (
    DevOpsRun.id,
    DevOpsRun.server,
    DevOpsRun.kind,
    DevOpsRun.status,
    DevOpsRun.error_code,
    DevOpsRun.commands_count,
    DevOpsRun.denied_count,
    DevOpsRun.duration_ms,
    DevOpsRun.created_at,
    DevOpsRun.ended_at,
    DevOpsRun.follower_boot_id,
    DevOpsRun.delivered_at,
)


@dataclass(frozen=True, slots=True)
class RunLine:
    """One run in the journal's list.

    Attributes:
        id: The run.
        server: The host it ran on.
        kind: What it was for (``DevOpsRunKind``).
        status: Where it stands (``DevOpsRunStatus``).
        error_code: Why it failed, as a bounded word.
        commands_count: How many commands it attempted.
        denied_count: How many were refused.
        duration_ms: Its wall-clock time on the host.
        created_at: When it was asked.
        ended_at: When it was closed; None while it is open.
        followed: Whether a worker holds it — always False once it is closed.
        told: Whether its outcome reached the person who asked.
    """

    id: UUID
    server: str
    kind: str
    status: str
    error_code: str | None
    commands_count: int
    denied_count: int
    duration_ms: int | None
    created_at: datetime
    ended_at: datetime | None
    followed: bool
    told: bool


@dataclass(frozen=True, slots=True)
class RunDetail:
    """One run opened.

    Attributes:
        line: Its facts.
        task: What was asked, in the administrator's own words.
        session_id: The CLI session, which a later run may resume.
        cli_version: The CLI that ran.
        model: The model that ran.
        content: What it answered — report, commands, refusals — empty while it
            has no verdict.
    """

    line: RunLine
    task: str
    session_id: UUID | None
    cli_version: str | None
    model: str | None
    content: dict[str, Any]


@dataclass(frozen=True, slots=True)
class Waiting:
    """What waits in the journal.

    Attributes:
        open: The runs no verdict closed yet.
        oldest_open_seconds: How long the oldest of them has been open; 0 when none is.
        untold: The closed runs whose outcome reached nobody yet.
    """

    open: int
    oldest_open_seconds: float
    untold: int


def _line(row: Row[Any] | DevOpsRun) -> RunLine:
    """A run's facts, from a row of the list or from the run itself."""
    return RunLine(
        id=row.id,
        server=row.server,
        kind=row.kind,
        status=row.status,
        error_code=row.error_code,
        commands_count=row.commands_count,
        denied_count=row.denied_count,
        duration_ms=row.duration_ms,
        created_at=row.created_at,
        ended_at=row.ended_at,
        followed=row.follower_boot_id is not None,
        told=row.delivered_at is not None,
    )


async def read_runs_page(
    db: AsyncSession, *, limit: int, offset: int, open_only: bool = False
) -> tuple[list[RunLine], int]:
    """A page of the journal, newest first.

    Args:
        db: The caller's session.
        limit: The page's size, positive.
        offset: How many runs to skip, nonnegative.
        open_only: Only the runs no verdict closed yet.

    Returns:
        The page and the exact total of what the same statement selects.
    """
    statement = select(*_LINE_COLUMNS).order_by(DevOpsRun.created_at.desc(), DevOpsRun.id.desc())
    if open_only:
        statement = statement.where(DevOpsRun.status.in_(UNSETTLED_STATUSES))
    return await read_display_page(
        db,
        statement,
        decode=_line,
        query="",
        text_of=lambda line: (),
        limit=limit,
        offset=offset,
    )


async def read_run(db: AsyncSession, run_id: UUID) -> RunDetail | None:
    """One run, its words decrypted.

    Args:
        db: The caller's session.
        run_id: The run.

    Returns:
        The run, or None when nobody recorded it.
    """
    run = await db.get(DevOpsRun, run_id)
    if run is None:
        return None
    return RunDetail(
        line=_line(run),
        task=task_of(run),
        session_id=run.session_id,
        cli_version=run.cli_version,
        model=run.model,
        content=result_of(run),
    )


async def count_waiting(db: AsyncSession) -> Waiting:
    """What waits, counted from the rows.

    Two statements, each on the partial index that holds the handful of rows it
    is about (``ix_devops_runs_unsettled``, ``ix_devops_runs_untold``): the
    journal's length never weighs on a reading made every few seconds.

    Args:
        db: The caller's session.

    Returns:
        The open runs, the age of the oldest, and the outcomes nobody was told.
    """
    still_open = DevOpsRun.status.in_(UNSETTLED_STATUSES)
    oldest = func.extract("epoch", func.now() - func.min(DevOpsRun.created_at))
    open_count, oldest_seconds = (
        await db.execute(select(func.count(), oldest).select_from(DevOpsRun).where(still_open))
    ).one()
    untold = await db.scalar(
        select(func.count())
        .select_from(DevOpsRun)
        .where(DevOpsRun.delivered_at.is_(None), ~still_open)
    )
    return Waiting(
        open=int(open_count),
        oldest_open_seconds=float(oldest_seconds or 0.0),
        untold=int(untold or 0),
    )


__all__ = ["RunDetail", "RunLine", "Waiting", "count_waiting", "read_run", "read_runs_page"]
