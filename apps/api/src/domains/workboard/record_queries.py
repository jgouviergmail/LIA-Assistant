"""What a ticket holds of LIA's work, as the check of its contract reads it (lot 29b).

A ticket is carried by several runs: the automatic passes toward its contract, a
run that stopped on a question and the one that resumed once the person answered.
What was done FOR the ticket is therefore what the ticket HOLDS — every run that
ran it, and every answer LIA filed on it — never what the latest run alone said
or did. A check reading one run would find « missing » a point an earlier pass
kept, and send LIA back to do an act twice.

Both readings are bounded, and the cut is exact: the latest runs (a ticket's
lifetime cap bounds them), the latest answers, and how many older answers were
left out — a figure the check states to its model rather than reading a shorter
record as the whole one (ADR-185).
"""

from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.domains.workboard.constants import ActorKind, TicketEventKind
from src.domains.workboard.models import WorkboardComment, WorkboardTicketEvent


@dataclass(frozen=True)
class TicketRecord:
    """What a ticket holds of LIA's work.

    Attributes:
        run_ids: The runs that really started on it, oldest first — the latest ones.
        answers: What LIA filed on it, oldest first — the latest ones.
        answers_left_out: How many older answers were not read; exact.
    """

    run_ids: list[str]
    answers: list[str]
    answers_left_out: int


async def read_ticket_record(
    db: AsyncSession, ticket_id: UUID, *, max_runs: int, max_answers: int
) -> TicketRecord:
    """Read the runs that ran a ticket and the answers LIA filed on it.

    A run is one that STARTED: the history holds a ``run_started`` entry for it,
    written once the turn was admitted, so a claim given back before any work is
    not a run of the ticket.

    Args:
        db: The caller's short session.
        ticket_id: The ticket.
        max_runs: How many of its latest runs to read.
        max_answers: How many of LIA's latest answers to read.

    Returns:
        The record, each list oldest first.
    """
    run_id = WorkboardTicketEvent.payload["run_id"].astext
    started = await db.scalars(
        select(run_id)
        .where(
            WorkboardTicketEvent.ticket_id == ticket_id,
            WorkboardTicketEvent.kind == TicketEventKind.RUN_STARTED.value,
            run_id.is_not(None),
        )
        .order_by(WorkboardTicketEvent.created_at.desc(), WorkboardTicketEvent.id.desc())
        .limit(max_runs)
    )
    # The page and its total come from ONE filtered statement: a count taken
    # apart could disagree with the rows it is published beside.
    filed = (
        await db.execute(
            select(WorkboardComment.body, func.count().over())
            .where(
                WorkboardComment.ticket_id == ticket_id,
                WorkboardComment.author_kind == ActorKind.LIA.value,
            )
            .order_by(WorkboardComment.created_at.desc(), WorkboardComment.id.desc())
            .limit(max_answers)
        )
    ).all()
    answers = [body for body, _total in reversed(filed)]
    total = int(filed[0][1]) if filed else 0
    return TicketRecord(
        run_ids=list(reversed(started.all())),
        answers=answers,
        answers_left_out=total - len(answers),
    )
