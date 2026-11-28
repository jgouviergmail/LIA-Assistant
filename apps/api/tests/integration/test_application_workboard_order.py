"""The assistant orders tickets through the ticket's own confirmed write (lot 29c).

« Vient après » travels with a creation and with an update, on the same
confirmation as every other field. What only a real server can answer:

- **the card names a ticket by its TITLE, never by its id,** and a ticket renamed
  or deleted since the proposal makes it stale rather than silently confirmed
  under another name;
- **the order is written with the ticket,** so a ticket handed to LIA at birth is
  never claimable before it is told what it waits for;
- **what was confirmed is what is persisted,** proven from the links themselves,
  not from the absence of an error;
- **a read says the order,** to the assistant as to the screen: how many open
  tickets a page's tickets wait on, and the tickets around one ticket.
"""

from uuid import uuid4

import pytest
from sqlalchemy import delete, func, select, update

from src.core.config import settings
from src.core.exceptions import ResourceConflictError, ValidationError
from src.domains.agents.application.workboard_create import (
    execute_workboard_creation,
    prepare_workboard_creation,
)
from src.domains.agents.application.workboard_create_schemas import WorkboardCreateInput
from src.domains.agents.application.workboard_read import read_workboard_ui
from src.domains.agents.application.workboard_read_schemas import WorkboardUIQuery
from src.domains.agents.application.workboard_update import (
    execute_workboard_update,
    prepare_workboard_update,
)
from src.domains.agents.application.workboard_update_schemas import WorkboardUpdateInput
from src.domains.peers.models import PeerConnection, PeerConnectionStatus, canonical_pair
from src.domains.users.models import User
from src.domains.users.preference_cas import PreferenceWriteReceipt
from src.domains.workboard.constants import TicketEventKind, WorkboardError
from src.domains.workboard.link_queries import predecessor_ids
from src.domains.workboard.models import (
    WorkboardTicket,
    WorkboardTicketEvent,
    WorkboardTicketLink,
)
from src.domains.workboard.schemas import TicketCreate, TicketUpdate
from src.domains.workboard.service import WorkboardService

pytestmark = pytest.mark.integration


@pytest.fixture(autouse=True)
def _workboard_on(monkeypatch):
    monkeypatch.setattr(settings, "workboard_enabled", True)


async def _ticket(session, owner, title, **fields):
    ticket = await WorkboardService(session).create(owner, TicketCreate(title=title, **fields))
    await session.commit()
    return ticket.id


async def _rename(session, ticket_id, title):
    await session.execute(
        update(WorkboardTicket)
        .where(WorkboardTicket.id == ticket_id)
        .values(title=title)
        .execution_options(synchronize_session=False)
    )
    await session.commit()


def _lose_the_links(monkeypatch):
    """A source that writes the order's history and then loses its links."""
    from src.domains.workboard import service as service_module

    honest = service_module.write_order

    async def writes_then_loses(db, ticket, actor_id, after):
        events = await honest(db, ticket, actor_id, after)
        await db.execute(
            delete(WorkboardTicketLink).where(WorkboardTicketLink.successor_id == ticket.id)
        )
        return events

    monkeypatch.setattr(service_module, "write_order", writes_then_loses)


async def _held_for(session, owner, holder, title):
    """A ticket of ``owner`` that ``holder``, a connected account, holds."""
    lo, hi = canonical_pair(owner.id, holder.id)
    session.add(
        PeerConnection(
            user_a_id=lo,
            user_b_id=hi,
            requested_by_id=owner.id,
            status=PeerConnectionStatus.ACCEPTED.value,
        )
    )
    await session.flush()
    return await _ticket(session, owner, title, assignee_user_id=holder.id)


async def _link_kinds(session, ticket_id):
    rows = await session.scalars(
        select(WorkboardTicketEvent.kind).where(
            WorkboardTicketEvent.ticket_id == ticket_id,
            WorkboardTicketEvent.kind.in_(
                [TicketEventKind.LINK_ADDED.value, TicketEventKind.LINK_REMOVED.value]
            ),
        )
    )
    return sorted(rows.all())


class TestACreationCarriesItsOrder:
    async def test_the_card_names_the_tickets_and_the_order_is_written_with_the_ticket(
        self, async_session, test_user
    ):
        first = await _ticket(async_session, test_user, "Write the report")
        draft = await prepare_workboard_creation(
            async_session,
            test_user.id,
            WorkboardCreateInput(title="Send the report", assignee="lia", after=[first]),
        )
        # A proposal writes nothing: no ticket, no link.
        assert await async_session.scalar(select(func.count(WorkboardTicket.id))) == 1
        assert await async_session.scalar(select(func.count(WorkboardTicketLink.id))) == 0
        for side in (draft.before, draft.after):
            assert side["workboard_create"]["comes_after"] == ["Write the report"]

        receipt = PreferenceWriteReceipt()
        await execute_workboard_creation(async_session, test_user.id, draft, receipt)

        assert receipt.committed
        created = receipt.values["workboard_create"]["ticket_id"]
        assert str(draft.command_id) == created
        assert await predecessor_ids(async_session, draft.command_id) == [first]

    async def test_a_ticket_renamed_since_the_proposal_makes_it_stale(
        self, async_session, test_user
    ):
        first = await _ticket(async_session, test_user, "Write the report")
        draft = await prepare_workboard_creation(
            async_session,
            test_user.id,
            WorkboardCreateInput(title="Send the report", after=[first]),
        )
        await _rename(async_session, first, "Burn the report")

        receipt = PreferenceWriteReceipt()
        with pytest.raises(ResourceConflictError):
            await execute_workboard_creation(async_session, test_user.id, draft, receipt)
        await async_session.rollback()

        assert not receipt.committed
        assert await async_session.scalar(select(func.count(WorkboardTicket.id))) == 1

    async def test_a_ticket_deleted_since_the_proposal_refuses_the_creation(
        self, async_session, test_user
    ):
        first = await _ticket(async_session, test_user, "Write the report")
        draft = await prepare_workboard_creation(
            async_session,
            test_user.id,
            WorkboardCreateInput(title="Send the report", after=[first]),
        )
        await WorkboardService(async_session).delete(test_user, first)
        await async_session.commit()

        receipt = PreferenceWriteReceipt()
        with pytest.raises(ValidationError) as refused:
            await execute_workboard_creation(async_session, test_user.id, draft, receipt)
        await async_session.rollback()

        assert WorkboardError.LINK_UNKNOWN.value in str(refused.value.detail)
        assert await async_session.scalar(select(func.count(WorkboardTicket.id))) == 0

    async def test_a_ticket_of_another_board_is_refused_at_the_proposal(
        self, async_session, test_user
    ):
        stranger = User(id=uuid4(), email=f"order-stranger-{uuid4()}@example.test", is_active=True)
        async_session.add(stranger)
        await async_session.flush()
        theirs = await _ticket(async_session, stranger, "Somebody else's")

        with pytest.raises(ValidationError) as refused:
            await prepare_workboard_creation(
                async_session,
                test_user.id,
                WorkboardCreateInput(title="Mine", after=[theirs]),
            )

        assert WorkboardError.LINK_UNKNOWN.value in str(refused.value.detail)

    async def test_a_creation_that_names_no_ticket_says_an_empty_order(
        self, async_session, test_user
    ):
        draft = await prepare_workboard_creation(
            async_session, test_user.id, WorkboardCreateInput(title="Alone")
        )

        assert draft.before["workboard_create"]["comes_after"] == []

    async def test_a_persisted_order_other_than_the_confirmed_one_is_refused(
        self, async_session, test_user, monkeypatch
    ):
        """The effect is closed from the links, never from the absence of an error."""
        first = await _ticket(async_session, test_user, "Write the report")
        draft = await prepare_workboard_creation(
            async_session,
            test_user.id,
            WorkboardCreateInput(title="Send the report", after=[first]),
        )
        _lose_the_links(monkeypatch)

        receipt = PreferenceWriteReceipt()
        with pytest.raises(ValueError, match="order"):
            await execute_workboard_creation(async_session, test_user.id, draft, receipt)
        await async_session.rollback()

        assert not receipt.committed
        assert await async_session.scalar(select(func.count(WorkboardTicket.id))) == 1


class TestAnUpdateRewritesTheOrder:
    async def test_the_card_names_the_order_before_and_after_and_the_links_follow(
        self, async_session, test_user
    ):
        first = await _ticket(async_session, test_user, "Write the report")
        second = await _ticket(async_session, test_user, "Review the report")
        last = await _ticket(async_session, test_user, "Send the report", after=[first])

        draft = await prepare_workboard_update(
            async_session,
            test_user.id,
            WorkboardUpdateInput(ticket_id=last, after=[second]),
        )
        await async_session.commit()

        # A proposal writes nothing: the order is the one before it.
        assert await predecessor_ids(async_session, last) == [first]
        assert draft.before["workboard_update"]["comes_after"] == ["Write the report"]
        assert draft.after["workboard_update"]["comes_after"] == ["Review the report"]

        receipt = PreferenceWriteReceipt()
        await execute_workboard_update(async_session, test_user.id, draft, receipt)

        assert receipt.committed
        assert await predecessor_ids(async_session, last) == [second]
        assert await _link_kinds(async_session, last) == [
            TicketEventKind.LINK_ADDED.value,
            TicketEventKind.LINK_ADDED.value,
            TicketEventKind.LINK_REMOVED.value,
        ]

    async def test_an_empty_list_clears_the_order(self, async_session, test_user):
        first = await _ticket(async_session, test_user, "Write the report")
        last = await _ticket(async_session, test_user, "Send the report", after=[first])

        draft = await prepare_workboard_update(
            async_session, test_user.id, WorkboardUpdateInput(ticket_id=last, after=[])
        )
        assert draft.before["workboard_update"]["comes_after"] == ["Write the report"]
        assert draft.after["workboard_update"]["comes_after"] == []
        await execute_workboard_update(async_session, test_user.id, draft, PreferenceWriteReceipt())

        assert await predecessor_ids(async_session, last) == []

    async def test_an_order_already_in_place_is_no_change(self, async_session, test_user):
        first = await _ticket(async_session, test_user, "Write the report")
        last = await _ticket(async_session, test_user, "Send the report", after=[first])

        with pytest.raises(ValueError, match="actual source change"):
            await prepare_workboard_update(
                async_session, test_user.id, WorkboardUpdateInput(ticket_id=last, after=[first])
            )

    async def test_an_update_that_leaves_the_order_alone_says_nothing_of_it(
        self, async_session, test_user
    ):
        first = await _ticket(async_session, test_user, "Write the report")
        last = await _ticket(async_session, test_user, "Send the report", after=[first])

        draft = await prepare_workboard_update(
            async_session, test_user.id, WorkboardUpdateInput(ticket_id=last, priority="high")
        )

        assert draft.before["workboard_update"]["comes_after"] is None
        assert draft.after["workboard_update"]["comes_after"] is None

    async def test_a_ticket_renamed_since_the_proposal_makes_it_stale(
        self, async_session, test_user
    ):
        first = await _ticket(async_session, test_user, "Write the report")
        last = await _ticket(async_session, test_user, "Send the report")
        draft = await prepare_workboard_update(
            async_session, test_user.id, WorkboardUpdateInput(ticket_id=last, after=[first])
        )
        await async_session.commit()
        await _rename(async_session, first, "Burn the report")

        receipt = PreferenceWriteReceipt()
        with pytest.raises(ResourceConflictError):
            await execute_workboard_update(async_session, test_user.id, draft, receipt)
        await async_session.rollback()

        assert not receipt.committed
        assert await predecessor_ids(async_session, last) == []

    async def test_an_order_changed_since_the_proposal_makes_it_stale(
        self, async_session, test_user
    ):
        first = await _ticket(async_session, test_user, "Write the report")
        second = await _ticket(async_session, test_user, "Review the report")
        last = await _ticket(async_session, test_user, "Send the report")
        draft = await prepare_workboard_update(
            async_session, test_user.id, WorkboardUpdateInput(ticket_id=last, after=[first])
        )
        await async_session.commit()
        # The screen sets another order in the meantime.
        await WorkboardService(async_session).update(test_user, last, TicketUpdate(after=[second]))
        await async_session.commit()

        with pytest.raises(ResourceConflictError):
            await execute_workboard_update(
                async_session, test_user.id, draft, PreferenceWriteReceipt()
            )
        await async_session.rollback()

        assert await predecessor_ids(async_session, last) == [second]

    async def test_a_loop_is_refused_at_the_proposal(self, async_session, test_user):
        first = await _ticket(async_session, test_user, "Write the report")
        last = await _ticket(async_session, test_user, "Send the report", after=[first])

        with pytest.raises(ValidationError) as refused:
            await prepare_workboard_update(
                async_session, test_user.id, WorkboardUpdateInput(ticket_id=first, after=[last])
            )

        assert WorkboardError.LINK_CYCLE.value in str(refused.value.detail)

    @pytest.mark.parametrize("named", ["the owner's ticket", "no ticket at all"])
    async def test_a_holder_is_refused_the_same_way_whatever_it_names(
        self, async_session, test_user, monkeypatch, named
    ):
        """The order is the OWNER's. A holder who names a ticket learns nothing
        from the refusal: the same code for one of the owner's tickets and for
        an id that names nothing, so a board cannot be probed."""
        monkeypatch.setattr(settings, "peers_enabled", True)
        owner = User(id=uuid4(), email=f"order-owner-{uuid4()}@example.test", is_active=True)
        async_session.add(owner)
        await async_session.flush()
        other = await _ticket(async_session, owner, "The owner's other ticket")
        held = await _held_for(async_session, owner, test_user, "Held for the owner")
        target = other if named == "the owner's ticket" else uuid4()

        with pytest.raises(ValidationError) as refused:
            await prepare_workboard_update(
                async_session, test_user.id, WorkboardUpdateInput(ticket_id=held, after=[target])
            )

        assert WorkboardError.PEER_CANNOT_EDIT_FIELD.value in str(refused.value.detail)

    async def test_a_persisted_order_other_than_the_confirmed_one_is_refused(
        self, async_session, test_user, monkeypatch
    ):
        """The effect is closed from the links, never from the absence of an error."""
        first = await _ticket(async_session, test_user, "Write the report")
        last = await _ticket(async_session, test_user, "Send the report")
        draft = await prepare_workboard_update(
            async_session, test_user.id, WorkboardUpdateInput(ticket_id=last, after=[first])
        )
        await async_session.commit()
        _lose_the_links(monkeypatch)

        receipt = PreferenceWriteReceipt()
        with pytest.raises(ValueError, match="order"):
            await execute_workboard_update(async_session, test_user.id, draft, receipt)
        await async_session.rollback()

        assert not receipt.committed


class TestAReadSaysTheOrder:
    async def test_the_board_counts_the_open_tickets_each_ticket_waits_on(
        self, async_session, test_user
    ):
        first = await _ticket(async_session, test_user, "Write the report", status="todo")
        done = await _ticket(async_session, test_user, "Gather the figures", status="done")
        last = await _ticket(
            async_session, test_user, "Send the report", status="todo", after=[first, done]
        )

        board = await read_workboard_ui(
            async_session, test_user.id, WorkboardUIQuery(section="board")
        )

        # Exact, and over OPEN tickets only: the closed one holds nothing back.
        assert board.waiting_on == {last: 1}

    async def test_a_ticket_says_what_it_comes_after_and_what_comes_after_it(
        self, async_session, test_user
    ):
        first = await _ticket(async_session, test_user, "Write the report")
        middle = await _ticket(async_session, test_user, "Review the report", after=[first])
        last = await _ticket(async_session, test_user, "Send the report", after=[middle])

        detail = await read_workboard_ui(
            async_session, test_user.id, WorkboardUIQuery(section="ticket", ticket_id=middle)
        )

        assert detail.links is not None
        assert [(row.id, row.title) for row in detail.links.after] == [(first, "Write the report")]
        assert [(row.id, row.title) for row in detail.links.then] == [(last, "Send the report")]
        assert detail.links.after_hidden == 0 and detail.links.then_hidden == 0
        assert detail.links.max_after == settings.workboard_max_predecessors_per_ticket

    async def test_other_sections_carry_no_order(self, async_session, test_user):
        first = await _ticket(async_session, test_user, "Write the report")

        comments = await read_workboard_ui(
            async_session, test_user.id, WorkboardUIQuery(section="comments", ticket_id=first)
        )

        assert comments.links is None and comments.waiting_on == {}
