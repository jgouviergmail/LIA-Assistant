"""What an administrator may do to a ticket the administration holds (ADR-276, 2026-12-24).

A HOLDER's rights, never the owner's: the column, the priority, the dates, a
comment, their own follow flag. Never the owner's words, never its lane, never
a hand-over, never a deletion, never a step under it — and LIA never runs it.
Every act is written in the ticket's history under the administration's kind
with the account that made it, so two administrators acting on one ticket are
told apart.

Driven through the real service against PostgreSQL, the rows read back from the
tables: the rights are refusals of the service, and a stubbed repository would
show none of them.
"""

from __future__ import annotations

import asyncio
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
import pytest_asyncio
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from src.core.config import settings
from src.core.exceptions import BaseAPIException, ResourceNotFoundError
from src.domains.agents.application.workboard_comment import (
    execute_workboard_comment,
    prepare_workboard_comment,
)
from src.domains.agents.application.workboard_comment_schemas import WorkboardCommentInput
from src.domains.users.models import User
from src.domains.users.preference_cas import PreferenceWriteReceipt
from src.domains.workboard.constants import (
    ActorKind,
    AssigneeKind,
    FeedbackLane,
    TicketEventKind,
    WorkboardError,
)
from src.domains.workboard.models import WorkboardComment, WorkboardTicket, WorkboardTicketEvent
from src.domains.workboard.repository import WorkboardRepository
from src.domains.workboard.schemas import CommentCreate, TicketCreate, TicketUpdate
from src.domains.workboard.service import WorkboardService

pytestmark = pytest.mark.integration

BUGS = FeedbackLane.BUGS.value
IDEAS = FeedbackLane.IDEAS.value
ADMIN = ActorKind.ADMIN.value
USER = ActorKind.USER.value
NOW = datetime.now(UTC)


def _user(name: str, *, superuser: bool = False) -> User:
    return User(
        email=f"wb_rights_{uuid.uuid4().hex[:8]}@test.local",
        hashed_password="x",
        is_active=True,
        is_verified=True,
        is_superuser=superuser,
        full_name=name,
    )


def _code(exc: BaseAPIException) -> str:
    return exc.detail if isinstance(exc.detail, str) else str(exc.detail)


class People:
    """An author, a stranger and two administrators."""

    def __init__(self) -> None:
        self.owner = _user("Lane Owner")
        self.other = _user("Other Account")
        self.admin_a = _user("Admin Ada", superuser=True)
        self.admin_b = _user("Admin Bo", superuser=True)


@pytest.fixture
async def people(async_session: AsyncSession) -> People:
    cast = People()
    async_session.add_all([cast.owner, cast.other, cast.admin_a, cast.admin_b])
    await async_session.commit()
    return cast


async def _ticket(session: AsyncSession, actor: User, **fields: Any) -> WorkboardTicket:
    ticket = await WorkboardService(session).create(
        actor, TicketCreate(**{"title": "The reminder never rang", **fields})
    )
    await session.commit()
    return ticket


@dataclass(frozen=True)
class Filed:
    """A ticket under test, by its id: a row object expires with the write that touched it."""

    id: uuid.UUID


@pytest.fixture
async def lane_ticket(async_session: AsyncSession, people: People) -> Filed:
    """The owner's bug report, held by the administration."""
    ticket = await _ticket(
        async_session, people.owner, feedback_lane=BUGS, description="Steps to reproduce."
    )
    return Filed(ticket.id)


async def _refusal(
    session: AsyncSession, write: Callable[[], Awaitable[object]]
) -> BaseAPIException:
    """The refusal a write answers, everything it touched rolled back behind it.

    To a SAVEPOINT, never the whole transaction: a full rollback expires every
    loaded row, the actors included.
    """
    with pytest.raises(BaseAPIException) as refused:
        async with session.begin_nested():
            await write()
    return refused.value


async def _update(
    session: AsyncSession, actor: User, ticket_id: uuid.UUID, **changes: Any
) -> WorkboardTicket:
    ticket = await WorkboardService(session).update(actor, ticket_id, TicketUpdate(**changes))
    await session.commit()
    return ticket


async def _refused(session: AsyncSession, actor: User, ticket_id: uuid.UUID, **changes: Any) -> str:
    """The code a refused update answers."""
    service = WorkboardService(session)
    return _code(
        await _refusal(session, lambda: service.update(actor, ticket_id, TicketUpdate(**changes)))
    )


async def _stored(session: AsyncSession, ticket_id: uuid.UUID) -> WorkboardTicket:
    """The row as the TABLE holds it, never as an object remembers it."""
    stmt = (
        select(WorkboardTicket)
        .where(WorkboardTicket.id == ticket_id)
        .execution_options(populate_existing=True)
    )
    return (await session.execute(stmt)).scalar_one()


async def _acts(
    session: AsyncSession, ticket_id: uuid.UUID
) -> list[tuple[str, str, uuid.UUID | None]]:
    """The history after the creation: what was done, under which kind, by which account."""
    rows = await session.execute(
        select(WorkboardTicketEvent)
        .where(
            WorkboardTicketEvent.ticket_id == ticket_id,
            WorkboardTicketEvent.kind != TicketEventKind.CREATED.value,
        )
        .order_by(WorkboardTicketEvent.created_at, WorkboardTicketEvent.id)
    )
    return [(event.kind, event.actor_kind, event.actor_user_id) for event in rows.scalars().all()]


class TestWhatAnAdministratorMayDo:
    async def test_they_move_it_to_another_column(
        self, async_session: AsyncSession, people: People, lane_ticket: Filed
    ) -> None:
        await _update(async_session, people.admin_a, lane_ticket.id, status="in_progress")
        assert (await _stored(async_session, lane_ticket.id)).status == "in_progress"
        assert await _acts(async_session, lane_ticket.id) == [
            (TicketEventKind.STATUS_CHANGED.value, ADMIN, people.admin_a.id)
        ]

    async def test_they_set_its_priority_and_its_dates(
        self, async_session: AsyncSession, people: People, lane_ticket: Filed
    ) -> None:
        due = NOW + timedelta(days=3)
        await _update(async_session, people.admin_a, lane_ticket.id, priority="urgent", due_at=due)
        stored = await _stored(async_session, lane_ticket.id)
        assert (stored.priority, stored.due_at) == ("urgent", due)
        assert await _acts(async_session, lane_ticket.id) == [
            (TicketEventKind.PRIORITY_CHANGED.value, ADMIN, people.admin_a.id),
            (TicketEventKind.DATES_CHANGED.value, ADMIN, people.admin_a.id),
        ]

    async def test_they_comment_under_the_administrations_name(
        self, async_session: AsyncSession, people: People, lane_ticket: Filed
    ) -> None:
        service = WorkboardService(async_session)
        await service.comment(
            people.admin_a, lane_ticket.id, CommentCreate(body="Fixed in the next version.")
        )
        await async_session.commit()
        comment = (
            await async_session.execute(
                select(WorkboardComment).where(WorkboardComment.ticket_id == lane_ticket.id)
            )
        ).scalar_one()
        assert (comment.author_kind, comment.author_user_id) == (ADMIN, people.admin_a.id)

    async def test_they_drag_it_within_its_lane(
        self, async_session: AsyncSession, people: People, lane_ticket: Filed
    ) -> None:
        await WorkboardService(async_session).move(people.admin_a, lane_ticket.id, "done", 0)
        await async_session.commit()
        stored = await _stored(async_session, lane_ticket.id)
        assert (stored.status, stored.feedback_lane) == ("done", BUGS)

    async def test_their_follow_flag_is_the_holders_never_the_authors(
        self, async_session: AsyncSession, people: People, lane_ticket: Filed
    ) -> None:
        """Both sides follow a report from its filing, and each switches its own."""
        await _update(async_session, people.owner, lane_ticket.id, follow=False)
        stored = await _stored(async_session, lane_ticket.id)
        assert (stored.follow_owner, stored.follow_assignee) == (False, True)

        await _update(async_session, people.admin_a, lane_ticket.id, follow=False)
        await _update(async_session, people.owner, lane_ticket.id, follow=True)
        stored = await _stored(async_session, lane_ticket.id)
        assert (stored.follow_owner, stored.follow_assignee) == (True, False)

    async def test_what_they_switched_off_stays_off_when_the_author_changes_its_lane(
        self, async_session: AsyncSession, people: People, lane_ticket: Filed
    ) -> None:
        """From « Bugs » to « Ideas » the administration held it and still does:
        nothing is handed over, so nothing is switched back on."""
        await _update(async_session, people.admin_a, lane_ticket.id, follow=False)

        await _update(async_session, people.owner, lane_ticket.id, feedback_lane=IDEAS)

        stored = await _stored(async_session, lane_ticket.id)
        assert (stored.feedback_lane, stored.follow_assignee) == (IDEAS, False)

    async def test_two_administrators_are_told_apart_in_its_history(
        self, async_session: AsyncSession, people: People, lane_ticket: Filed
    ) -> None:
        """Review focus: the last state written wins, and each act names who made it."""
        await _update(async_session, people.admin_a, lane_ticket.id, status="in_progress")
        await _update(async_session, people.admin_b, lane_ticket.id, status="done")
        assert (await _stored(async_session, lane_ticket.id)).status == "done"
        assert await _acts(async_session, lane_ticket.id) == [
            (TicketEventKind.STATUS_CHANGED.value, ADMIN, people.admin_a.id),
            (TicketEventKind.STATUS_CHANGED.value, ADMIN, people.admin_b.id),
        ]


class TestWhatStaysTheAuthors:
    @pytest.mark.parametrize(
        "change",
        [
            {"title": "Another title"},
            {"description": "Another description"},
            {"done_when": "It rings"},
        ],
    )
    async def test_their_words(
        self,
        async_session: AsyncSession,
        people: People,
        lane_ticket: Filed,
        change: dict[str, str],
    ) -> None:
        code = await _refused(async_session, people.admin_a, lane_ticket.id, **change)
        assert code == WorkboardError.PEER_CANNOT_EDIT_FIELD.value
        stored = await _stored(async_session, lane_ticket.id)
        assert (stored.title, stored.description, stored.done_when) == (
            "The reminder never rang",
            "Steps to reproduce.",
            None,
        )

    @pytest.mark.parametrize(
        "change",
        [{"clear_category": True}, {"feedback_lane": IDEAS}],
    )
    async def test_where_it_is_filed(
        self,
        async_session: AsyncSession,
        people: People,
        lane_ticket: Filed,
        change: dict[str, object],
    ) -> None:
        """An administrator neither takes it out of its lane nor moves it to the other one."""
        code = await _refused(async_session, people.admin_a, lane_ticket.id, **change)
        assert code == WorkboardError.PEER_CANNOT_EDIT_FIELD.value
        stored = await _stored(async_session, lane_ticket.id)
        assert (stored.feedback_lane, stored.assignee_kind) == (BUGS, AssigneeKind.ADMIN.value)

    async def test_a_drop_in_another_lane(
        self, async_session: AsyncSession, people: People, lane_ticket: Filed
    ) -> None:
        service = WorkboardService(async_session)
        refused = await _refusal(
            async_session,
            lambda: service.move(people.admin_a, lane_ticket.id, "todo", 0, feedback_lane=IDEAS),
        )
        assert _code(refused) == WorkboardError.PEER_CANNOT_EDIT_FIELD.value

    @pytest.mark.parametrize("to", ["lia", "me", "themselves", "another"])
    async def test_who_holds_it(
        self,
        async_session: AsyncSession,
        people: People,
        lane_ticket: Filed,
        to: str,
    ) -> None:
        """An administrator does not pass it on: it is the administration's while it is filed there."""
        change: dict[str, object] = {
            "lia": {"assignee": "lia"},
            "me": {"assignee": "me"},
            "themselves": {"assignee_user_id": people.admin_a.id},
            "another": {"assignee_user_id": people.admin_b.id},
        }[to]
        code = await _refused(async_session, people.admin_a, lane_ticket.id, **change)
        assert code == WorkboardError.LANE_HOLDER_FIXED.value
        stored = await _stored(async_session, lane_ticket.id)
        assert (stored.assignee_kind, stored.assignee_user_id) == (AssigneeKind.ADMIN.value, None)

    async def test_its_deletion(
        self, async_session: AsyncSession, people: People, lane_ticket: Filed
    ) -> None:
        service = WorkboardService(async_session)
        refused = await _refusal(
            async_session, lambda: service.delete(people.admin_a, lane_ticket.id)
        )
        assert _code(refused) == WorkboardError.PEER_CANNOT_DELETE.value
        assert (await _stored(async_session, lane_ticket.id)).id == lane_ticket.id

    async def test_its_steps(
        self, async_session: AsyncSession, people: People, lane_ticket: Filed
    ) -> None:
        service = WorkboardService(async_session)
        step = TicketCreate(title="A step", parent_id=lane_ticket.id)
        refused = await _refusal(async_session, lambda: service.create(people.admin_a, step))
        assert _code(refused) == WorkboardError.PARENT_NOT_OWNED.value

    async def test_its_order(
        self, async_session: AsyncSession, people: People, lane_ticket: Filed
    ) -> None:
        own = await _ticket(async_session, people.admin_a, title="The administrator's own")
        code = await _refused(async_session, people.admin_a, lane_ticket.id, after=[own.id])
        assert code == WorkboardError.PEER_CANNOT_EDIT_FIELD.value

    async def test_how_it_would_run_which_is_never(
        self, async_session: AsyncSession, people: People, lane_ticket: Filed
    ) -> None:
        """The mode and the closing rule are the owner's; sent by a holder they change nothing."""
        before = await _stored(async_session, lane_ticket.id)
        mode, closes = before.execution_mode, before.close_when_met
        await _update(
            async_session,
            people.admin_a,
            lane_ticket.id,
            execution_mode="pipeline" if mode != "pipeline" else "react",
            close_when_met=not closes,
        )
        after = await _stored(async_session, lane_ticket.id)
        assert (after.execution_mode, after.close_when_met) == (mode, closes)
        assert await _acts(async_session, lane_ticket.id) == []


class TestWhoIsAnAdministratorHere:
    async def test_the_author_keeps_every_right_and_signs_as_themselves(
        self, async_session: AsyncSession, people: People, lane_ticket: Filed
    ) -> None:
        await _update(
            async_session, people.owner, lane_ticket.id, title="It rang twice", status="idea"
        )
        assert (await _stored(async_session, lane_ticket.id)).title == "It rang twice"
        assert await _acts(async_session, lane_ticket.id) == [
            (TicketEventKind.STATUS_CHANGED.value, USER, people.owner.id)
        ]
        assert await WorkboardService(async_session).delete(people.owner, lane_ticket.id) == 1

    async def test_an_administrator_who_filed_it_is_its_author(
        self, async_session: AsyncSession, people: People
    ) -> None:
        """On their own ticket they are its owner, like anyone: the administration's
        kind signs what is done to somebody else's."""
        own = await _ticket(async_session, people.admin_a, feedback_lane=IDEAS)
        await _update(
            async_session, people.admin_a, own.id, title="A better idea", status="in_progress"
        )
        assert (await _stored(async_session, own.id)).title == "A better idea"
        assert await _acts(async_session, own.id) == [
            (TicketEventKind.STATUS_CHANGED.value, USER, people.admin_a.id)
        ]
        # The other administrator acts on it as the administration.
        await _update(async_session, people.admin_b, own.id, status="done")
        assert (await _acts(async_session, own.id))[-1] == (
            TicketEventKind.STATUS_CHANGED.value,
            ADMIN,
            people.admin_b.id,
        )

    async def test_nobody_else_reaches_it(
        self, async_session: AsyncSession, people: People, lane_ticket: Filed
    ) -> None:
        service = WorkboardService(async_session)
        moved = await _refusal(
            async_session,
            lambda: service.update(people.other, lane_ticket.id, TicketUpdate(status="done")),
        )
        said = await _refusal(
            async_session,
            lambda: service.comment(people.other, lane_ticket.id, CommentCreate(body="Me too")),
        )
        # The neutral answer an unknown id gets: nothing tells a stranger it exists.
        assert isinstance(moved, ResourceNotFoundError) and isinstance(said, ResourceNotFoundError)

    async def test_a_role_taken_away_is_a_right_taken_away_at_once(
        self, async_session: AsyncSession, people: People, lane_ticket: Filed
    ) -> None:
        people.admin_a.is_superuser = False
        await async_session.commit()
        service = WorkboardService(async_session)
        refused = await _refusal(
            async_session,
            lambda: service.update(people.admin_a, lane_ticket.id, TicketUpdate(status="done")),
        )
        assert isinstance(refused, ResourceNotFoundError)
        assert (await _stored(async_session, lane_ticket.id)).status == "todo"

    async def test_an_administrator_has_no_right_on_what_is_not_filed_there(
        self, async_session: AsyncSession, people: People
    ) -> None:
        private = Filed((await _ticket(async_session, people.owner, title="Buy bread")).id)
        service = WorkboardService(async_session)
        refused = await _refusal(
            async_session,
            lambda: service.update(people.admin_a, private.id, TicketUpdate(status="done")),
        )
        assert isinstance(refused, ResourceNotFoundError)


class TestFromTheChat:
    """The assistant's doors answer to the same rule: there is one signature, the service's."""

    async def test_an_administrator_comments_under_the_administrations_name(
        self,
        async_session: AsyncSession,
        people: People,
        lane_ticket: Filed,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """The confirmation verifies the row the service wrote against that rule: a
        second spelling of it would refuse every comment of an administrator."""
        monkeypatch.setattr(settings, "workboard_enabled", True)
        admin_id = people.admin_a.id
        draft = await prepare_workboard_comment(
            async_session,
            admin_id,
            WorkboardCommentInput(ticket_id=lane_ticket.id, body="Reproduced on the test bench."),
        )
        receipt = PreferenceWriteReceipt()
        await execute_workboard_comment(async_session, admin_id, draft, receipt)
        assert receipt.committed
        posted = await async_session.get(WorkboardComment, draft.command_id)
        assert posted is not None
        assert (posted.author_kind, posted.author_user_id) == (ADMIN, admin_id)

    async def test_the_author_still_comments_as_themselves(
        self,
        async_session: AsyncSession,
        people: People,
        lane_ticket: Filed,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        monkeypatch.setattr(settings, "workboard_enabled", True)
        owner_id = people.owner.id
        draft = await prepare_workboard_comment(
            async_session,
            owner_id,
            WorkboardCommentInput(ticket_id=lane_ticket.id, body="It happens every morning."),
        )
        receipt = PreferenceWriteReceipt()
        await execute_workboard_comment(async_session, owner_id, draft, receipt)
        posted = await async_session.get(WorkboardComment, draft.command_id)
        assert posted is not None and (posted.author_kind, posted.author_user_id) == (
            USER,
            owner_id,
        )


class TestLiaNeverRunsIt:
    async def test_the_sweep_never_offers_it(
        self, async_session: AsyncSession, people: People, lane_ticket: Filed
    ) -> None:
        """A ticket ready to start, in « todo »: the sweep takes LIA's, never the administration's."""
        mine = await _ticket(async_session, people.owner, title="For LIA", assignee="lia")
        claimable = WorkboardRepository(async_session).claimable_stmt(
            NOW + timedelta(minutes=1),
            max_runs=settings.workboard_max_runs_per_ticket,
            max_attempts=settings.workboard_run_max_attempts,
        )
        offered = [row.id for row in (await async_session.execute(claimable)).scalars().all()]
        assert offered == [mine.id]
        assert (await _stored(async_session, lane_ticket.id)).status == "todo"

    @pytest.mark.parametrize("who", ["author", "administrator"])
    async def test_nobody_can_ask_for_a_run(
        self, async_session: AsyncSession, people: People, lane_ticket: Filed, who: str
    ) -> None:
        actor = people.owner if who == "author" else people.admin_a
        service = WorkboardService(async_session)
        refused = await _refusal(async_session, lambda: service.run_now(actor, lane_ticket.id))
        assert _code(refused) == WorkboardError.RUN_NOW_REQUIRES_LIA.value


# --------------------------------------------------------------------------
# Two administrators, one ticket, at once. REAL connections: the
# savepoint-isolated session keeps everything in one transaction, where neither
# writer could wait on the other.
# --------------------------------------------------------------------------


@pytest_asyncio.fixture
async def racing_sessions(async_engine: Any, test_database_url: str) -> Any:
    """A sessionmaker whose writes really commit, and the accounts it cleans up."""
    engine = create_async_engine(test_database_url, echo=False)
    maker = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    marker = f"wb_rights_race_{uuid.uuid4().hex}"
    yield maker, marker
    async with maker() as session:
        await session.execute(delete(User).where(User.email.like(f"{marker}%")))
        await session.commit()
    await engine.dispose()


def _racer(marker: str, role: str, *, superuser: bool = False) -> User:
    return User(
        email=f"{marker}_{role}@test.local",
        hashed_password="x",
        is_active=True,
        is_verified=True,
        is_superuser=superuser,
        full_name=role,
    )


async def _move_and_hold(
    maker: Any,
    actor_id: uuid.UUID,
    ticket_id: uuid.UUID,
    status: str,
    *,
    wrote: asyncio.Event,
    after: asyncio.Event | None = None,
    hold: float = 0.0,
) -> None:
    """Change the column in a transaction of its own, then keep it open a while.

    Ordered by events, never by two clocks: a writer starts once ``after`` is
    set and says ``wrote`` as soon as its own change is made — still uncommitted.
    """
    if after is not None:
        await after.wait()
    async with maker() as session, session.begin():
        actor = await session.get(User, actor_id)
        assert actor is not None
        await WorkboardService(session).update(actor, ticket_id, TicketUpdate(status=status))
        wrote.set()
        await asyncio.sleep(hold)


class TestTwoAdministratorsAtOnce:
    async def test_the_second_write_waits_for_the_first_and_both_are_in_the_history(
        self, racing_sessions: Any
    ) -> None:
        """Review focus: the last state written wins under the row lock, each act signed."""
        maker, marker = racing_sessions
        async with maker() as session:
            author = _racer(marker, "author")
            first = _racer(marker, "first", superuser=True)
            second = _racer(marker, "second", superuser=True)
            session.add_all([author, first, second])
            await session.commit()
            ticket = await WorkboardService(session).create(
                author, TicketCreate(title="The reminder never rang", feedback_lane=BUGS)
            )
            await session.commit()
            ticket_id, first_id, second_id = ticket.id, first.id, second.id

        # The first writer changes the column and holds its transaction open; the
        # second starts only then, so it meets the first one's uncommitted write.
        first_wrote, second_wrote = asyncio.Event(), asyncio.Event()
        await asyncio.gather(
            _move_and_hold(maker, first_id, ticket_id, "in_progress", wrote=first_wrote, hold=0.5),
            _move_and_hold(
                maker, second_id, ticket_id, "validating", wrote=second_wrote, after=first_wrote
            ),
        )

        async with maker() as session:
            assert (await _stored(session, ticket_id)).status == "validating"
            events = (
                (
                    await session.execute(
                        select(WorkboardTicketEvent)
                        .where(
                            WorkboardTicketEvent.ticket_id == ticket_id,
                            WorkboardTicketEvent.kind == TicketEventKind.STATUS_CHANGED.value,
                        )
                        .order_by(WorkboardTicketEvent.created_at, WorkboardTicketEvent.id)
                    )
                )
                .scalars()
                .all()
            )
        # The second writer read the column the FIRST had written: it waited on the
        # row instead of overwriting from the state both had seen.
        assert [
            (event.actor_kind, event.actor_user_id, event.payload["from"], event.payload["to"])
            for event in events
        ] == [
            (ADMIN, first_id, "todo", "in_progress"),
            (ADMIN, second_id, "in_progress", "validating"),
        ]
