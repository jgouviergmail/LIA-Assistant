"""Who reads a ticket the administration holds, proven on a real server (ADR-276, 2026-12-24).

A ticket filed in a built-in lane shows on the board of every administrator of
the instance, and on nobody else's but its owner's. That sight is a clause of
the board's ONE predicate, read from ``users`` at every query — so a role taken
away is a board that changes at the next read, with no maintenance task.

Two sights are told apart, and both are driven here against PostgreSQL:

- the BOARD (``visible_predicate``): the page, its counts, its lanes, the
  detail, the fence a write takes;
- what is the reader's OWN (``personal_predicate``): everything that describes
  the person or speaks to them unasked — their portrait, the proactive
  discussions, the heartbeat's nudges, « needs me », the dashboard card, the
  radio, the feed. What other accounts file never reaches an administrator
  there (owner, 2026-12-22).
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from sqlalchemy import func, select, text
from sqlalchemy.dialects import postgresql
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.exceptions import ResourceNotFoundError
from src.domains.feed.sources.workboard import latest_news_stmt
from src.domains.radio.readers.tickets import closed_since_stmt
from src.domains.shared.discussion_sources import SourceKey
from src.domains.shared.portrait_sources import portrait_lines
from src.domains.users.administrators import names_for_administrator
from src.domains.users.models import User
from src.domains.workboard import discussion_source, portrait_source
from src.domains.workboard.board_queries import (
    BoardFilters,
    held_by_administration,
    personal_predicate,
)
from src.domains.workboard.category_service import WorkboardCategoryService
from src.domains.workboard.constants import (
    STATUS_ORDER,
    ActorKind,
    AssigneeKind,
    FeedbackLane,
    TicketEventKind,
    TicketPriority,
    TicketStatus,
)
from src.domains.workboard.lane_authors import lane_authors
from src.domains.workboard.models import WorkboardTicket, WorkboardTicketEvent
from src.domains.workboard.repository import WorkboardRepository
from src.domains.workboard.schemas import CategoryCreate, TicketCreate, TicketUpdate
from src.domains.workboard.service import WorkboardService
from src.domains.workboard.summary_queries import read_attention, read_needs
from tests.integration.domains.proactive_discussions.test_memory_portrait_sources import (
    read_request,
)

pytestmark = pytest.mark.integration

BUGS = FeedbackLane.BUGS.value
IDEAS = FeedbackLane.IDEAS.value
NOW = datetime.now(UTC)


def _user(name: str, *, superuser: bool = False) -> User:
    return User(
        email=f"wb_sight_{uuid.uuid4().hex[:8]}@test.local",
        hashed_password="x",
        is_active=True,
        is_verified=True,
        is_superuser=superuser,
        full_name=name,
    )


class People:
    """Two ordinary accounts and two administrators."""

    def __init__(self) -> None:
        self.owner = _user("Lane Owner")
        self.other = _user("Other Account")
        self.admin_a = _user("Admin Ada", superuser=True)
        self.admin_b = _user("Admin Bo", superuser=True)

    @property
    def everyone(self) -> list[User]:
        return [self.owner, self.other, self.admin_a, self.admin_b]


@pytest.fixture
async def people(async_session: AsyncSession) -> People:
    cast = People()
    async_session.add_all(cast.everyone)
    await async_session.commit()
    return cast


async def _ticket(session: AsyncSession, actor: User, **fields: Any) -> WorkboardTicket:
    ticket = await WorkboardService(session).create(
        actor, TicketCreate(**{"title": "The reminder never rang", **fields})
    )
    await session.commit()
    return ticket


@pytest.fixture
async def lane_ticket(async_session: AsyncSession, people: People) -> WorkboardTicket:
    """The owner's bug report, held by the administration."""
    return await _ticket(async_session, people.owner, feedback_lane=BUGS)


async def _board_ids(
    session: AsyncSession, reader: User, filters: BoardFilters | None = None
) -> set[uuid.UUID]:
    rows, _total = await WorkboardRepository(session).list_board(
        reader.id, filters or BoardFilters(), limit=500, offset=0
    )
    return {row.id for row in rows}


async def _ids(session: AsyncSession, statement: Any) -> set[uuid.UUID]:
    return set((await session.execute(statement)).scalars().all())


class TestTheBoard:
    async def test_every_administrator_reads_a_lane_ticket(
        self, async_session: AsyncSession, people: People, lane_ticket: WorkboardTicket
    ) -> None:
        for admin in (people.admin_a, people.admin_b):
            assert lane_ticket.id in await _board_ids(async_session, admin)

    async def test_its_owner_still_reads_it(
        self, async_session: AsyncSession, people: People, lane_ticket: WorkboardTicket
    ) -> None:
        assert lane_ticket.id in await _board_ids(async_session, people.owner)

    async def test_an_ordinary_account_never_reads_anothers_lane_ticket(
        self, async_session: AsyncSession, people: People, lane_ticket: WorkboardTicket
    ) -> None:
        repository = WorkboardRepository(async_session)
        assert lane_ticket.id not in await _board_ids(async_session, people.other)
        assert await repository.get_visible(lane_ticket.id, people.other.id) is None
        assert await repository.count_visible([lane_ticket.id], people.other.id) == 0
        with pytest.raises(ResourceNotFoundError):
            await WorkboardService(async_session).get(people.other, lane_ticket.id)

    async def test_an_administrator_reads_nothing_else_of_another_account(
        self, async_session: AsyncSession, people: People
    ) -> None:
        """The administration holds what is filed in a lane, and only that."""
        private = await _ticket(async_session, people.owner, title="Buy bread")
        assert private.id not in await _board_ids(async_session, people.admin_a)
        assert (
            await WorkboardRepository(async_session).get_visible(private.id, people.admin_a.id)
            is None
        )

    async def test_a_demoted_administrator_stops_reading_at_once(
        self, async_session: AsyncSession, people: People, lane_ticket: WorkboardTicket
    ) -> None:
        people.admin_a.is_superuser = False
        await async_session.flush()
        assert lane_ticket.id not in await _board_ids(async_session, people.admin_a)
        assert lane_ticket.id in await _board_ids(async_session, people.admin_b)

    @pytest.mark.parametrize("gone", ["inactive", "deleted"])
    async def test_an_administrator_whose_account_is_closed_reads_none(
        self, async_session: AsyncSession, people: People, lane_ticket: WorkboardTicket, gone: str
    ) -> None:
        people.admin_a.is_active = False
        if gone == "deleted":
            people.admin_a.deleted_at = NOW
        await async_session.flush()
        assert lane_ticket.id not in await _board_ids(async_session, people.admin_a)

    async def test_the_ticket_leaves_their_board_with_its_lane(
        self, async_session: AsyncSession, people: People, lane_ticket: WorkboardTicket
    ) -> None:
        """Review focus: the owner takes it back, the administrators no longer see it."""
        await WorkboardService(async_session).update(
            people.owner, lane_ticket.id, TicketUpdate(clear_category=True)
        )
        await async_session.commit()
        assert lane_ticket.id not in await _board_ids(async_session, people.admin_a)
        assert lane_ticket.id in await _board_ids(async_session, people.owner)

    async def test_an_administrator_opens_its_detail(
        self, async_session: AsyncSession, people: People, lane_ticket: WorkboardTicket
    ) -> None:
        bundle = await WorkboardService(async_session).get(people.admin_a, lane_ticket.id)
        assert bundle.ticket.id == lane_ticket.id
        assert [event.kind for event in bundle.events] == [TicketEventKind.CREATED.value]

    async def test_a_board_full_of_other_accounts_tickets_stays_paged_and_exact(
        self, async_session: AsyncSession, people: People
    ) -> None:
        """Review focus: the total is an aggregate, and two pages never share a ticket."""
        filed = [
            await _ticket(async_session, author, title=f"Report {index}", feedback_lane=BUGS)
            for index, author in enumerate([people.owner, people.other] * 4)
        ]
        repository = WorkboardRepository(async_session)
        first, total = await repository.list_board(
            people.admin_a.id, BoardFilters(sort="created"), limit=5, offset=0
        )
        second, again = await repository.list_board(
            people.admin_a.id, BoardFilters(sort="created"), limit=5, offset=5
        )
        assert total == again == len(filed) == 8
        seen = [row.id for row in (*first, *second)]
        assert len(first) == 5 and len(seen) == len(set(seen)) == 8
        assert set(seen) == {ticket.id for ticket in filed}


class TestWhoHoldsIt:
    """The board's « who holds it » control, for the two readers of a lane ticket."""

    async def test_for_its_owner_somebody_else_holds_it(
        self, async_session: AsyncSession, people: People, lane_ticket: WorkboardTicket
    ) -> None:
        mine = await _board_ids(async_session, people.owner, BoardFilters(assignee="me"))
        theirs = await _board_ids(async_session, people.owner, BoardFilters(assignee="peer"))
        assert lane_ticket.id not in mine and lane_ticket.id in theirs

    async def test_for_an_administrator_it_is_theirs_to_do(
        self, async_session: AsyncSession, people: People, lane_ticket: WorkboardTicket
    ) -> None:
        mine = await _board_ids(async_session, people.admin_a, BoardFilters(assignee="me"))
        theirs = await _board_ids(async_session, people.admin_a, BoardFilters(assignee="peer"))
        assert lane_ticket.id in mine and lane_ticket.id not in theirs

    async def test_an_administrator_who_files_one_holds_it_with_the_others(
        self, async_session: AsyncSession, people: People
    ) -> None:
        own = await _ticket(async_session, people.admin_a, feedback_lane=IDEAS)
        mine = await _board_ids(async_session, people.admin_a, BoardFilters(assignee="me"))
        theirs = await _board_ids(async_session, people.admin_a, BoardFilters(assignee="peer"))
        assert own.id in mine and own.id not in theirs

    async def test_nobody_holds_it_as_lia(
        self, async_session: AsyncSession, people: People, lane_ticket: WorkboardTicket
    ) -> None:
        for reader in (people.owner, people.admin_a):
            held = await _board_ids(async_session, reader, BoardFilters(assignee="lia"))
            assert lane_ticket.id not in held


class TestLanes:
    async def test_every_board_carries_the_two_built_in_lanes_after_its_own(
        self, async_session: AsyncSession, people: People
    ) -> None:
        categories = WorkboardCategoryService(async_session)
        home = await categories.create(people.owner, CategoryCreate(name="Home"))
        await async_session.commit()
        lanes = await categories.lanes(people.owner, BoardFilters())
        assert [(lane.category_id, lane.feedback_lane) for lane in lanes] == [
            (None, None),
            (home.id, None),
            (None, IDEAS),
            (None, BUGS),
        ]
        assert all(set(lane.counts_by_status) == set(STATUS_ORDER) for lane in lanes)

    async def test_a_board_with_no_category_carries_them_too(
        self, async_session: AsyncSession, people: People
    ) -> None:
        lanes = await WorkboardCategoryService(async_session).lanes(people.other, BoardFilters())
        assert [(lane.category_id, lane.feedback_lane) for lane in lanes] == [
            (None, None),
            (None, IDEAS),
            (None, BUGS),
        ]
        assert all(sum(lane.counts_by_status.values()) == 0 for lane in lanes)

    async def test_lane_counts_stay_exact_across_accounts(
        self, async_session: AsyncSession, people: People
    ) -> None:
        """Review focus: an administrator counts every account's tickets, by aggregate."""
        for author, lane, status in (
            (people.owner, BUGS, "todo"),
            (people.owner, BUGS, "in_progress"),
            (people.other, BUGS, "todo"),
            (people.other, IDEAS, "idea"),
            (people.admin_b, IDEAS, "todo"),
        ):
            await _ticket(async_session, author, feedback_lane=lane, status=status)
        await _ticket(async_session, people.owner, title="Private, unfiled")
        await _ticket(async_session, people.admin_a, title="The administrator's own, unfiled")

        lanes = {
            lane.feedback_lane: lane
            for lane in await WorkboardCategoryService(async_session).lanes(
                people.admin_a, BoardFilters()
            )
        }
        assert lanes[BUGS].counts_by_status["todo"] == 2
        assert lanes[BUGS].counts_by_status["in_progress"] == 1
        assert sum(lanes[BUGS].counts_by_status.values()) == 3
        assert sum(lanes[IDEAS].counts_by_status.values()) == 2
        # The unfiled lane counts what is filed NOWHERE: never a lane ticket,
        # never another account's private ticket.
        assert sum(lanes[None].counts_by_status.values()) == 1

    async def test_an_ordinary_reader_counts_their_own_lane_tickets_only(
        self, async_session: AsyncSession, people: People
    ) -> None:
        await _ticket(async_session, people.owner, feedback_lane=BUGS)
        await _ticket(async_session, people.other, feedback_lane=BUGS)
        await _ticket(async_session, people.other, feedback_lane=BUGS)
        lanes = {
            lane.feedback_lane: lane
            for lane in await WorkboardCategoryService(async_session).lanes(
                people.owner, BoardFilters()
            )
        }
        assert sum(lanes[BUGS].counts_by_status.values()) == 1
        assert sum(lanes[IDEAS].counts_by_status.values()) == 0

    async def test_the_lane_filter_keeps_the_lanes_asked_for(
        self, async_session: AsyncSession, people: People
    ) -> None:
        categories = WorkboardCategoryService(async_session)
        home = await categories.create(people.owner, CategoryCreate(name="Home"))
        await async_session.commit()
        bug = await _ticket(async_session, people.owner, feedback_lane=BUGS)
        idea = await _ticket(async_session, people.owner, feedback_lane=IDEAS)
        filed = await _ticket(async_session, people.owner, category_id=home.id)
        loose = await _ticket(async_session, people.owner, title="Unfiled")

        async def kept(**asked: Any) -> set[uuid.UUID]:
            return await _board_ids(async_session, people.owner, BoardFilters(**asked))

        assert await kept(feedback_lanes=(BUGS,)) == {bug.id}
        assert await kept(feedback_lanes=(BUGS, IDEAS)) == {bug.id, idea.id}
        # The three halves widen each other, like a category beside the unfiled lane.
        assert await kept(feedback_lanes=(IDEAS,), categories=(home.id,)) == {idea.id, filed.id}
        assert await kept(feedback_lanes=(BUGS,), uncategorized=True) == {bug.id, loose.id}
        # « Filed under nothing » is no lane at all: a lane ticket has no category either.
        assert await kept(uncategorized=True) == {loose.id}


class TestWhatStaysOutOfAnAdministratorsOwnAssistant:
    """Other accounts' tickets are on an administrator's board, and nowhere else of theirs."""

    async def test_their_portrait(
        self, async_session: AsyncSession, people: People, lane_ticket: WorkboardTicket
    ) -> None:
        own = await _ticket(async_session, people.admin_a, title="Renew the certificate")
        rows = await portrait_source._rows(async_session, people.admin_a.id)
        assert [row.id for row in rows] == [own.id]

    async def test_their_proactive_discussions(
        self, async_session: AsyncSession, people: People, lane_ticket: WorkboardTicket
    ) -> None:
        own = await _ticket(async_session, people.admin_a, title="Renew the certificate")
        statement = discussion_source._query(read_request(people.admin_a.id, SourceKey.WORKBOARD))
        read = {row.id for row in (await async_session.execute(statement)).all()}
        assert read == {own.id}

    async def test_their_heartbeat(self, async_session: AsyncSession, people: People) -> None:
        """A report stopped for days nudges its author, never an administrator."""
        stale = await _ticket(async_session, people.owner, feedback_lane=BUGS, status="validating")
        await async_session.execute(
            WorkboardTicket.__table__.update()
            .where(WorkboardTicket.id == stale.id)
            .values(status_changed_at=NOW - timedelta(days=30))
        )
        await async_session.commit()
        repository = WorkboardRepository(async_session)

        async def nudged(reader: User) -> set[uuid.UUID]:
            rows = await repository.list_nudge_worthy(
                reader.id,
                due_before=NOW + timedelta(days=1),
                waiting_since=NOW - timedelta(days=1),
                cooldown_before=NOW,
                limit=20,
            )
            return {row.id for row in rows}

        assert await nudged(people.admin_a) == set()
        assert await nudged(people.owner) == {stale.id}
        # The cooldown stamp answers to the same sight: an id from the board
        # of an administrator stamps nothing in their name.
        assert await repository.bump_nudged([stale.id], user_id=people.admin_a.id) == 0
        assert await repository.bump_nudged([stale.id], user_id=people.owner.id) == 1

    async def test_what_needs_them(self, async_session: AsyncSession, people: People) -> None:
        late = await _ticket(
            async_session, people.owner, feedback_lane=BUGS, due_at=NOW - timedelta(days=2)
        )
        repository = WorkboardRepository(async_session)
        assert await repository.count_needs_me(people.admin_a.id, NOW) == 0
        rows, total = await repository.needs_me(people.admin_a.id, NOW)
        assert (rows, total) == ([], 0)
        assert await read_needs(async_session, people.admin_a.id, NOW, limit=10) == []
        # Its author's board holds it, late: that is theirs to know.
        assert await repository.count_needs_me(people.owner.id, NOW) == 1
        assert [
            need.ticket_id
            for need in await read_needs(async_session, people.owner.id, NOW, limit=10)
        ] == [late.id]

    async def test_their_dashboard_card(
        self, async_session: AsyncSession, people: People, lane_ticket: WorkboardTicket
    ) -> None:
        own = await _ticket(async_session, people.admin_a, title="Renew the certificate")
        figures = await read_attention(
            WorkboardRepository(async_session), people.admin_a.id, NOW, limit=5
        )
        assert (figures.open_total, figures.held_by_me, figures.held_by_peers) == (1, 1, 0)
        shown = {ticket.id for tickets in figures.previews.values() for ticket in tickets}
        assert shown == {own.id}

    async def test_their_feed(
        self, async_session: AsyncSession, people: People, lane_ticket: WorkboardTicket
    ) -> None:
        statement = latest_news_stmt(people.admin_a.id, NOW - timedelta(days=1))
        assert (await async_session.execute(statement)).all() == []

    async def test_what_an_administrator_does_is_news_to_the_author(
        self, async_session: AsyncSession, people: People, lane_ticket: WorkboardTicket
    ) -> None:
        """The same source, read for the ticket's owner: it is theirs, and somebody else acted."""
        async_session.add(
            WorkboardTicketEvent(
                ticket_id=lane_ticket.id,
                actor_kind=ActorKind.ADMIN.value,
                actor_user_id=people.admin_a.id,
                kind=TicketEventKind.STATUS_CHANGED.value,
                payload={"from": "todo", "to": "in_progress"},
            )
        )
        await async_session.commit()
        since = NOW - timedelta(days=1)
        news = (await async_session.execute(latest_news_stmt(people.owner.id, since))).all()
        assert [(event.ticket_id, event.actor_kind) for event, _title, _name in news] == [
            (lane_ticket.id, ActorKind.ADMIN.value)
        ]
        assert (await async_session.execute(latest_news_stmt(people.admin_b.id, since))).all() == []

    async def test_their_radio(self, async_session: AsyncSession, people: People) -> None:
        closed = await _ticket(async_session, people.owner, feedback_lane=BUGS, status="done")
        since = NOW - timedelta(days=1)
        assert (
            await _ids(
                async_session,
                closed_since_stmt(people.admin_a.id, since).with_only_columns(WorkboardTicket.id),
            )
            == set()
        )
        assert await _ids(
            async_session,
            closed_since_stmt(people.owner.id, since).with_only_columns(WorkboardTicket.id),
        ) == {closed.id}

    async def test_the_count_of_what_they_have(
        self, async_session: AsyncSession, people: People, lane_ticket: WorkboardTicket
    ) -> None:
        async def count(reader: User) -> int:
            statement = (
                select(func.count())
                .select_from(WorkboardTicket)
                .where(personal_predicate(reader.id))
            )
            return int((await async_session.execute(statement)).scalar() or 0)

        assert await count(people.admin_a) == 0
        assert await count(people.owner) == 1


class TestItsAuthorsOwnSurfaces:
    """What a person files is still theirs: their surfaces keep it, and say who holds it."""

    async def test_their_portrait_says_the_administration_holds_it(
        self, async_session: AsyncSession, people: People, lane_ticket: WorkboardTicket
    ) -> None:
        rows = await portrait_source._rows(async_session, people.owner.id)
        assert [row.id for row in rows] == [lane_ticket.id]
        line = portrait_source._item(rows[0], portrait_lines())
        assert "held by the administration" in line and "delegated to LIA" not in line

    async def test_a_report_set_to_waiting_does_not_wait_on_its_author(
        self, async_session: AsyncSession, people: People
    ) -> None:
        """« Waiting » is the HOLDER's column, and the holder is the administration:
        the NULL that means « the owner holds it » is read after the kind."""
        waiting = await _ticket(async_session, people.owner, feedback_lane=BUGS, status="waiting")
        own = await _ticket(async_session, people.owner, title="Mine", status="waiting")
        needs = await read_needs(async_session, people.owner.id, NOW, limit=10)
        assert {need.ticket_id for need in needs} == {own.id}
        assert waiting.id not in {need.ticket_id for need in needs}


class TestAuthorNames:
    """A lane ticket names its author to an administrator (spec), and to nobody else."""

    async def test_an_administrator_reads_who_wrote_what_they_see(
        self, async_session: AsyncSession, people: People, lane_ticket: WorkboardTicket
    ) -> None:
        names = await names_for_administrator(
            async_session, people.admin_a.id, {people.owner.id, people.admin_b.id}
        )
        assert names == {people.owner.id: "Lane Owner", people.admin_b.id: "Admin Bo"}

    async def test_an_account_with_no_name_is_named_by_its_address(
        self, async_session: AsyncSession, people: People
    ) -> None:
        people.other.full_name = "  "
        await async_session.flush()
        names = await names_for_administrator(async_session, people.admin_a.id, {people.other.id})
        assert names == {people.other.id: people.other.email}

    async def test_nobody_else_is_told_a_name(
        self, async_session: AsyncSession, people: People
    ) -> None:
        asked = {people.owner.id, people.admin_a.id}
        assert await names_for_administrator(async_session, people.other.id, asked) == {}
        people.admin_a.is_superuser = False
        await async_session.flush()
        assert await names_for_administrator(async_session, people.admin_a.id, asked) == {}

    async def test_a_page_names_the_authors_an_administrator_reads(
        self, async_session: AsyncSession, people: People, lane_ticket: WorkboardTicket
    ) -> None:
        own = await _ticket(async_session, people.admin_a, feedback_lane=IDEAS)
        service = WorkboardService(async_session)
        rows, _total, _counts = await service.board(
            people.admin_a, BoardFilters(), limit=50, offset=0
        )
        assert {row.id for row in rows} == {lane_ticket.id, own.id}
        # Their own ticket needs no name: the reader knows who they are.
        assert await lane_authors(async_session, people.admin_a.id, rows) == {
            people.owner.id: "Lane Owner"
        }
        mine, _total, _counts = await service.board(
            people.owner, BoardFilters(), limit=50, offset=0
        )
        assert await lane_authors(async_session, people.owner.id, mine) == {}

    async def test_a_detail_names_who_acted_on_the_ticket_too(
        self, async_session: AsyncSession, people: People, lane_ticket: WorkboardTicket
    ) -> None:
        names = await lane_authors(
            async_session,
            people.admin_a.id,
            [lane_ticket],
            acted=[people.owner.id, people.admin_b.id, people.admin_a.id, None],
        )
        assert names == {people.owner.id: "Lane Owner", people.admin_b.id: "Admin Bo"}

    async def test_an_ordinary_ticket_names_nobody(
        self, async_session: AsyncSession, people: People
    ) -> None:
        """Who acted on a ticket the administration does not hold is no administrator's to read."""
        private = await _ticket(async_session, people.admin_a, title="Renew the certificate")
        names = await lane_authors(
            async_session, people.admin_a.id, [private], acted=[people.owner.id]
        )
        assert names == {}


class TestTheIndexOfTheAdministrationsArm:
    async def test_the_arm_is_read_from_its_partial_index(
        self, async_session: AsyncSession, people: People
    ) -> None:
        """The arm names no account: without its index it would scan the table on
        every board read. The planner must be ABLE to read it from the index —
        proven by forbidding the scan, on a table that holds mostly other tickets."""
        async_session.add_all(
            WorkboardTicket(
                owner_user_id=people.other.id,
                title=f"Ordinary {index}",
                status=TicketStatus.TODO.value,
                priority=TicketPriority.MEDIUM.value,
                assignee_kind=AssigneeKind.HUMAN.value,
                position=index,
                created_by=ActorKind.USER.value,
                status_changed_at=NOW,
                run_attempts=0,
                run_count=0,
                nudge_count=0,
            )
            for index in range(400)
        )
        await _ticket(async_session, people.owner, feedback_lane=BUGS)
        await async_session.execute(text("ANALYZE workboard_tickets"))
        await async_session.execute(text("SET LOCAL enable_seqscan = off"))
        statement = select(WorkboardTicket.id).where(held_by_administration(people.admin_a.id))
        sql = str(
            statement.compile(dialect=postgresql.dialect(), compile_kwargs={"literal_binds": True})
        )
        connection = await async_session.connection()
        plan = "\n".join(
            str(row[0]) for row in (await connection.exec_driver_sql(f"EXPLAIN {sql}")).all()
        )
        assert "ix_workboard_tickets_admin_held" in plan, plan
