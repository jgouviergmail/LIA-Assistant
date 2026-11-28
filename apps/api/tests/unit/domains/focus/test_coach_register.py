"""What the Focus coach tells the registers (ADR-263): the ticket it read, the run it made.

What must hold: the selected ticket read FOR A MODEL is one consultation of the workboard on the
``focus_coach`` surface, under the run's collector and the person's authorship — answered, or
failed when the ticket can no longer be read; a manual preview and a publication's re-check file
nothing; a coach call that was SENT is filed once in the decision register by how it ended, and
one that never left files no turn.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from unittest.mock import AsyncMock
from uuid import UUID, uuid4

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.constants import FOCUS_COACH_SLOT
from src.core.exceptions import BaseAPIException
from src.domains.agents.effects.decisions import OUT_OF_TURN_EXECUTION_MODE, TurnDecision
from src.domains.agents.effects.models import DecisionOutcome, EffectSource
from src.domains.agents.effects.treatment_labels import treatment_domain
from src.domains.agents.effects.treatments import treatment_collector
from src.domains.chat.service import TrackingContext
from src.domains.focus import coach_register, runner
from src.domains.focus import context as focus_context
from src.domains.focus.attempts import AttemptReservation, FocusAttempts
from src.domains.focus.coach import InvocationFacts
from src.domains.focus.context import selected_ticket

pytestmark = pytest.mark.unit

RUN = "focus_register_run"


@dataclass(frozen=True)
class _Ticket:
    id: UUID
    title: str
    description: str | None


def _board(ticket: _Ticket | None) -> AsyncMock:
    """The workboard's own visibility read, answering one ticket or none."""
    return AsyncMock(return_value=ticket)


class TestTheSelectedTicket:
    async def test_read_for_a_model_is_one_consultation_of_the_workboard(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        owner = uuid4()
        ticket = _Ticket(uuid4(), "Préparer le budget", "Chiffres du trimestre")
        monkeypatch.setattr(focus_context, "read_visible", _board(ticket))

        async with AsyncSession() as db:
            with treatment_collector(run_id=RUN) as rows:
                preview = await selected_ticket(db, owner, ticket.id, record_read=True)

        assert preview.text == "Préparer le budget\n\nChiffres du trimestre"
        assert len(rows) == 1
        row = rows[0]
        assert (row.tool_name, row.outcome) == ("focus:ticket", "ok")
        # The person clicked « Ask LIA »: their authorship, their register, the coach's run.
        assert (row.source, row.user_id, row.run_id) == ("user", str(owner), RUN)
        assert row.execution_mode == OUT_OF_TURN_EXECUTION_MODE
        assert treatment_domain(row.tool_name) == "ticket"

    async def test_a_ticket_that_can_no_longer_be_read_is_a_failed_consultation(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(focus_context, "read_visible", _board(None))

        async with AsyncSession() as db:
            with treatment_collector(run_id=RUN) as rows:
                with pytest.raises(BaseAPIException) as refused:
                    await selected_ticket(db, uuid4(), uuid4(), record_read=True)

        assert refused.value.status_code == 404
        # « I could not read it » is said, never left out of the register (ADR-263).
        assert [(row.tool_name, row.outcome) for row in rows] == [("focus:ticket", "failed")]

    @pytest.mark.parametrize("present", [True, False], ids=["a ticket", "no ticket"])
    async def test_a_preview_or_a_recheck_files_nothing(
        self, monkeypatch: pytest.MonkeyPatch, present: bool
    ) -> None:
        ticket = _Ticket(uuid4(), "Préparer le budget", None) if present else None
        monkeypatch.setattr(focus_context, "read_visible", _board(ticket))

        async with AsyncSession() as db:
            with treatment_collector(run_id=RUN) as rows:
                if present:
                    await selected_ticket(db, uuid4(), uuid4())
                else:
                    with pytest.raises(BaseAPIException):
                        await selected_ticket(db, uuid4(), uuid4())

        # The person looking at their own ticket is no act of LIA's.
        assert rows == []

    async def test_outside_any_run_nothing_is_filed_and_nothing_breaks(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        ticket = _Ticket(uuid4(), "Préparer le budget", None)
        monkeypatch.setattr(focus_context, "read_visible", _board(ticket))

        async with AsyncSession() as db:
            preview = await selected_ticket(db, uuid4(), ticket.id, record_read=True)

        assert preview.ticket_id == ticket.id


def _register(found: bool) -> tuple[list[TurnDecision], object]:
    """A decision door that keeps what it is handed, and the read-back that follows it."""
    filed: list[TurnDecision] = []

    class _Session:
        async def scalar(self, statement: object) -> UUID | None:
            return uuid4() if found and filed else None

    @asynccontextmanager
    async def session() -> AsyncIterator[_Session]:
        yield _Session()

    return filed, session


class TestTheCoachsRun:
    @pytest.mark.parametrize(
        ("outcome", "expected"),
        [
            ("answered", DecisionOutcome.ANSWERED),
            ("revoked", DecisionOutcome.INTERRUPTED),
            ("cancelled", DecisionOutcome.INTERRUPTED),
            ("failed", DecisionOutcome.FAILED),
        ],
    )
    async def test_is_filed_once_by_how_it_ended(
        self, monkeypatch: pytest.MonkeyPatch, outcome: str, expected: DecisionOutcome
    ) -> None:
        owner, started = uuid4(), datetime(2026, 11, 25, 9, 30, tzinfo=UTC)
        filed, session = _register(found=True)
        monkeypatch.setattr(
            coach_register, "record_decision_once", AsyncMock(side_effect=filed.append)
        )
        monkeypatch.setattr(coach_register, "get_db_context", session)

        available = await coach_register.file_coach(
            user_id=owner, run_id=RUN, started_at=started, outcome=outcome
        )

        assert available is True and len(filed) == 1
        decision = filed[0]
        assert (decision.run_id, decision.thread_id, decision.user_id) == (RUN, RUN, owner)
        assert (decision.source, decision.route) == (EffectSource.USER.value, FOCUS_COACH_SLOT)
        assert decision.execution_mode == OUT_OF_TURN_EXECUTION_MODE
        assert decision.outcome is expected and decision.started_at == started

    async def test_a_row_the_register_did_not_keep_is_not_claimed(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        filed, session = _register(found=False)
        monkeypatch.setattr(
            coach_register, "record_decision_once", AsyncMock(side_effect=filed.append)
        )
        monkeypatch.setattr(coach_register, "get_db_context", session)

        available = await coach_register.file_coach(
            user_id=uuid4(), run_id=RUN, started_at=datetime.now(UTC), outcome="answered"
        )

        # Read back, never assumed: the attempt then says its decision is not available.
        assert available is False

    @pytest.mark.parametrize("dispatched", [True, False], ids=["sent", "never sent"])
    async def test_only_a_call_that_was_sent_is_a_turn(
        self, monkeypatch: pytest.MonkeyPatch, dispatched: bool
    ) -> None:
        reservation = AttemptReservation(uuid4(), uuid4(), uuid4(), RUN)
        started = datetime(2026, 11, 25, 9, 30, tzinfo=UTC)
        filing = AsyncMock(return_value=True)
        closing = AsyncMock()

        @asynccontextmanager
        async def detached() -> AsyncIterator[AsyncSession]:
            async with AsyncSession() as db:
                yield db

        monkeypatch.setattr(runner, "file_coach", filing)
        monkeypatch.setattr(runner, "get_db_context", detached)
        monkeypatch.setattr(FocusAttempts, "close", closing)
        tracker = TrackingContext(RUN, reservation.owner, RUN, None, auto_commit=False)
        monkeypatch.setattr(tracker, "commit", AsyncMock())
        facts = InvocationFacts(dispatched=dispatched, usage_known=dispatched)

        try:
            await runner._finish(
                reservation, tracker, facts, started, "answered" if dispatched else "not_sent"
            )
        finally:
            TrackingContext.cleanup_run_records(RUN)

        if dispatched:
            filing.assert_awaited_once_with(
                user_id=reservation.owner, run_id=RUN, started_at=started, outcome="answered"
            )
        else:
            # No model call left, no turn: the register is told of nothing (ADR-263).
            filing.assert_not_awaited()
        assert closing.await_args is not None
        assert closing.await_args.kwargs["decision_available"] is dispatched
