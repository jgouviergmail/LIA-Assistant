"""« This ticket comes after that one », against a real server (lot 29a).

What only PostgreSQL can answer about an order between two tickets:

- **the sweep waits, and so does the claim.** A ticket that comes after an open one
  is never offered, and the claiming statement re-checks it, so a ticket reopened
  between the scan and the write still holds the next one back.
- **a link is an order on ONE board, and never a loop.** The loop check walks the
  links with a recursive query; two writers who would each close half of a loop
  are serialised by the owner's row, so exactly one of them wins.
- **a deleted ticket takes its links, and says so.** Both foreign keys cascade:
  deleting a parent whose two sub-tickets were linked must not trip the table's
  check, and the ticket that waited records why it no longer does.
- **the handoff stays on the holder's side of the board.** A run executes on its
  holder's account; what a ticket it comes after delivered reaches the brief only
  when the holder can see that ticket.
"""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

import pytest
import pytest_asyncio
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from src.core.config import settings
from src.core.exceptions import ValidationError
from src.domains.users.models import User
from src.domains.workboard import link_service
from src.domains.workboard.constants import (
    AssigneeKind,
    TicketEventKind,
    TicketPriority,
    TicketStatus,
    WorkboardError,
)
from src.domains.workboard.link_queries import (
    LinkView,
    open_predecessor_counts,
    read_handoff,
    read_links,
)
from src.domains.workboard.models import (
    WorkboardComment,
    WorkboardTicket,
    WorkboardTicketEvent,
    WorkboardTicketLink,
)
from src.domains.workboard.repository import WorkboardRepository
from src.domains.workboard.schemas import TicketCreate, TicketUpdate
from src.domains.workboard.service import WorkboardService

pytestmark = pytest.mark.integration

NOW = datetime(2026, 11, 16, 9, 0, tzinfo=UTC)


def _ticket(owner_id: UUID, title: str, **overrides: Any) -> WorkboardTicket:
    """A ticket LIA may run, unless an override says otherwise."""
    values: dict[str, Any] = {
        "owner_user_id": owner_id,
        "title": title,
        "status": TicketStatus.TODO.value,
        "priority": TicketPriority.MEDIUM.value,
        "assignee_kind": AssigneeKind.LIA.value,
        "assignee_user_id": None,
        "position": 0,
        "created_by": "user",
        "status_changed_at": NOW,
        "run_attempts": 0,
        "run_count": 0,
        "nudge_count": 0,
    }
    values.update(overrides)
    return WorkboardTicket(**values)


def _user(email: str) -> User:
    return User(
        email=email,
        hashed_password="x",
        is_active=True,
        is_verified=True,
        is_superuser=False,
        full_name=email.split("@")[0],
    )


@pytest_asyncio.fixture
async def owner(async_session: AsyncSession) -> User:
    user = _user("wb_links_owner@test.local")
    async_session.add(user)
    await async_session.commit()
    return user


@pytest_asyncio.fixture
async def stranger(async_session: AsyncSession) -> User:
    user = _user("wb_links_stranger@test.local")
    async_session.add(user)
    await async_session.commit()
    return user


async def _order(
    session: AsyncSession, actor: User, ticket_id: UUID, after: list[UUID]
) -> LinkView:
    """Say what a ticket comes after, through the ticket's own write — the one door."""
    await WorkboardService(session).update(actor, ticket_id, TicketUpdate(after=after))
    return await read_links(session, ticket_id, actor.id)


async def _add(session: AsyncSession, *tickets: WorkboardTicket) -> None:
    session.add_all(tickets)
    await session.commit()


async def _offered_ids(session: AsyncSession) -> set[UUID]:
    """Every ticket the sweep could offer now (the scan, without its one-row limit)."""
    repository = WorkboardRepository(session)
    stmt = repository.claimable_stmt(NOW, max_runs=10, max_attempts=3).limit(None)
    return {row.id for row in (await session.execute(stmt)).scalars().all()}


async def _events(session: AsyncSession, ticket_id: UUID) -> list[WorkboardTicketEvent]:
    return list(
        (
            await session.scalars(
                select(WorkboardTicketEvent)
                .where(WorkboardTicketEvent.ticket_id == ticket_id)
                .order_by(WorkboardTicketEvent.created_at, WorkboardTicketEvent.id)
            )
        ).all()
    )


def _written(events: list[WorkboardTicketEvent]) -> set[tuple[str, tuple[tuple[str, object], ...]]]:
    """Events as (kind, payload items): one call may write several in one instant."""
    return {(event.kind, tuple(sorted((event.payload or {}).items()))) for event in events}


class TestTheSweepWaitsForEveryTicketBefore:
    async def test_a_ticket_is_offered_only_once_every_ticket_before_it_is_done(
        self, async_session: AsyncSession, owner: User
    ) -> None:
        first = _ticket(owner.id, "Book the venue")
        second = _ticket(owner.id, "Send the invitations")
        await _add(async_session, first, second)
        await _order(async_session, owner, second.id, [first.id])
        await async_session.commit()

        assert await _offered_ids(async_session) == {first.id}

        first.status = TicketStatus.DONE.value
        await async_session.commit()
        assert await _offered_ids(async_session) == {second.id}

    async def test_the_claim_rechecks_the_tickets_before(
        self, async_session: AsyncSession, owner: User
    ) -> None:
        # Offered while the ticket before it was done, then that one reopened
        # before the claim's write: the write must find nothing to take.
        first = _ticket(owner.id, "Book the venue", status=TicketStatus.DONE.value)
        second = _ticket(owner.id, "Send the invitations")
        await _add(async_session, first, second)
        await _order(async_session, owner, second.id, [first.id])
        await async_session.commit()
        assert second.id in await _offered_ids(async_session)

        first.status = TicketStatus.TODO.value
        await async_session.commit()
        claimed = await WorkboardRepository(async_session).claim_ticket(
            second, run_id="r-late", now=NOW
        )
        assert claimed is None

    async def test_a_ticket_held_by_a_person_holds_the_next_one_until_it_is_done(
        self, async_session: AsyncSession, owner: User
    ) -> None:
        mine = _ticket(owner.id, "Call the caterer", assignee_kind=AssigneeKind.HUMAN.value)
        lias = _ticket(owner.id, "Write the menu card")
        await _add(async_session, mine, lias)
        await _order(async_session, owner, lias.id, [mine.id])
        await async_session.commit()

        # « To validate » is not done: the next ticket would build on a result
        # the person has not accepted yet.
        for status in (TicketStatus.IN_PROGRESS, TicketStatus.VALIDATING):
            mine.status = status.value
            await async_session.commit()
            assert lias.id not in await _offered_ids(async_session), status

        mine.status = TicketStatus.DONE.value
        await async_session.commit()
        assert lias.id in await _offered_ids(async_session)


class TestALinkIsAnOrderOnOneBoard:
    async def test_the_owner_sets_the_order_and_the_history_says_so(
        self, async_session: AsyncSession, owner: User
    ) -> None:
        a = _ticket(owner.id, "A")
        b = _ticket(owner.id, "B")
        c = _ticket(owner.id, "C")
        await _add(async_session, a, b, c)

        links = await _order(async_session, owner, c.id, [a.id, b.id, a.id])
        await async_session.commit()
        assert {ticket.id for ticket in links.after} == {a.id, b.id}

        links = await _order(async_session, owner, c.id, [b.id])
        await async_session.commit()
        assert [ticket.id for ticket in links.after] == [b.id]

        assert _written(await _events(async_session, c.id)) == {
            (TicketEventKind.LINK_ADDED.value, (("predecessor_id", str(a.id)),)),
            (TicketEventKind.LINK_ADDED.value, (("predecessor_id", str(b.id)),)),
            (
                TicketEventKind.LINK_REMOVED.value,
                (("predecessor_id", str(a.id)), ("reason", "removed")),
            ),
        }
        # Saying the same list again writes nothing.
        await _order(async_session, owner, c.id, [b.id])
        await async_session.commit()
        assert len(await _events(async_session, c.id)) == 3

    @pytest.mark.parametrize("shape", ["self", "direct", "transitive"])
    async def test_a_loop_is_refused(
        self, async_session: AsyncSession, owner: User, shape: str
    ) -> None:
        a = _ticket(owner.id, "A")
        b = _ticket(owner.id, "B")
        c = _ticket(owner.id, "C")
        await _add(async_session, a, b, c)
        await _order(async_session, owner, b.id, [a.id])
        await _order(async_session, owner, c.id, [b.id])
        await async_session.commit()

        target, after = {
            "self": (a.id, [a.id]),
            "direct": (a.id, [b.id]),
            "transitive": (a.id, [c.id]),
        }[shape]
        with pytest.raises(ValidationError) as excinfo:
            await _order(async_session, owner, target, after)
        assert WorkboardError.LINK_CYCLE.value in str(excinfo.value.detail)

    async def test_a_ticket_of_another_board_is_unknown(
        self, async_session: AsyncSession, owner: User, stranger: User
    ) -> None:
        mine = _ticket(owner.id, "Mine")
        theirs = _ticket(stranger.id, "Theirs")
        await _add(async_session, mine, theirs)
        with pytest.raises(ValidationError) as excinfo:
            await _order(async_session, owner, mine.id, [theirs.id])
        assert WorkboardError.LINK_UNKNOWN.value in str(excinfo.value.detail)
        with pytest.raises(ValidationError):
            await _order(async_session, owner, mine.id, [uuid4()])

    async def test_how_many_tickets_one_comes_after_is_bounded(
        self, async_session: AsyncSession, owner: User
    ) -> None:
        cap = settings.workboard_max_predecessors_per_ticket
        target = _ticket(owner.id, "Target")
        before = [_ticket(owner.id, f"Before {index}") for index in range(cap + 1)]
        await _add(async_session, target, *before)
        await _order(async_session, owner, target.id, [ticket.id for ticket in before[:cap]])
        with pytest.raises(ValidationError) as excinfo:
            await _order(async_session, owner, target.id, [ticket.id for ticket in before])
        assert WorkboardError.TOO_MANY_PREDECESSORS.value in str(excinfo.value.detail)

    async def test_a_peer_holding_the_ticket_cannot_order_it(
        self, async_session: AsyncSession, owner: User, stranger: User
    ) -> None:
        held = _ticket(owner.id, "Held by a peer", assignee_user_id=stranger.id)
        other = _ticket(owner.id, "Another ticket")
        await _add(async_session, held, other)
        with pytest.raises(ValidationError) as excinfo:
            await _order(async_session, stranger, held.id, [other.id])
        assert WorkboardError.PEER_CANNOT_EDIT_FIELD.value in str(excinfo.value.detail)


class TestATicketIsBornInItsOrder:
    """The order is part of the ticket's own creation: a ticket handed to LIA at
    birth must never be claimable before it is told what it waits for — set by a
    second request, the sweep could take it in between."""

    async def test_a_ticket_created_after_another_is_held_back_at_once(
        self, async_session: AsyncSession, owner: User
    ) -> None:
        first = _ticket(owner.id, "Book the venue")
        await _add(async_session, first)

        created = await WorkboardService(async_session).create(
            owner, TicketCreate(title="Send the invitations", assignee="lia", after=[first.id])
        )
        await async_session.commit()

        assert created.id not in await _offered_ids(async_session)
        links = await read_links(async_session, created.id, owner.id)
        assert [ticket.id for ticket in links.after] == [first.id]
        assert [event.kind for event in await _events(async_session, created.id)] == [
            TicketEventKind.CREATED.value,
            TicketEventKind.LINK_ADDED.value,
        ]

    async def test_a_creation_naming_a_ticket_of_another_board_creates_nothing(
        self, async_session: AsyncSession, owner: User, stranger: User
    ) -> None:
        theirs = _ticket(stranger.id, "Theirs")
        await _add(async_session, theirs)
        # Read before the refusal: the rollback expires what the session loaded.
        owner_id, theirs_id = owner.id, theirs.id

        with pytest.raises(ValidationError) as excinfo:
            await WorkboardService(async_session).create(
                owner, TicketCreate(title="Mine", after=[theirs_id])
            )
        await async_session.rollback()

        assert WorkboardError.LINK_UNKNOWN.value in str(excinfo.value.detail)
        owned = await async_session.scalar(
            select(func.count())
            .select_from(WorkboardTicket)
            .where(WorkboardTicket.owner_user_id == owner_id)
        )
        assert owned == 0

    async def test_the_order_is_refused_before_anything_is_written(
        self, async_session: AsyncSession, owner: User, stranger: User
    ) -> None:
        """What the assistant's confirmation card is built from: a creation that
        would be refused must be refused when it is PROPOSED, never at the click."""
        mine = _ticket(owner.id, "Mine")
        theirs = _ticket(stranger.id, "Theirs")
        await _add(async_session, mine, theirs)
        service = WorkboardService(async_session)

        with pytest.raises(ValidationError) as excinfo:
            await service.validate_creation(owner, TicketCreate(title="T", after=[theirs.id]))
        assert WorkboardError.LINK_UNKNOWN.value in str(excinfo.value.detail)

        normalized, _kind, _holder = await service.validate_creation(
            owner, TicketCreate(title="T", after=[mine.id, mine.id])
        )
        assert normalized.after == [mine.id], "a ticket named twice is named once"

    async def test_a_creation_past_the_bound_is_refused(
        self, async_session: AsyncSession, owner: User
    ) -> None:
        cap = settings.workboard_max_predecessors_per_ticket
        before = [_ticket(owner.id, f"Before {index}") for index in range(cap + 1)]
        await _add(async_session, *before)

        with pytest.raises(ValidationError) as excinfo:
            await WorkboardService(async_session).create(
                owner, TicketCreate(title="Target", after=[ticket.id for ticket in before])
            )
        assert WorkboardError.TOO_MANY_PREDECESSORS.value in str(excinfo.value.detail)

    async def test_an_update_that_does_not_mention_the_order_leaves_it(
        self, async_session: AsyncSession, owner: User
    ) -> None:
        first = _ticket(owner.id, "First")
        second = _ticket(owner.id, "Second")
        await _add(async_session, first, second)
        await _order(async_session, owner, second.id, [first.id])
        await async_session.commit()

        await WorkboardService(async_session).update(
            owner, second.id, TicketUpdate(priority=TicketPriority.HIGH.value)
        )
        await async_session.commit()

        links = await read_links(async_session, second.id, owner.id)
        assert [ticket.id for ticket in links.after] == [first.id]

    async def test_an_empty_list_clears_the_order(
        self, async_session: AsyncSession, owner: User
    ) -> None:
        first = _ticket(owner.id, "First")
        second = _ticket(owner.id, "Second")
        await _add(async_session, first, second)
        await _order(async_session, owner, second.id, [first.id])
        await async_session.commit()

        links = await _order(async_session, owner, second.id, [])
        await async_session.commit()

        assert links.after == []
        assert second.id in await _offered_ids(async_session)


class TestADeletedTicketTakesItsLinks:
    async def test_the_next_ticket_goes_and_its_history_says_why(
        self, async_session: AsyncSession, owner: User
    ) -> None:
        first = _ticket(owner.id, "Book the venue")
        second = _ticket(owner.id, "Send the invitations")
        await _add(async_session, first, second)
        await _order(async_session, owner, second.id, [first.id])
        await async_session.commit()

        await WorkboardService(async_session).delete(owner, first.id)
        await async_session.commit()

        assert await _offered_ids(async_session) == {second.id}
        last = (await _events(async_session, second.id))[-1]
        assert last.kind == TicketEventKind.LINK_REMOVED.value
        assert last.payload == {"predecessor_id": str(first.id), "reason": "deleted"}

    async def test_deleting_a_parent_whose_sub_tickets_were_linked_passes_the_check(
        self, async_session: AsyncSession, owner: User
    ) -> None:
        # Both foreign keys cascade on the SAME link row: the self-link check
        # must never see an intermediate state (measured, not assumed).
        parent = _ticket(owner.id, "Plan the party")
        await _add(async_session, parent)
        one = _ticket(owner.id, "One", parent_id=parent.id)
        two = _ticket(owner.id, "Two", parent_id=parent.id)
        await _add(async_session, one, two)
        await _order(async_session, owner, two.id, [one.id])
        await async_session.commit()

        removed = await WorkboardService(async_session).delete(owner, parent.id)
        await async_session.commit()

        assert removed == 3
        remaining = await async_session.scalar(
            select(func.count()).select_from(WorkboardTicketLink)
        )
        assert remaining == 0


class TestAConfirmationNamesAnOrder:
    """`order_titles`: what a card says of an order, before the write validates it."""

    async def test_the_titles_come_in_the_order_asked_once_each(
        self, async_session: AsyncSession, owner: User
    ) -> None:
        first, second = _ticket(owner.id, "First"), _ticket(owner.id, "Second")
        await _add(async_session, first, second)

        titles = await link_service.order_titles(
            async_session, owner.id, [second.id, first.id, second.id]
        )

        assert titles == ["Second", "First"]
        assert await link_service.order_titles(async_session, owner.id, []) == []

    async def test_a_ticket_of_another_board_is_never_named(
        self, async_session: AsyncSession, owner: User, stranger: User
    ) -> None:
        mine, theirs = _ticket(owner.id, "Mine"), _ticket(stranger.id, "Theirs")
        await _add(async_session, mine, theirs)

        with pytest.raises(ValidationError) as excinfo:
            await link_service.order_titles(async_session, owner.id, [mine.id, theirs.id])

        assert WorkboardError.LINK_UNKNOWN.value in str(excinfo.value.detail)

    async def test_a_ticket_that_is_gone_is_refused_rather_than_left_out(
        self, async_session: AsyncSession, owner: User
    ) -> None:
        mine = _ticket(owner.id, "Mine")
        await _add(async_session, mine)

        with pytest.raises(ValidationError) as excinfo:
            await link_service.order_titles(async_session, owner.id, [mine.id, uuid4()])

        assert WorkboardError.LINK_UNKNOWN.value in str(excinfo.value.detail)


class TestWhatTheBoardIsTold:
    async def test_each_ticket_counts_the_open_tickets_before_it_exactly(
        self, async_session: AsyncSession, owner: User
    ) -> None:
        done = _ticket(owner.id, "Done", status=TicketStatus.DONE.value)
        open_one = _ticket(owner.id, "Open one")
        open_two = _ticket(owner.id, "Open two", status=TicketStatus.WAITING.value)
        waiting = _ticket(owner.id, "Waiting")
        free = _ticket(owner.id, "Free")
        await _add(async_session, done, open_one, open_two, waiting, free)
        await _order(async_session, owner, waiting.id, [done.id, open_one.id, open_two.id])
        await async_session.commit()

        counts = await open_predecessor_counts(async_session, [waiting.id, free.id, done.id])
        assert counts == {waiting.id: 2}

    async def test_a_peer_reads_the_tickets_it_can_see_and_how_many_it_cannot(
        self, async_session: AsyncSession, owner: User, stranger: User
    ) -> None:
        held = _ticket(owner.id, "Held by a peer", assignee_user_id=stranger.id)
        seen = _ticket(owner.id, "Also held by the peer", assignee_user_id=stranger.id)
        unseen = _ticket(owner.id, "The owner's own")
        await _add(async_session, held, seen, unseen)
        await _order(async_session, owner, held.id, [seen.id, unseen.id])
        await async_session.commit()

        as_owner = await read_links(async_session, held.id, owner.id)
        as_peer = await read_links(async_session, held.id, stranger.id)
        assert {ticket.id for ticket in as_owner.after} == {seen.id, unseen.id}
        assert as_owner.after_hidden == 0
        assert [ticket.id for ticket in as_peer.after] == [seen.id]
        assert as_peer.after_hidden == 1
        # And from the other side: the ticket it unblocks, seen from `seen`.
        from_seen = await read_links(async_session, seen.id, stranger.id)
        assert [ticket.id for ticket in from_seen.then] == [held.id]

    async def test_a_ticket_many_follow_lists_the_first_and_counts_the_rest_exactly(
        self,
        async_session: AsyncSession,
        owner: User,
        stranger: User,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """Nothing bounds how many tickets come AFTER one: the list a reader gets
        is bounded, and what it leaves out is counted — apart from what the
        reader may not see, which is counted as such (ADR-185)."""
        from src.domains.workboard import link_queries

        monkeypatch.setattr(link_queries, "WORKBOARD_SUCCESSORS_SHOWN_MAX", 2)
        hub = _ticket(owner.id, "Hub", assignee_user_id=stranger.id)
        followers = [
            _ticket(
                owner.id,
                f"Follower {index}",
                assignee_user_id=stranger.id if index < 3 else None,
                created_at=NOW + timedelta(minutes=index),
            )
            for index in range(5)
        ]
        await _add(async_session, hub, *followers)
        for follower in followers:
            await _order(async_session, owner, follower.id, [hub.id])
        await async_session.commit()

        as_owner = await read_links(async_session, hub.id, owner.id)
        as_peer = await read_links(async_session, hub.id, stranger.id)

        # The oldest first, as many as the list holds; the rest counted.
        assert [ticket.title for ticket in as_owner.then] == ["Follower 0", "Follower 1"]
        assert (as_owner.then_more, as_owner.then_hidden) == (3, 0)
        # The peer sees three of them: two listed, one more; two out of sight.
        assert [ticket.title for ticket in as_peer.then] == ["Follower 0", "Follower 1"]
        assert (as_peer.then_more, as_peer.then_hidden) == (1, 2)
        # A ticket followed by fewer than the list holds is listed whole.
        monkeypatch.setattr(link_queries, "WORKBOARD_SUCCESSORS_SHOWN_MAX", 10)
        whole = await read_links(async_session, hub.id, owner.id)
        assert len(whole.then) == 5 and whole.then_more == 0


class TestTheHandoffStaysOnTheHoldersSide:
    async def test_the_latest_result_lia_filed_on_each_ticket_reaches_the_next(
        self, async_session: AsyncSession, owner: User
    ) -> None:
        first = _ticket(
            owner.id, "Book the venue", status=TicketStatus.DONE.value, status_changed_at=NOW
        )
        by_hand = _ticket(
            owner.id,
            "Pick a date",
            status=TicketStatus.DONE.value,
            status_changed_at=NOW + timedelta(minutes=5),
            assignee_kind=AssigneeKind.HUMAN.value,
        )
        second = _ticket(owner.id, "Send the invitations")
        await _add(async_session, first, by_hand, second)
        async_session.add_all(
            [
                WorkboardComment(ticket_id=first.id, author_kind="lia", body="Looking."),
                WorkboardComment(ticket_id=first.id, author_kind="user", body="Thanks!"),
            ]
        )
        await async_session.commit()
        async_session.add(
            WorkboardComment(
                ticket_id=first.id, author_kind="lia", body="Booked: Salle Rameau, 12 seats."
            )
        )
        await async_session.commit()
        await _order(async_session, owner, second.id, [by_hand.id, first.id])
        await async_session.commit()

        handoff = await read_handoff(async_session, second.id, owner.id)
        assert handoff == [
            ("Book the venue", "Booked: Salle Rameau, 12 seats."),
            ("Pick a date", None),
        ]

    async def test_a_peer_run_never_reads_the_owners_other_tickets(
        self, async_session: AsyncSession, owner: User, stranger: User
    ) -> None:
        private = _ticket(owner.id, "Negotiate the price", status=TicketStatus.DONE.value)
        held = _ticket(owner.id, "Confirm the booking", assignee_user_id=stranger.id)
        await _add(async_session, private, held)
        async_session.add(
            WorkboardComment(ticket_id=private.id, author_kind="lia", body="Budget: 2 400 EUR.")
        )
        await async_session.commit()
        await _order(async_session, owner, held.id, [private.id])
        await async_session.commit()

        assert await read_handoff(async_session, held.id, stranger.id) == []
        assert await read_handoff(async_session, held.id, owner.id) == [
            ("Negotiate the price", "Budget: 2 400 EUR.")
        ]

    async def test_a_ticket_reopened_since_hands_nothing_over(
        self, async_session: AsyncSession, owner: User
    ) -> None:
        """Reopened between the claim and the brief, a ticket before has no accepted
        result: the run is told only what was completed, as its brief says."""
        reopened = _ticket(owner.id, "Draft the budget", status=TicketStatus.TODO.value)
        done = _ticket(
            owner.id, "Book the venue", status=TicketStatus.DONE.value, status_changed_at=NOW
        )
        following = _ticket(owner.id, "Send the invitations")
        await _add(async_session, reopened, done, following)
        async_session.add(
            WorkboardComment(ticket_id=reopened.id, author_kind="lia", body="Budget: 2 400 EUR.")
        )
        await async_session.commit()
        await _order(async_session, owner, following.id, [reopened.id, done.id])
        await async_session.commit()

        assert await read_handoff(async_session, following.id, owner.id) == [
            ("Book the venue", None)
        ]


# --------------------------------------------------------------------------
# Two writers, one loop. REAL connections: the savepoint-isolated session keeps
# everything in one transaction, where neither side could see the other.
# --------------------------------------------------------------------------


@pytest_asyncio.fixture
async def racing_sessions(async_engine: Any, test_database_url: str) -> Any:
    """A sessionmaker whose writes really commit, and the account it cleans up."""
    engine = create_async_engine(test_database_url, echo=False)
    maker = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    marker = f"wb_links_race_{uuid4().hex}@test.local"
    yield maker, marker
    async with maker() as session:
        await session.execute(delete(User).where(User.email == marker))
        await session.commit()
    await engine.dispose()


async def _link_after_a_pause(
    maker: Any, owner_id: UUID, ticket_id: UUID, after: UUID, pause: float
) -> str:
    async with maker() as session, session.begin():
        owner = await session.get(User, owner_id)
        assert owner is not None
        try:
            await _order(session, owner, ticket_id, [after])
        except ValidationError as error:
            return str(error.detail)
        await asyncio.sleep(pause)
        return "linked"


class TestTwoWritersCannotCloseALoop:
    async def test_exactly_one_of_two_crossing_links_lands(self, racing_sessions: Any) -> None:
        maker, email = racing_sessions
        async with maker() as session:
            owner = _user(email)
            session.add(owner)
            await session.commit()
            a = _ticket(owner.id, "A")
            b = _ticket(owner.id, "B")
            session.add_all([a, b])
            await session.commit()
            owner_id, a_id, b_id = owner.id, a.id, b.id

        first, second = await asyncio.gather(
            _link_after_a_pause(maker, owner_id, b_id, a_id, pause=0.4),
            _link_after_a_pause(maker, owner_id, a_id, b_id, pause=0.0),
        )

        outcomes = [first, second]
        assert outcomes.count("linked") == 1, outcomes
        assert any(WorkboardError.LINK_CYCLE.value in outcome for outcome in outcomes), outcomes
        async with maker() as session:
            links = await session.scalar(
                select(func.count())
                .select_from(WorkboardTicketLink)
                .where(WorkboardTicketLink.successor_id.in_([a_id, b_id]))
            )
            assert links == 1

    async def test_two_writers_past_their_check_still_end_with_one_clean_refusal(
        self, racing_sessions: Any, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Each writer holds a DIFFERENT ticket, so the tickets' row locks
        serialise nothing: were both to read « no loop » before either wrote,
        their locks would cross and the database would kill one of them — an
        error for a person who only asked for an order. The board's fence locks
        the owner's account row first, so the second WAITS for the first, then is
        refused by the rule. The check is slowed to make the window certain."""
        maker, email = racing_sessions
        async with maker() as session:
            owner = _user(email)
            session.add(owner)
            await session.commit()
            a = _ticket(owner.id, "A")
            b = _ticket(owner.id, "B")
            session.add_all([a, b])
            await session.commit()
            owner_id, a_id, b_id = owner.id, a.id, b.id

        real = link_service.closes_a_loop

        async def checked_then_slow(db: AsyncSession, ticket_id: UUID, before: Any) -> bool:
            answer = await real(db, ticket_id, before)
            await asyncio.sleep(0.5)
            return answer

        monkeypatch.setattr(link_service, "closes_a_loop", checked_then_slow)

        outcomes = await asyncio.gather(
            _link_after_a_pause(maker, owner_id, b_id, a_id, pause=0.0),
            _link_after_a_pause(maker, owner_id, a_id, b_id, pause=0.0),
        )

        assert outcomes.count("linked") == 1, outcomes
        assert any(WorkboardError.LINK_CYCLE.value in outcome for outcome in outcomes), outcomes
