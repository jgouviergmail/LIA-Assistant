"""The lane mark and the administration's hold, on a real server (ADR-276, 2026-12-23).

The invariant « a ticket of a built-in lane has no category and is held by the
administration » lives in the service: the database carries NO constraint
tying those columns, because a foreign-key action touches one of them and a
``CHECK`` cannot be deferred (the lesson ``peer_connection_id`` taught this
table). What only PostgreSQL can prove is checked here:

- a row that carries a lane AND a category — a state the service never writes —
  loses its category when the category goes, and nothing else: no constraint
  rejects the foreign key's own ``SET NULL``;
- the administration is a ROLE, so an administrator's account leaving releases
  nothing and breaks nothing: the ticket is held as before;
- the turn reference takes a run id as wide as the registers store one.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

import pytest
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.domains.agents.effects.models import AgentDecision
from src.domains.users.models import User
from src.domains.workboard.constants import (
    ActorKind,
    AssigneeKind,
    FeedbackLane,
    TicketPriority,
    TicketStatus,
)
from src.domains.workboard.models import WorkboardCategory, WorkboardTicket

pytestmark = pytest.mark.integration


def _user(name: str, *, superuser: bool = False) -> User:
    return User(
        email=f"wb_lane_{uuid.uuid4().hex[:8]}@test.local",
        hashed_password="x",
        is_active=True,
        is_verified=True,
        is_superuser=superuser,
        full_name=name,
    )


def _lane_ticket(owner: User, **overrides: object) -> WorkboardTicket:
    values: dict[str, object] = {
        "owner_user_id": owner.id,
        "title": "The reminder never rang",
        "status": TicketStatus.TODO.value,
        "priority": TicketPriority.MEDIUM.value,
        "assignee_kind": AssigneeKind.ADMIN.value,
        "assignee_user_id": None,
        "feedback_lane": FeedbackLane.BUGS.value,
        "position": 0,
        "created_by": ActorKind.USER.value,
        "status_changed_at": datetime.now(UTC),
        "run_attempts": 0,
        "run_count": 0,
        "nudge_count": 0,
    }
    return WorkboardTicket(**{**values, **overrides})


async def _stored(session: AsyncSession, ticket_id: uuid.UUID) -> WorkboardTicket:
    """The row as the TABLE holds it, never as the session remembers it."""
    stmt = (
        select(WorkboardTicket)
        .where(WorkboardTicket.id == ticket_id)
        .execution_options(populate_existing=True)
    )
    return (await session.execute(stmt)).scalar_one()


class TestNoConstraintTiesTheLaneToAnotherColumn:
    async def test_deleting_a_category_leaves_a_lane_ticket_alone(
        self, async_session: AsyncSession
    ) -> None:
        owner = _user("Lane Owner")
        async_session.add(owner)
        await async_session.flush()
        category = WorkboardCategory(
            owner_user_id=owner.id, name="Home", name_key="home", position=0
        )
        async_session.add(category)
        await async_session.flush()
        # The state the service forbids, written past it: the foreign key must
        # still be free to do its work on it.
        ticket = _lane_ticket(owner, category_id=category.id)
        async_session.add(ticket)
        await async_session.commit()

        await async_session.execute(
            delete(WorkboardCategory).where(WorkboardCategory.id == category.id)
        )
        await async_session.commit()

        stored = await _stored(async_session, ticket.id)
        assert stored.category_id is None
        assert stored.feedback_lane == FeedbackLane.BUGS.value
        assert stored.assignee_kind == AssigneeKind.ADMIN.value


class TestTheAdministrationIsARoleNotAnAccount:
    async def test_an_administrator_leaving_releases_nothing(
        self, async_session: AsyncSession
    ) -> None:
        """No account holds the ticket, so no foreign-key action reaches it."""
        owner, admin = _user("Reporter"), _user("Admin", superuser=True)
        async_session.add_all([owner, admin])
        await async_session.flush()
        ticket = _lane_ticket(owner)
        async_session.add(ticket)
        await async_session.commit()

        await async_session.execute(delete(User).where(User.id == admin.id))
        await async_session.commit()

        stored = await _stored(async_session, ticket.id)
        assert (stored.assignee_kind, stored.assignee_user_id, stored.feedback_lane) == (
            AssigneeKind.ADMIN.value,
            None,
            FeedbackLane.BUGS.value,
        )


class TestTheTurnReference:
    async def test_a_run_id_as_wide_as_the_registers_take_is_stored_whole(
        self, async_session: AsyncSession
    ) -> None:
        owner = _user("Reporter")
        async_session.add(owner)
        await async_session.flush()
        widest = "r" * AgentDecision.__table__.c.run_id.type.length
        ticket = _lane_ticket(owner, created_run_id=widest)
        async_session.add(ticket)
        await async_session.commit()

        assert (await _stored(async_session, ticket.id)).created_run_id == widest

    async def test_a_ticket_made_on_the_board_names_no_turn(
        self, async_session: AsyncSession
    ) -> None:
        owner = _user("Reporter")
        async_session.add(owner)
        await async_session.flush()
        ticket = _lane_ticket(owner, feedback_lane=None, assignee_kind=AssigneeKind.HUMAN.value)
        async_session.add(ticket)
        await async_session.commit()

        stored = await _stored(async_session, ticket.id)
        assert (stored.created_run_id, stored.feedback_lane) == (None, None)
