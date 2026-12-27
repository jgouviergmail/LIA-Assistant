"""The administration's reading of the two built-in lanes, on a real server (ADR-276, 2026-12-24).

``scripts/workboard/pull_feedback.py`` reads every OPEN ticket of both lanes, of
every account, in a transaction the SERVER refuses to write in. Both halves are
statements about PostgreSQL — which rows a WHERE keeps, and what
``SET TRANSACTION READ ONLY`` forbids — so both are driven here against one.
"""

from __future__ import annotations

import json
import uuid
from typing import Any

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession

from scripts.workboard.pull_feedback import begin_read_only, pull_open_feedback
from src.domains.users.models import User
from src.domains.workboard.constants import CLOSED_STATUSES, FeedbackLane, TicketStatus
from src.domains.workboard.models import WorkboardTicket
from src.domains.workboard.schemas import CommentCreate, TicketCreate, TicketUpdate
from src.domains.workboard.service import WorkboardService

pytestmark = pytest.mark.integration

BUGS = FeedbackLane.BUGS.value
IDEAS = FeedbackLane.IDEAS.value

#: PostgreSQL's own code for a write attempted in a read-only transaction.
READ_ONLY_SQL_TRANSACTION = "25006"


def _user(name: str, *, superuser: bool = False) -> User:
    return User(
        email=f"wb_pull_{uuid.uuid4().hex[:8]}@test.local",
        hashed_password="x",
        is_active=True,
        is_verified=True,
        is_superuser=superuser,
        full_name=name,
    )


class People:
    """Two ordinary accounts and an administrator."""

    def __init__(self) -> None:
        self.ada = _user("Ada Lovelace")
        self.bob = _user("Bob Kahn")
        self.admin = _user("Admin Grace", superuser=True)

    @property
    def everyone(self) -> list[User]:
        return [self.ada, self.bob, self.admin]


@pytest.fixture
async def people(async_session: AsyncSession) -> People:
    cast = People()
    async_session.add_all(cast.everyone)
    await async_session.commit()
    return cast


async def _ticket(
    session: AsyncSession, actor: User, *, run: str | None = None, **fields: Any
) -> WorkboardTicket:
    """File one ticket in a transaction of its own, so each has its own instant."""
    ticket = await WorkboardService(session).create(
        actor, TicketCreate(**{"title": "The reminder never rang", **fields}), created_run_id=run
    )
    await session.commit()
    return ticket


async def _close(session: AsyncSession, actor: User, ticket: WorkboardTicket) -> None:
    await WorkboardService(session).update(
        actor, ticket.id, TicketUpdate(status=TicketStatus.DONE.value)
    )
    await session.commit()


class TestWhatTheReadingKeeps:
    async def test_the_open_tickets_of_both_lanes_of_every_account_oldest_first(
        self, async_session: AsyncSession, people: People
    ) -> None:
        bug = await _ticket(async_session, people.ada, feedback_lane=BUGS, run="run-ada-1")
        closed = await _ticket(async_session, people.ada, feedback_lane=IDEAS, title="Old idea")
        await _ticket(async_session, people.ada, title="Groceries")
        idea = await _ticket(async_session, people.bob, feedback_lane=IDEAS, title="Dark mode")
        waiting = await _ticket(async_session, people.bob, feedback_lane=BUGS, title="No sound")
        await WorkboardService(async_session).update(
            people.admin, waiting.id, TicketUpdate(status=TicketStatus.WAITING.value)
        )
        await async_session.commit()
        await _close(async_session, people.admin, closed)

        pulled = await pull_open_feedback(async_session)

        # Every account's, both lanes, nothing closed, nothing filed elsewhere.
        assert [entry["id"] for entry in pulled] == [str(bug.id), str(idea.id), str(waiting.id)]
        assert {entry["lane"] for entry in pulled} == {"ideas", "bugs"}
        assert all(entry["status"] not in CLOSED_STATUSES for entry in pulled)
        assert {entry["author_account_id"] for entry in pulled} == {
            str(people.ada.id),
            str(people.bob.id),
        }
        # The turn a report is about travels with it; a ticket made on the board has none.
        assert pulled[0]["created_run_id"] == "run-ada-1"
        assert pulled[1]["created_run_id"] is None

    async def test_each_ticket_carries_its_thread_and_no_name_or_address(
        self, async_session: AsyncSession, people: People
    ) -> None:
        bug = await _ticket(async_session, people.ada, feedback_lane=BUGS)
        other = await _ticket(async_session, people.bob, feedback_lane=IDEAS, title="Dark mode")
        service = WorkboardService(async_session)
        await service.comment(people.admin, bug.id, CommentCreate(body="Which phone is it?"))
        await async_session.commit()
        await service.comment(people.ada, bug.id, CommentCreate(body="A Pixel 9."))
        await async_session.commit()

        pulled = await pull_open_feedback(async_session)

        by_id = {entry["id"]: entry for entry in pulled}
        thread = by_id[str(bug.id)]["comments"]
        assert [(comment["author_kind"], comment["body"]) for comment in thread] == [
            ("admin", "Which phone is it?"),
            ("user", "A Pixel 9."),
        ]
        assert [comment["author_account_id"] for comment in thread] == [
            str(people.admin.id),
            str(people.ada.id),
        ]
        assert by_id[str(other.id)]["comments"] == []
        # Identifiers, never people: no name and no address of anybody involved.
        written = json.dumps(pulled, ensure_ascii=False)
        for person in people.everyone:
            assert person.email not in written
            assert str(person.full_name) not in written

    async def test_an_instance_nobody_reported_to_answers_an_empty_list(
        self, async_session: AsyncSession, people: People
    ) -> None:
        await _ticket(async_session, people.ada, title="Groceries")

        assert await pull_open_feedback(async_session) == []


class TestTheTransaction:
    async def test_the_server_refuses_a_write_once_the_reading_began(
        self, async_session: AsyncSession, people: People
    ) -> None:
        await _ticket(async_session, people.ada, feedback_lane=BUGS)

        await begin_read_only(async_session)
        # The reading itself goes through…
        assert len(await pull_open_feedback(async_session)) == 1
        # …and a write, whoever attempted it, is refused by PostgreSQL itself.
        with pytest.raises(DBAPIError) as refused:
            await async_session.execute(
                text("UPDATE workboard_tickets SET title = 'changed' WHERE owner_user_id = :owner"),
                {"owner": people.ada.id},
            )
        assert getattr(refused.value.orig, "sqlstate", None) == READ_ONLY_SQL_TRANSACTION
        await async_session.rollback()

        # Nothing was changed, and the next transaction writes again.
        assert (await pull_open_feedback(async_session))[0]["title"] == "The reminder never rang"
