"""What a ticket the administration holds tells whom, written by the real service (ADR-276, 2026-12-24).

The rule itself is pure and enumerated on plain objects
(``tests/unit/domains/workboard/test_feedback_notifications.py``). What only a
real server shows is driven here:

- the service COLLECTS the notices of a mutation from the row as it leaves it,
  the administrators read from ``users`` at that moment;
- the door that sends them asks the rule again on the row as it stands THEN: a
  role taken away, a flag switched off or a ticket taken out of its lane between
  the commit and the sending, and the notice is no longer owed;
- each notice names the durable row of the act it tells — a ticket event, or a
  comment — so the registers can join it.
"""

from __future__ import annotations

import uuid
from typing import Any
from unittest.mock import AsyncMock

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.domains.agents.application.workboard_create import (
    execute_workboard_creation,
    prepare_workboard_creation,
)
from src.domains.agents.application.workboard_create_schemas import WorkboardCreateInput
from src.domains.users.models import User
from src.domains.users.preference_cas import PreferenceWriteReceipt
from src.domains.workboard.assignment_notifications import TicketNotice, dispatch_ticket_notices
from src.domains.workboard.constants import (
    NOTIFICATION_TASK_TYPE,
    RUN_ID_TICKET_COMMENT_PREFIX,
    RUN_ID_TICKET_EVENT_PREFIX,
    FeedbackLane,
    TicketEventKind,
)
from src.domains.workboard.models import WorkboardComment, WorkboardTicketEvent
from src.domains.workboard.notifications import WorkboardEvent
from src.domains.workboard.schemas import CommentCreate, TicketCreate, TicketUpdate
from src.domains.workboard.service import WorkboardService

pytestmark = pytest.mark.integration

BUGS = FeedbackLane.BUGS.value
TITLE = "The reminder never rang"


def _user(name: str, *, superuser: bool = False, language: str = "en") -> User:
    return User(
        email=f"wb_notice_{uuid.uuid4().hex[:8]}@test.local",
        hashed_password="x",
        is_active=True,
        is_verified=True,
        is_superuser=superuser,
        full_name=name,
        language=language,
    )


class People:
    """An author and two administrators, one of whom reads French."""

    def __init__(self) -> None:
        self.owner = _user("Lane Owner")
        self.admin_a = _user("Admin Ada", superuser=True, language="fr")
        self.admin_b = _user("Admin Bo", superuser=True)


@pytest.fixture
async def people(async_session: AsyncSession) -> People:
    cast = People()
    async_session.add_all([cast.owner, cast.admin_a, cast.admin_b])
    await async_session.commit()
    return cast


@pytest.fixture
def sent(monkeypatch: pytest.MonkeyPatch) -> AsyncMock:
    """The seam every notification leaves through, answering « delivered »."""
    seam = AsyncMock(return_value=True)
    monkeypatch.setattr("src.domains.shared.proactive_sink.send_proactive_notification", seam)
    return seam


async def _filed(
    session: AsyncSession, author: User, **fields: Any
) -> tuple[uuid.UUID, list[TicketNotice]]:
    """A ticket filed in « Bugs » by its author: its id, and what filing it collected."""
    service = WorkboardService(session)
    ticket = await service.create(author, TicketCreate(title=TITLE, feedback_lane=BUGS, **fields))
    await session.commit()
    return ticket.id, service.ticket_notices


async def _event_id(
    session: AsyncSession, ticket_id: uuid.UUID, kind: TicketEventKind
) -> uuid.UUID:
    rows = await session.execute(
        select(WorkboardTicketEvent.id)
        .where(WorkboardTicketEvent.ticket_id == ticket_id, WorkboardTicketEvent.kind == kind.value)
        .order_by(WorkboardTicketEvent.created_at.desc(), WorkboardTicketEvent.id.desc())
    )
    return rows.scalars().first()  # type: ignore[return-value]


def _told(notices: list[TicketNotice]) -> list[tuple[uuid.UUID, str]]:
    return [(notice.recipient_id, notice.event.value) for notice in notices]


def _for(notices: list[TicketNotice], reader: User) -> list[TicketNotice]:
    """What ONE account is told, among what a mutation collected."""
    return [notice for notice in notices if notice.recipient_id == reader.id]


class TestFilingATicketTellsTheAdministrators:
    async def test_each_of_them_in_their_own_language(
        self, async_session: AsyncSession, people: People
    ) -> None:
        ticket_id, notices = await _filed(async_session, people.owner)
        assert sorted(_told(notices)) == sorted(
            [(people.admin_a.id, "assigned"), (people.admin_b.id, "assigned")]
        )
        by_reader = {notice.recipient_id: notice for notice in notices}
        assert by_reader[people.admin_a.id].content == (
            f"Un ticket a été confié à l'administration : « {TITLE} »."
        )
        assert by_reader[people.admin_b.id].content == (
            f"A ticket has been handed to the administration: “{TITLE}”."
        )
        # The act a notice tells is a durable row: the creation's own event.
        created = await _event_id(async_session, ticket_id, TicketEventKind.CREATED)
        assert {notice.run_id for notice in notices} == {f"{RUN_ID_TICKET_EVENT_PREFIX}{created}"}
        assert all(notice.metadata["ticket_id"] == str(ticket_id) for notice in notices)

    async def test_an_administrator_who_files_one_tells_the_others(
        self, async_session: AsyncSession, people: People
    ) -> None:
        _ticket_id, notices = await _filed(async_session, people.admin_a)
        assert _told(notices) == [(people.admin_b.id, "assigned")]

    async def test_an_instance_nobody_administers_files_it_and_tells_nobody(
        self, async_session: AsyncSession, people: People
    ) -> None:
        """Review focus: the ticket is created all the same, and nothing leaves into the void."""
        people.admin_a.is_superuser = False
        people.admin_b.is_active = False
        await async_session.commit()
        ticket_id, notices = await _filed(async_session, people.owner)
        assert ticket_id is not None and notices == []

    async def test_moving_an_existing_ticket_into_a_lane_tells_them_too(
        self, async_session: AsyncSession, people: People
    ) -> None:
        plain = await WorkboardService(async_session).create(
            people.owner, TicketCreate(title=TITLE)
        )
        await async_session.commit()
        service = WorkboardService(async_session)
        await service.update(people.owner, plain.id, TicketUpdate(feedback_lane=BUGS))
        await async_session.commit()
        assert sorted(_told(service.ticket_notices)) == sorted(
            [(people.admin_a.id, "assigned"), (people.admin_b.id, "assigned")]
        )
        handed = await _event_id(async_session, plain.id, TicketEventKind.ASSIGNED)
        assert {notice.run_id for notice in service.ticket_notices} == {
            f"{RUN_ID_TICKET_EVENT_PREFIX}{handed}"
        }

    async def test_an_ordinary_ticket_tells_no_administrator(
        self, async_session: AsyncSession, people: People
    ) -> None:
        service = WorkboardService(async_session)
        plain = await service.create(people.owner, TicketCreate(title=TITLE))
        await service.update(people.owner, plain.id, TicketUpdate(status="done"))
        await service.comment(people.owner, plain.id, CommentCreate(body="Done."))
        await async_session.commit()
        assert service.ticket_notices == []


class TestWhatAnAdministratorDoesReachesTheAuthor:
    async def test_a_column_change(self, async_session: AsyncSession, people: People) -> None:
        ticket_id, _filing = await _filed(async_session, people.owner)
        service = WorkboardService(async_session)
        await service.update(people.admin_a, ticket_id, TicketUpdate(status="in_progress"))
        await async_session.commit()
        (notice,) = _for(service.ticket_notices, people.owner)
        assert notice.event is WorkboardEvent.STATUS_CHANGED
        assert notice.content == f"“{TITLE}” has moved to another column."
        moved = await _event_id(async_session, ticket_id, TicketEventKind.STATUS_CHANGED)
        assert notice.run_id == f"{RUN_ID_TICKET_EVENT_PREFIX}{moved}"

    async def test_a_drop_in_another_column(
        self, async_session: AsyncSession, people: People
    ) -> None:
        ticket_id, _filing = await _filed(async_session, people.owner)
        service = WorkboardService(async_session)
        await service.move(people.admin_a, ticket_id, "done", 0)
        await async_session.commit()
        assert _told(_for(service.ticket_notices, people.owner)) == [
            (people.owner.id, "status_changed")
        ]

    async def test_a_comment_quoted_as_words_never_drawn(
        self, async_session: AsyncSession, people: People
    ) -> None:
        ticket_id, _filing = await _filed(async_session, people.owner)
        service = WorkboardService(async_session)
        written = await service.comment(
            people.admin_a,
            ticket_id,
            CommentCreate(
                body="See [the fix](https://example.test/x) — ![p](https://example.test/p.png)"
            ),
        )
        await async_session.commit()
        (notice,) = _for(service.ticket_notices, people.owner)
        assert notice.event is WorkboardEvent.COMMENTED
        assert notice.content.startswith(f"New comment on “{TITLE}”: See ")
        assert "[the fix](" not in notice.content and "![p](" not in notice.content
        comment = await async_session.get(WorkboardComment, written.id)
        assert comment is not None
        assert notice.run_id == f"{RUN_ID_TICKET_COMMENT_PREFIX}{comment.id}"

    async def test_nothing_once_they_stopped_following(
        self, async_session: AsyncSession, people: People
    ) -> None:
        ticket_id, _filing = await _filed(async_session, people.owner)
        await WorkboardService(async_session).update(
            people.owner, ticket_id, TicketUpdate(follow=False)
        )
        await async_session.commit()
        service = WorkboardService(async_session)
        await service.update(people.admin_a, ticket_id, TicketUpdate(status="done"))
        await service.comment(people.admin_a, ticket_id, CommentCreate(body="Fixed."))
        await async_session.commit()
        assert _for(service.ticket_notices, people.owner) == []


class TestWhatAnAdministratorDoesReachesTheOtherAdministrators:
    """The administration is one holder with several readers, and it follows what it holds."""

    async def test_from_the_filing_on_and_never_the_one_who_acted(
        self, async_session: AsyncSession, people: People
    ) -> None:
        ticket_id, _filing = await _filed(async_session, people.owner)
        service = WorkboardService(async_session)
        await service.comment(people.admin_a, ticket_id, CommentCreate(body="Looking into it."))
        await async_session.commit()
        assert sorted(_told(service.ticket_notices)) == sorted(
            [(people.owner.id, "commented"), (people.admin_b.id, "commented")]
        )

    async def test_no_longer_once_one_of_them_switched_it_off(
        self, async_session: AsyncSession, people: People
    ) -> None:
        """One flag for the whole administration: whoever switches it off does so for all."""
        ticket_id, _filing = await _filed(async_session, people.owner)
        await WorkboardService(async_session).update(
            people.admin_b, ticket_id, TicketUpdate(follow=False)
        )
        await async_session.commit()
        service = WorkboardService(async_session)
        await service.update(people.admin_a, ticket_id, TicketUpdate(status="in_progress"))
        await async_session.commit()
        assert _told(service.ticket_notices) == [(people.owner.id, "status_changed")]


class TestWhatTheAuthorDoesReachesTheAdministration:
    async def test_a_comment_reaches_every_administrator_from_the_filing_on(
        self, async_session: AsyncSession, people: People
    ) -> None:
        """No administrator asked for it: the administration follows what it is handed."""
        ticket_id, _filing = await _filed(async_session, people.owner)
        service = WorkboardService(async_session)
        await service.comment(
            people.owner, ticket_id, CommentCreate(body="It happens every morning.")
        )
        await async_session.commit()
        assert sorted(_told(service.ticket_notices)) == sorted(
            [(people.admin_a.id, "commented"), (people.admin_b.id, "commented")]
        )
        # Another account wrote the title too: an administrator reads it quoted.
        (french,) = _for(service.ticket_notices, people.admin_a)
        assert french.content == (
            f"Nouveau commentaire sur « {TITLE} » : It happens every morning."
        )

    async def test_a_column_change_too(self, async_session: AsyncSession, people: People) -> None:
        ticket_id, _filing = await _filed(async_session, people.owner)
        service = WorkboardService(async_session)
        await service.update(people.owner, ticket_id, TicketUpdate(status="done"))
        await async_session.commit()
        assert sorted(_told(service.ticket_notices)) == sorted(
            [(people.admin_a.id, "status_changed"), (people.admin_b.id, "status_changed")]
        )

    async def test_a_ticket_moved_into_a_lane_is_followed_like_one_created_there(
        self, async_session: AsyncSession, people: People
    ) -> None:
        plain = await WorkboardService(async_session).create(
            people.owner, TicketCreate(title=TITLE)
        )
        await WorkboardService(async_session).update(
            people.owner, plain.id, TicketUpdate(feedback_lane=BUGS)
        )
        await async_session.commit()
        service = WorkboardService(async_session)
        await service.comment(people.owner, plain.id, CommentCreate(body="Still there."))
        await async_session.commit()
        assert sorted(_told(service.ticket_notices)) == sorted(
            [(people.admin_a.id, "commented"), (people.admin_b.id, "commented")]
        )

    async def test_nobody_once_one_of_them_switched_it_off(
        self, async_session: AsyncSession, people: People
    ) -> None:
        ticket_id, _filing = await _filed(async_session, people.owner)
        await WorkboardService(async_session).update(
            people.admin_a, ticket_id, TicketUpdate(follow=False)
        )
        await async_session.commit()
        service = WorkboardService(async_session)
        await service.comment(
            people.owner, ticket_id, CommentCreate(body="It happens every morning.")
        )
        await async_session.commit()
        assert service.ticket_notices == []


class TestTheDoorSendsWhatIsStillOwed:
    async def test_a_filing_leaves_as_a_hand_over_told_unasked(
        self, async_session: AsyncSession, people: People, sent: AsyncMock
    ) -> None:
        ticket_id, notices = await _filed(async_session, people.owner)
        assert await dispatch_ticket_notices(async_session, notices) is True
        assert sent.await_count == 2
        for call in sent.await_args_list:
            assert call.kwargs["task_type"] == NOTIFICATION_TASK_TYPE
            assert call.kwargs["target_id"] == str(ticket_id)
            assert (call.kwargs["source"], call.kwargs["occurrence"]) == ("proactive", "assigned")
        assert {call.kwargs["user"].id for call in sent.await_args_list} == {
            people.admin_a.id,
            people.admin_b.id,
        }

    async def test_an_act_leaves_as_what_its_readers_follow(
        self, async_session: AsyncSession, people: People, sent: AsyncMock
    ) -> None:
        ticket_id, _filing = await _filed(async_session, people.owner)
        service = WorkboardService(async_session)
        await service.comment(people.admin_a, ticket_id, CommentCreate(body="Fixed."))
        await async_session.commit()
        assert await dispatch_ticket_notices(async_session, service.ticket_notices) is True
        # The author and the other administrator: each side follows the report.
        assert {call.kwargs["user"].id for call in sent.await_args_list} == {
            people.owner.id,
            people.admin_b.id,
        }
        assert sent.await_count == 2
        for call in sent.await_args_list:
            assert (call.kwargs["source"], call.kwargs["occurrence"]) == ("scheduled", "commented")
            assert call.kwargs["run_id"].startswith(RUN_ID_TICKET_COMMENT_PREFIX)

    async def test_an_administrator_who_lost_the_role_meanwhile_is_not_told(
        self, async_session: AsyncSession, people: People, sent: AsyncMock
    ) -> None:
        """The role is read again by the door: a notice is no pass to another account's ticket."""
        _ticket_id, notices = await _filed(async_session, people.owner)
        people.admin_a.is_superuser = False
        await async_session.commit()
        assert await dispatch_ticket_notices(async_session, notices) is False
        assert [call.kwargs["user"].id for call in sent.await_args_list] == [people.admin_b.id]

    async def test_a_ticket_taken_out_of_its_lane_meanwhile_tells_nobody(
        self, async_session: AsyncSession, people: People, sent: AsyncMock
    ) -> None:
        ticket_id, notices = await _filed(async_session, people.owner)
        await WorkboardService(async_session).update(
            people.owner, ticket_id, TicketUpdate(clear_category=True)
        )
        await async_session.commit()
        assert await dispatch_ticket_notices(async_session, notices) is False
        sent.assert_not_awaited()

    async def test_an_author_who_unfollowed_meanwhile_is_left_alone(
        self, async_session: AsyncSession, people: People, sent: AsyncMock
    ) -> None:
        ticket_id, _filing = await _filed(async_session, people.owner)
        service = WorkboardService(async_session)
        await service.update(people.admin_a, ticket_id, TicketUpdate(status="done"))
        await async_session.commit()
        await WorkboardService(async_session).update(
            people.owner, ticket_id, TicketUpdate(follow=False)
        )
        await async_session.commit()
        assert await dispatch_ticket_notices(async_session, service.ticket_notices) is False
        # The other administrator is still owed theirs: the author alone left.
        assert [call.kwargs["user"].id for call in sent.await_args_list] == [people.admin_b.id]

    async def test_an_administration_that_switched_it_off_meanwhile_is_left_alone(
        self, async_session: AsyncSession, people: People, sent: AsyncMock
    ) -> None:
        ticket_id, _filing = await _filed(async_session, people.owner)
        service = WorkboardService(async_session)
        await service.comment(people.owner, ticket_id, CommentCreate(body="Still there."))
        await async_session.commit()
        assert len(service.ticket_notices) == 2
        await WorkboardService(async_session).update(
            people.admin_b, ticket_id, TicketUpdate(follow=False)
        )
        await async_session.commit()
        assert await dispatch_ticket_notices(async_session, service.ticket_notices) is False
        sent.assert_not_awaited()


class TestFromTheChat:
    async def test_a_ticket_filed_from_the_chat_tells_the_administrators_after_its_commit(
        self, async_session: AsyncSession, people: People, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """The chat's creation is a door that commits: it owes the same notices as the
        board's, and it sends them once its transaction is over."""
        monkeypatch.setattr(settings, "workboard_enabled", True)
        order: list[str] = []
        collected: list[TicketNotice] = []

        async def door(notices: list[TicketNotice]) -> bool:
            # The receipt says the write is committed before anything leaves.
            order.append("sent" if receipt.committed else "sent before the commit")
            collected.extend(notices)
            return True

        monkeypatch.setattr(
            "src.domains.agents.application.workboard_create.dispatch_committed_ticket_notices",
            door,
        )
        owner_id = people.owner.id
        draft = await prepare_workboard_creation(
            async_session, owner_id, WorkboardCreateInput(title=TITLE, feedback_lane=BUGS)
        )
        receipt = PreferenceWriteReceipt()
        await execute_workboard_creation(async_session, owner_id, draft, receipt)

        assert receipt.committed and order == ["sent"]
        assert sorted(_told(collected)) == sorted(
            [(people.admin_a.id, "assigned"), (people.admin_b.id, "assigned")]
        )
        assert {notice.ticket_id for notice in collected} == {draft.command_id}
