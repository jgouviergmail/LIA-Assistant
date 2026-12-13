"""Which turns consulted a capability, read from the register on PostgreSQL (ADR-417).

A turn that recalls an earlier exchange asks whether LIA's answer then was made of data
it looked up: the consultation register answers, bounded by the account.
"""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID, uuid4

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from src.domains.agents.effects.models import AgentTreatment, EffectSource, TreatmentOutcome
from src.domains.agents.effects.treatment_repository import TreatmentRepository
from src.domains.users.models import User

pytestmark = pytest.mark.integration


async def _account(session: AsyncSession, name: str) -> UUID:
    user = User(email=f"{name}@test.local", hashed_password="x", is_active=True)
    session.add(user)
    await session.flush()
    return user.id


def _consulted(
    session: AsyncSession, owner: UUID, run_id: str, tool: str = "get_emails_tool"
) -> None:
    session.add(
        AgentTreatment(
            user_id=owner,
            thread_id="thread",
            run_id=run_id,
            source=EffectSource.USER,
            execution_mode="pipeline",
            tool_name=tool,
            mutation_policy="read",
            outcome=TreatmentOutcome.OK,
            duration_ms=12,
            occurred_at=datetime(2026, 11, 3, 9, 0, tzinfo=UTC),
        )
    )


async def test_the_turns_that_consulted_are_told_from_those_that_only_spoke(
    async_session: AsyncSession,
) -> None:
    owner = await _account(async_session, "consulted-mine")
    other = await _account(async_session, "consulted-theirs")
    _consulted(async_session, owner, "run-mail")
    _consulted(async_session, owner, "run-mail", tool="get_events_tool")
    _consulted(async_session, owner, "run-not-asked-about")
    # A run identifier is no boundary between accounts: theirs says nothing of mine.
    _consulted(async_session, other, "run-talk")
    await async_session.commit()

    consulted = await TreatmentRepository(async_session).runs_that_consulted(
        owner, ["run-mail", "run-talk", "run-unknown"]
    )

    assert consulted == {"run-mail"}


async def test_no_turn_asked_about_reads_nothing(async_session: AsyncSession) -> None:
    owner = uuid4()

    assert await TreatmentRepository(async_session).runs_that_consulted(owner, []) == set()
