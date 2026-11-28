"""What a rehearsal tells the registers (ADR-263): the ticket it read, the runs it made.

What must hold, for the Theatre and the Language Quarter alike: the selected ticket read for a
model or a voice is one consultation of the workboard on the ``training`` surface — answered, or
failed when it can no longer be read —, a manual preview files nothing; every written call is
filed under the slot that answered it, by how it ended; and a voice connection, which no platform
slot answers, is filed under a route of its own that names no slot.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import get_args
from unittest.mock import AsyncMock
from uuid import UUID, uuid4

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.exceptions import BaseAPIException
from src.domains.agents.effects.decisions import OUT_OF_TURN_EXECUTION_MODE, TurnDecision
from src.domains.agents.effects.models import AgentDecision, DecisionOutcome, EffectSource
from src.domains.agents.effects.treatment_labels import treatment_domain
from src.domains.agents.effects.treatments import treatment_collector
from src.domains.training import context as training_context
from src.domains.training import decision as training_decision
from src.domains.training.context import selected_ticket
from src.domains.training.decision import (
    connected_seconds,
    file_decision,
    file_live_decision,
    live_route,
)
from src.domains.training.execution_models import ExecutionOutcome
from src.domains.training.features import POLICIES
from src.domains.training.types import TrainingFeature, TrainingSlot

pytestmark = pytest.mark.unit

RUN = "training_register_run"


@dataclass(frozen=True)
class _Ticket:
    id: UUID
    title: str
    description: str | None


class TestTheSelectedTicket:
    async def test_read_for_a_model_is_one_consultation_of_the_workboard(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        owner = uuid4()
        ticket = _Ticket(uuid4(), "Demander une augmentation", "Entretien de jeudi")
        monkeypatch.setattr(training_context, "read_visible", AsyncMock(return_value=ticket))

        async with AsyncSession() as db:
            with treatment_collector(run_id=RUN) as rows:
                preview = await selected_ticket(db, owner, ticket.id, record_read=True)

        assert preview.text == "Demander une augmentation\n\nEntretien de jeudi"
        assert len(rows) == 1
        row = rows[0]
        assert (row.tool_name, row.outcome) == ("training:ticket", "ok")
        assert (row.source, row.user_id, row.run_id) == ("user", str(owner), RUN)
        assert row.execution_mode == OUT_OF_TURN_EXECUTION_MODE
        assert treatment_domain(row.tool_name) == "ticket"

    async def test_a_ticket_that_can_no_longer_be_read_is_a_failed_consultation(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(training_context, "read_visible", AsyncMock(return_value=None))

        async with AsyncSession() as db:
            with treatment_collector(run_id=RUN) as rows:
                with pytest.raises(BaseAPIException) as refused:
                    await selected_ticket(db, uuid4(), uuid4(), record_read=True)

        assert refused.value.status_code == 404
        assert [(row.tool_name, row.outcome) for row in rows] == [("training:ticket", "failed")]

    async def test_a_manual_preview_files_nothing(self, monkeypatch: pytest.MonkeyPatch) -> None:
        ticket = _Ticket(uuid4(), "Demander une augmentation", None)
        monkeypatch.setattr(training_context, "read_visible", AsyncMock(return_value=ticket))

        async with AsyncSession() as db:
            with treatment_collector(run_id=RUN) as rows:
                await selected_ticket(db, uuid4(), ticket.id)

        # A picker click is the person looking at their own ticket, no act of LIA's.
        assert rows == []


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


class TestAWrittenCall:
    @pytest.mark.parametrize(
        ("feature", "purpose", "route"),
        [
            (TrainingFeature.THEATRE, "actor", "theatre_actor"),
            (TrainingFeature.THEATRE, "feedback", "theatre_feedback"),
            (TrainingFeature.THEATRE, "research_before", "theatre_research"),
            (TrainingFeature.THEATRE, "research_during", "theatre_research"),
            (TrainingFeature.LANGUAGE, "actor", "language_partner"),
            (TrainingFeature.LANGUAGE, "prepare", "language_coach"),
            (TrainingFeature.LANGUAGE, "help", "language_coach"),
            (TrainingFeature.LANGUAGE, "feedback", "language_coach"),
        ],
    )
    async def test_is_filed_under_the_slot_that_answered_it(
        self, monkeypatch: pytest.MonkeyPatch, feature: TrainingFeature, purpose: str, route: str
    ) -> None:
        owner, started = uuid4(), datetime(2026, 11, 25, 9, 30, tzinfo=UTC)
        filed, session = _register(found=True)
        door = AsyncMock(side_effect=filed.append)
        monkeypatch.setattr(training_decision, "record_decision_once", door)
        monkeypatch.setattr(training_decision, "get_db_context", session)

        available = await file_decision(
            user_id=owner,
            run_id=RUN,
            started_at=started,
            purpose=purpose,
            outcome="answered",
            feature=feature,
        )

        assert available is True and len(filed) == 1
        decision = filed[0]
        assert (decision.run_id, decision.thread_id, decision.user_id) == (RUN, RUN, owner)
        assert (decision.source, decision.route) == (EffectSource.USER.value, route)
        assert decision.execution_mode == OUT_OF_TURN_EXECUTION_MODE
        assert decision.outcome is DecisionOutcome.ANSWERED and decision.started_at == started

    @pytest.mark.parametrize(
        ("outcome", "expected"),
        [
            ("answered", DecisionOutcome.ANSWERED),
            ("revoked", DecisionOutcome.INTERRUPTED),
            ("cancelled", DecisionOutcome.INTERRUPTED),
            ("failed", DecisionOutcome.FAILED),
            ("unknown", DecisionOutcome.FAILED),
        ],
    )
    async def test_is_filed_by_how_it_ended(
        self, monkeypatch: pytest.MonkeyPatch, outcome: ExecutionOutcome, expected: DecisionOutcome
    ) -> None:
        filed, session = _register(found=True)
        door = AsyncMock(side_effect=filed.append)
        monkeypatch.setattr(training_decision, "record_decision_once", door)
        monkeypatch.setattr(training_decision, "get_db_context", session)

        await file_decision(
            user_id=uuid4(),
            run_id=RUN,
            started_at=datetime.now(UTC),
            purpose="actor",
            outcome=outcome,
            feature=TrainingFeature.THEATRE,
        )

        # Only an explicit answer reads as answered (ADR-263).
        assert filed[0].outcome is expected


class TestAVoiceConnection:
    def test_every_workspace_has_a_route_of_its_own_that_names_no_slot(self) -> None:
        routes = {feature: live_route(feature) for feature in TrainingFeature}

        assert routes == {
            TrainingFeature.THEATRE: "theatre_live",
            TrainingFeature.LANGUAGE: "language_live",
        }
        assert set(routes) == set(POLICIES), "every installed workspace is filed"
        # The person's own Live key answers a voice: a platform slot's name would say otherwise.
        assert not set(routes.values()) & set(get_args(TrainingSlot))
        width = AgentDecision.__table__.c.route.type.length
        assert all(len(route) <= width for route in routes.values())

    @pytest.mark.parametrize(
        ("observed", "since_opening", "stated"),
        [
            (95.5, 600.0, 95.5),
            # A close three days after a lost transport states the measure, never the wait.
            (95.5, 259_200.0, 95.5),
            (0.0, 600.0, 0.0),
            # The figure is the browser's: one longer than the time since the opening is
            # bounded by it, and what is no duration measures nothing.
            (5_000.0, 600.0, 600.0),
            (float("inf"), 600.0, 600.0),
            (float("nan"), 600.0, 0.0),
            (-3.0, 600.0, 0.0),
            (10.0, -1.0, 0.0),
        ],
        ids=[
            "measured",
            "measured, closed days later",
            "nothing measured",
            "longer than the time since the opening",
            "infinite",
            "not a number",
            "negative",
            "a clock behind the opening",
        ],
    )
    def test_the_connected_time_is_the_measure_bounded_by_the_time_since_the_opening(
        self, observed: float, since_opening: float, stated: float
    ) -> None:
        assert connected_seconds(observed, since_opening) == stated

    async def test_a_register_that_cannot_be_read_never_costs_the_close(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        @asynccontextmanager
        async def broken() -> AsyncIterator[AsyncSession]:
            raise ConnectionError("database out of reach")
            yield  # pragma: no cover - never reached

        door = AsyncMock()
        monkeypatch.setattr(training_decision, "record_decision_once", door)
        monkeypatch.setattr(training_decision, "get_db_context", broken)

        assert await file_live_decision(user_id=uuid4(), session=uuid4()) is False
        door.assert_not_awaited()
