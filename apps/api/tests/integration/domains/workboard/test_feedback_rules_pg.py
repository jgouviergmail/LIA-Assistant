"""The built-in lanes' rules, written by the real service on a real server (ADR-276, 2026-12-23).

« A ticket of a built-in lane has no category and is held by the administration »
is no constraint of the database: the service holds it at every write, so every
door that writes a ticket is driven here against PostgreSQL — the creation, the
update, the drag-and-drop — and the row is read back from the TABLE.

What a stubbed repository cannot show, and is checked here:

- entering a lane, leaving it and being created in it each leave ONE history
  entry saying who held the ticket before and after;
- a run of LIA in flight when the ticket enters a lane cannot settle afterwards:
  its ``hand_back`` would write « held by a person » on a lane ticket;
- only the owner files a ticket, in a lane as under a category.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.exceptions import BaseAPIException
from src.domains.peers.models import PeerConnection, PeerConnectionStatus, canonical_pair
from src.domains.users.models import User
from src.domains.workboard.category_service import WorkboardCategoryService
from src.domains.workboard.constants import (
    AssigneeKind,
    FeedbackLane,
    RunOutcome,
    TicketEventKind,
    TicketStatus,
    WorkboardError,
)
from src.domains.workboard.models import WorkboardTicket, WorkboardTicketEvent
from src.domains.workboard.repository import WorkboardRepository
from src.domains.workboard.schemas import CategoryCreate, TicketCreate, TicketUpdate
from src.domains.workboard.service import WorkboardService

pytestmark = pytest.mark.integration

ADMIN = AssigneeKind.ADMIN.value
HUMAN = AssigneeKind.HUMAN.value
LIA = AssigneeKind.LIA.value
BUGS = FeedbackLane.BUGS.value
IDEAS = FeedbackLane.IDEAS.value


def _user(name: str) -> User:
    return User(
        email=f"wb_rules_{uuid.uuid4().hex[:8]}@test.local",
        hashed_password="x",
        is_active=True,
        is_verified=True,
        is_superuser=False,
        full_name=name,
    )


def _code(exc: BaseAPIException) -> str:
    return exc.detail if isinstance(exc.detail, str) else str(exc.detail)


@pytest.fixture(autouse=True)
def peers_feature_on(monkeypatch: pytest.MonkeyPatch) -> None:
    """The test environment scrubs ``.env``; a peer assignment needs the flag."""
    monkeypatch.setattr(settings, "peers_enabled", True, raising=False)


@pytest.fixture
async def pair(async_session: AsyncSession) -> tuple[User, User]:
    """An owner and a peer joined by an ACCEPTED connection."""
    owner, peer = _user("Lane Owner"), _user("Lane Peer")
    async_session.add_all([owner, peer])
    await async_session.commit()
    user_a, user_b = canonical_pair(owner.id, peer.id)
    async_session.add(
        PeerConnection(
            user_a_id=user_a,
            user_b_id=user_b,
            requested_by_id=owner.id,
            status=PeerConnectionStatus.ACCEPTED.value,
            requested_at=datetime.now(UTC),
            responded_at=datetime.now(UTC),
        )
    )
    await async_session.commit()
    return owner, peer


async def _ticket(session: AsyncSession, actor: User, **fields: Any) -> WorkboardTicket:
    ticket = await WorkboardService(session).create(
        actor, TicketCreate(**{"title": "The reminder never rang", **fields})
    )
    await session.commit()
    return ticket


async def _update(
    session: AsyncSession, actor: User, ticket_id: uuid.UUID, **changes: Any
) -> WorkboardTicket:
    ticket = await WorkboardService(session).update(actor, ticket_id, TicketUpdate(**changes))
    await session.commit()
    return ticket


async def _refused(session: AsyncSession, actor: User, ticket_id: uuid.UUID, **changes: Any) -> str:
    """The code a refused update answers, the transaction left clean behind it."""
    with pytest.raises(BaseAPIException) as refused:
        await WorkboardService(session).update(actor, ticket_id, TicketUpdate(**changes))
    await session.rollback()
    return _code(refused.value)


async def _stored(session: AsyncSession, ticket_id: uuid.UUID) -> WorkboardTicket:
    """The row as the TABLE holds it, never as an object remembers it."""
    stmt = (
        select(WorkboardTicket)
        .where(WorkboardTicket.id == ticket_id)
        .execution_options(populate_existing=True)
    )
    return (await session.execute(stmt)).scalar_one()


async def _history(session: AsyncSession, ticket_id: uuid.UUID) -> list[WorkboardTicketEvent]:
    rows = await session.execute(
        select(WorkboardTicketEvent)
        .where(WorkboardTicketEvent.ticket_id == ticket_id)
        .order_by(WorkboardTicketEvent.created_at, WorkboardTicketEvent.id)
    )
    return list(rows.scalars().all())


def _hands(event: WorkboardTicketEvent) -> tuple[object, object]:
    payload = event.payload or {}
    return payload.get("from_kind"), payload.get("to_kind")


class TestATicketCreatedInALane:
    async def test_it_is_held_by_the_administration_and_filed_under_no_category(
        self, async_session: AsyncSession, pair: tuple[User, User]
    ) -> None:
        owner, _ = pair
        ticket = await _ticket(async_session, owner, feedback_lane=BUGS)

        stored = await _stored(async_session, ticket.id)
        assert (stored.feedback_lane, stored.assignee_kind) == (BUGS, ADMIN)
        assert (stored.assignee_user_id, stored.category_id) == (None, None)
        created = (await _history(async_session, ticket.id))[0]
        assert created.kind == TicketEventKind.CREATED.value
        assert (created.payload or {})["to_kind"] == ADMIN

    async def test_its_author_follows_it_without_asking(
        self, async_session: AsyncSession, pair: tuple[User, User]
    ) -> None:
        """Whoever files feedback is told what the administration does with it."""
        owner, _ = pair
        ticket = await _ticket(async_session, owner, feedback_lane=IDEAS)
        assert (await _stored(async_session, ticket.id)).follow_owner is True

    async def test_the_administration_follows_it_from_the_start(
        self, async_session: AsyncSession, pair: tuple[User, User]
    ) -> None:
        """Its author alone can add to a report: what they add must reach whoever reads it."""
        owner, _ = pair
        ticket = await _ticket(async_session, owner, feedback_lane=BUGS)
        assert (await _stored(async_session, ticket.id)).follow_assignee is True

    @pytest.mark.parametrize("held_by", ["its owner", "lia", "a peer"])
    async def test_no_other_holder_starts_out_following(
        self, async_session: AsyncSession, pair: tuple[User, User], held_by: str
    ) -> None:
        """A person chooses their own subscription, and LIA has none to choose."""
        owner, peer = pair
        named: dict[str, Any] = {
            "its owner": {},
            "lia": {"assignee": "lia"},
            "a peer": {"assignee_user_id": peer.id},
        }[held_by]
        ticket = await _ticket(async_session, owner, **named)
        assert (await _stored(async_session, ticket.id)).follow_assignee is False

    @pytest.mark.parametrize("holder", ["lia", "peer"])
    async def test_naming_another_holder_is_refused_and_nothing_is_written(
        self, async_session: AsyncSession, pair: tuple[User, User], holder: str
    ) -> None:
        owner, peer = pair
        named = {"assignee": "lia"} if holder == "lia" else {"assignee_user_id": peer.id}
        with pytest.raises(BaseAPIException) as refused:
            await WorkboardService(async_session).create(
                owner, TicketCreate(title="x", feedback_lane=BUGS, **named)
            )
        await async_session.rollback()

        assert _code(refused.value) == WorkboardError.LANE_HOLDER_FIXED.value
        total = await async_session.scalar(select(func.count()).select_from(WorkboardTicket))
        assert total == 0

    async def test_a_step_never_inherits_its_parents_lane(
        self, async_session: AsyncSession, pair: tuple[User, User]
    ) -> None:
        """A lane hands the ticket to the administration: that is said, never
        inherited — the step of a feedback ticket stays in its owner's hands."""
        owner, _ = pair
        parent = await _ticket(async_session, owner, feedback_lane=BUGS)
        step = await _ticket(async_session, owner, title="Collect the logs", parent_id=parent.id)

        stored = await _stored(async_session, step.id)
        assert (stored.feedback_lane, stored.assignee_kind) == (None, HUMAN)

    async def test_a_step_keeps_inheriting_its_parents_category(
        self, async_session: AsyncSession, pair: tuple[User, User]
    ) -> None:
        owner, _ = pair
        home = await WorkboardCategoryService(async_session).create(
            owner, CategoryCreate(name="Home")
        )
        await async_session.commit()
        parent = await _ticket(async_session, owner, category_id=home.id)
        step = await _ticket(async_session, owner, title="Buy paint", parent_id=parent.id)
        assert (await _stored(async_session, step.id)).category_id == home.id


class TestALaneFixesTheHolder:
    @pytest.mark.parametrize("holder", ["lia", "me", "peer"])
    async def test_nobody_else_is_named_while_it_stays_there(
        self, async_session: AsyncSession, pair: tuple[User, User], holder: str
    ) -> None:
        owner, peer = pair
        ticket = await _ticket(async_session, owner, feedback_lane=BUGS)
        named = {"assignee_user_id": peer.id} if holder == "peer" else {"assignee": holder}
        # A rollback expires every loaded row: the id is read before it.
        ticket_id = ticket.id

        code = await _refused(async_session, owner, ticket_id, **named)

        assert code == WorkboardError.LANE_HOLDER_FIXED.value
        stored = await _stored(async_session, ticket_id)
        assert (stored.assignee_kind, stored.assignee_user_id) == (ADMIN, None)

    async def test_lia_is_never_asked_to_run_it(
        self, async_session: AsyncSession, pair: tuple[User, User]
    ) -> None:
        owner, _ = pair
        ticket = await _ticket(async_session, owner, feedback_lane=BUGS)
        with pytest.raises(BaseAPIException) as refused:
            await WorkboardService(async_session).run_now(owner, ticket.id)
        await async_session.rollback()
        assert _code(refused.value) == WorkboardError.RUN_NOW_REQUIRES_LIA.value


class TestLeavingALane:
    async def test_the_unfiled_lane_hands_it_back_to_its_owner(
        self, async_session: AsyncSession, pair: tuple[User, User]
    ) -> None:
        owner, _ = pair
        ticket = await _ticket(async_session, owner, feedback_lane=BUGS)

        await _update(async_session, owner, ticket.id, clear_category=True)

        stored = await _stored(async_session, ticket.id)
        assert (stored.feedback_lane, stored.assignee_kind, stored.assignee_user_id) == (
            None,
            HUMAN,
            None,
        )
        handed = [
            event
            for event in await _history(async_session, ticket.id)
            if event.kind == TicketEventKind.ASSIGNED.value
        ]
        assert [_hands(event) for event in handed] == [(ADMIN, HUMAN)]
        assert handed[0].actor_user_id == owner.id

    async def test_a_category_takes_it_out_too(
        self, async_session: AsyncSession, pair: tuple[User, User]
    ) -> None:
        owner, _ = pair
        home = await WorkboardCategoryService(async_session).create(
            owner, CategoryCreate(name="Home")
        )
        await async_session.commit()
        ticket = await _ticket(async_session, owner, feedback_lane=IDEAS)

        await _update(async_session, owner, ticket.id, category_id=home.id)

        stored = await _stored(async_session, ticket.id)
        assert (stored.feedback_lane, stored.category_id, stored.assignee_kind) == (
            None,
            home.id,
            HUMAN,
        )

    async def test_leaving_and_naming_a_holder_is_one_hand_over(
        self, async_session: AsyncSession, pair: tuple[User, User]
    ) -> None:
        """« Take it out of Bugs and give it to LIA »: the history says ONE thing."""
        owner, _ = pair
        ticket = await _ticket(async_session, owner, feedback_lane=BUGS)

        await _update(async_session, owner, ticket.id, clear_category=True, assignee="lia")

        stored = await _stored(async_session, ticket.id)
        assert (stored.feedback_lane, stored.assignee_kind) == (None, LIA)
        handed = [
            _hands(event)
            for event in await _history(async_session, ticket.id)
            if event.kind == TicketEventKind.ASSIGNED.value
        ]
        assert handed == [(ADMIN, LIA)]

    async def test_a_drop_in_another_lane_takes_it_out(
        self, async_session: AsyncSession, pair: tuple[User, User]
    ) -> None:
        owner, _ = pair
        ticket = await _ticket(async_session, owner, feedback_lane=BUGS)

        await WorkboardService(async_session).move(
            owner, ticket.id, TicketStatus.TODO.value, 0, clear_category=True
        )
        await async_session.commit()

        stored = await _stored(async_session, ticket.id)
        assert (stored.feedback_lane, stored.assignee_kind) == (None, HUMAN)

    @pytest.mark.parametrize("handed_to", ["its owner", "a peer"])
    async def test_nobody_keeps_the_administrations_subscription(
        self, async_session: AsyncSession, pair: tuple[User, User], handed_to: str
    ) -> None:
        """The administration followed it; whoever holds it next chooses for themselves."""
        owner, peer = pair
        ticket = await _ticket(async_session, owner, feedback_lane=BUGS)
        named: dict[str, Any] = {"assignee_user_id": peer.id} if handed_to == "a peer" else {}

        await _update(async_session, owner, ticket.id, clear_category=True, **named)

        assert (await _stored(async_session, ticket.id)).follow_assignee is False


class TestEnteringALane:
    async def test_it_drops_the_category_and_goes_to_the_administration(
        self, async_session: AsyncSession, pair: tuple[User, User]
    ) -> None:
        owner, _ = pair
        home = await WorkboardCategoryService(async_session).create(
            owner, CategoryCreate(name="Home")
        )
        await async_session.commit()
        ticket = await _ticket(async_session, owner, category_id=home.id)

        await _update(async_session, owner, ticket.id, feedback_lane=IDEAS)

        stored = await _stored(async_session, ticket.id)
        assert (stored.feedback_lane, stored.category_id) == (IDEAS, None)
        assert (stored.assignee_kind, stored.assignee_user_id) == (ADMIN, None)
        assert stored.follow_owner is True
        handed = [
            _hands(event)
            for event in await _history(async_session, ticket.id)
            if event.kind == TicketEventKind.ASSIGNED.value
        ]
        assert handed == [(HUMAN, ADMIN)]

    async def test_the_administration_follows_it_from_then_on(
        self, async_session: AsyncSession, pair: tuple[User, User]
    ) -> None:
        """Part of the hand-over, which the history already tells: no entry of its own."""
        owner, _ = pair
        ticket = await _ticket(async_session, owner, follow=True)

        await _update(async_session, owner, ticket.id, feedback_lane=BUGS)

        assert (await _stored(async_session, ticket.id)).follow_assignee is True
        kinds = [event.kind for event in await _history(async_session, ticket.id)]
        assert TicketEventKind.FOLLOW_CHANGED.value not in kinds

    async def test_the_follow_it_turns_on_is_said_in_the_history(
        self, async_session: AsyncSession, pair: tuple[User, User]
    ) -> None:
        """A flag the write turns on by rule is as much a change as one asked for."""
        owner, _ = pair
        ticket = await _ticket(async_session, owner)

        await _update(async_session, owner, ticket.id, feedback_lane=BUGS)

        follows = [
            (event.actor_user_id, (event.payload or {}).get("to"))
            for event in await _history(async_session, ticket.id)
            if event.kind == TicketEventKind.FOLLOW_CHANGED.value
        ]
        assert follows == [(owner.id, True)]

    async def test_a_ticket_already_followed_says_nothing_more(
        self, async_session: AsyncSession, pair: tuple[User, User]
    ) -> None:
        owner, _ = pair
        ticket = await _ticket(async_session, owner, follow=True)

        await _update(async_session, owner, ticket.id, feedback_lane=BUGS)

        kinds = [event.kind for event in await _history(async_session, ticket.id)]
        assert TicketEventKind.FOLLOW_CHANGED.value not in kinds

    async def test_the_owner_may_decline_to_follow_it_in_the_same_request(
        self, async_session: AsyncSession, pair: tuple[User, User]
    ) -> None:
        owner, _ = pair
        ticket = await _ticket(async_session, owner)
        await _update(async_session, owner, ticket.id, feedback_lane=BUGS, follow=False)
        assert (await _stored(async_session, ticket.id)).follow_owner is False

    async def test_a_peer_who_held_it_no_longer_does(
        self, async_session: AsyncSession, pair: tuple[User, User]
    ) -> None:
        owner, peer = pair
        ticket = await _ticket(async_session, owner, assignee_user_id=peer.id)

        await _update(async_session, owner, ticket.id, feedback_lane=BUGS)

        stored = await _stored(async_session, ticket.id)
        assert (stored.assignee_kind, stored.assignee_user_id) == (ADMIN, None)

    async def test_a_drop_in_a_built_in_lane_enters_it(
        self, async_session: AsyncSession, pair: tuple[User, User]
    ) -> None:
        owner, _ = pair
        ticket = await _ticket(async_session, owner)

        await WorkboardService(async_session).move(
            owner, ticket.id, TicketStatus.TODO.value, 0, feedback_lane=BUGS
        )
        await async_session.commit()

        stored = await _stored(async_session, ticket.id)
        assert (stored.feedback_lane, stored.assignee_kind) == (BUGS, ADMIN)

    async def test_going_from_one_built_in_lane_to_the_other_hands_nothing_over(
        self, async_session: AsyncSession, pair: tuple[User, User]
    ) -> None:
        owner, _ = pair
        ticket = await _ticket(async_session, owner, feedback_lane=BUGS)
        before = len(await _history(async_session, ticket.id))

        await _update(async_session, owner, ticket.id, feedback_lane=IDEAS)

        stored = await _stored(async_session, ticket.id)
        assert (stored.feedback_lane, stored.assignee_kind) == (IDEAS, ADMIN)
        assert len(await _history(async_session, ticket.id)) == before

    async def test_only_the_owner_files_a_ticket_in_a_lane(
        self, async_session: AsyncSession, pair: tuple[User, User]
    ) -> None:
        owner, peer = pair
        ticket = await _ticket(async_session, owner, assignee_user_id=peer.id)
        ticket_id = ticket.id

        code = await _refused(async_session, peer, ticket_id, feedback_lane=BUGS)

        assert code == WorkboardError.PEER_CANNOT_EDIT_FIELD.value
        assert (await _stored(async_session, ticket_id)).feedback_lane is None


class TestEnteringALaneEndsLiasPart:
    async def test_a_run_in_flight_cannot_settle_on_a_ticket_that_entered_a_lane(
        self, async_session: AsyncSession, pair: tuple[User, User]
    ) -> None:
        """The settle of a run that stops on a question hands the ticket back
        (« held by a person »). Landing after the ticket entered a lane, it would
        take it from the administration while the lane mark stays."""
        owner, _ = pair
        ticket = await _ticket(async_session, owner, assignee="lia")
        now = datetime.now(UTC)
        repository = WorkboardRepository(async_session)
        claimed = await repository.claim_ticket(
            await _stored(async_session, ticket.id), run_id="run-in-flight", now=now
        )
        await async_session.commit()
        assert claimed is not None and claimed.run_claimed_at is not None

        await _update(async_session, owner, ticket.id, feedback_lane=BUGS)
        settled = await repository.settle_run(
            ticket_id=ticket.id,
            run_id="run-in-flight",
            status=TicketStatus.WAITING.value,
            outcome=RunOutcome.WAITING.value,
            now=datetime.now(UTC),
            hand_back=True,
        )
        await async_session.commit()

        assert settled is False
        stored = await _stored(async_session, ticket.id)
        assert (stored.feedback_lane, stored.assignee_kind) == (BUGS, ADMIN)
        assert stored.run_claimed_at is None

    async def test_a_draft_waiting_for_confirmation_is_dropped(
        self, async_session: AsyncSession, pair: tuple[User, User]
    ) -> None:
        """A comment on a ticket LIA waits on is its answer and hands it to LIA:
        on a ticket the administration holds, nobody could run the answer."""
        owner, _ = pair
        ticket = await _ticket(async_session, owner)
        row = await _stored(async_session, ticket.id)
        row.status = TicketStatus.CONFIRMING.value
        row.pending_action = {"draft_id": "d", "question": "Send it?"}
        await async_session.commit()

        await _update(async_session, owner, ticket.id, feedback_lane=IDEAS)

        assert (await _stored(async_session, ticket.id)).pending_action is None
