"""What an administrator's own assistant reads of another account's report: nothing it wrote.

« What other accounts file stays out of an administrator's own assistant » (owner,
2026-12-22): the predicates hold it for the TICKETS (``ticket_sights``). A notice is
the other road — it is archived in the administrator's conversation, words included,
and everything that reads a conversation reads it there. Every test runs the real
chain on PostgreSQL: the service collects the notice, the real dispatcher archives it,
and each reader is asked what it would hand a model or tell the person.

The author is the control: the same chain, the same readers, and what an administrator
answered them is still read everywhere — a reader that found nothing for anybody would
pass the other half for the wrong reason.
"""

from __future__ import annotations

import contextlib
import uuid
from collections.abc import AsyncIterator
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.field_names import FIELD_ADMINISTRATION_NOTICE
from src.domains.agents.services.orchestration.out_of_graph import out_of_graph_message
from src.domains.conversations.exchange_history_models import ExchangeRecord
from src.domains.conversations.exchange_period import read_period
from src.domains.conversations.message_reads import without_administration_notices
from src.domains.conversations.models import ConversationMessage
from src.domains.conversations.recent_exchanges import read_recent_exchanges
from src.domains.conversations.repository import ConversationRepository
from src.domains.heartbeat.context_sources import fetch_recent_other_notifications
from src.domains.radio.readers import notifications as radio
from src.domains.users.models import User
from src.domains.workboard.assignment_notifications import TicketNotice
from src.domains.workboard.constants import NOTIFICATION_TASK_TYPE, FeedbackLane
from src.domains.workboard.schemas import CommentCreate, TicketCreate, TicketUpdate
from src.domains.workboard.service import WorkboardService
from src.infrastructure.llm.message_view import content_for_model
from src.infrastructure.proactive.notification import NotificationDispatcher

pytestmark = pytest.mark.integration

#: Words only the author wrote: in a title, in a comment, and in no scaffold.
TITLE = "Zanzibar never rang"
COMMENT = "Quagmire every morning"
#: Words an administrator answered with.
ANSWER = "Marzipan shipped tonight"


@dataclass
class People:
    """An ordinary account and one that administers the instance."""

    owner: User
    admin: User


@pytest.fixture
async def people(async_session: AsyncSession) -> People:
    def account(name: str, *, superuser: bool) -> User:
        return User(
            email=f"wb_assistant_{uuid.uuid4().hex[:8]}@test.local",
            hashed_password="x",
            is_active=True,
            is_verified=True,
            is_superuser=superuser,
            full_name=name,
            language="en",
            timezone="UTC",
        )

    cast = People(account("Lane Owner", superuser=False), account("Admin Ada", superuser=True))
    async_session.add_all([cast.owner, cast.admin])
    await async_session.commit()
    return cast


@pytest.fixture(autouse=True)
def _one_session(async_session: AsyncSession, monkeypatch: pytest.MonkeyPatch) -> None:
    """The readers that open a short session of their own read this test's transaction."""

    @contextlib.asynccontextmanager
    async def session() -> AsyncIterator[AsyncSession]:
        yield async_session

    monkeypatch.setattr(radio, "get_db_context", session)
    monkeypatch.setattr("src.infrastructure.database.session.get_db_context", session)


async def _archived(session: AsyncSession, notices: list[TicketNotice], reader: User) -> None:
    """The REAL dispatcher archives what a mutation owes one account; nothing leaves the app."""
    owed = [notice for notice in notices if notice.recipient_id == reader.id]
    assert owed, "the mutation owed this account nothing: the test would prove nothing"
    door = NotificationDispatcher(fcm_enabled=False, sse_enabled=False, channel_enabled=False)
    for notice in owed:
        result = await door.dispatch(
            user=reader,
            content=notice.content,
            task_type=NOTIFICATION_TASK_TYPE,
            target_id=str(notice.ticket_id),
            metadata=notice.metadata,
            db=session,
            run_id=notice.run_id,
            push_enabled=False,
        )
        assert result.archived


@pytest.fixture
async def told(async_session: AsyncSession, people: People) -> People:
    """A report filed, commented by its author, moved and answered — every notice archived."""
    service = WorkboardService(async_session)
    ticket = await service.create(
        people.owner, TicketCreate(title=TITLE, feedback_lane=FeedbackLane.BUGS.value)
    )
    await service.comment(people.owner, ticket.id, CommentCreate(body=COMMENT))
    await service.update(people.owner, ticket.id, TicketUpdate(status="in_progress"))
    await async_session.commit()
    assert {notice.recipient_id for notice in service.ticket_notices} == {people.admin.id}
    await _archived(async_session, service.ticket_notices, people.admin)

    answering = WorkboardService(async_session)
    await answering.comment(people.admin, ticket.id, CommentCreate(body=ANSWER))
    await async_session.commit()
    await _archived(async_session, answering.ticket_notices, people.owner)
    return people


async def _shown(session: AsyncSession, reader: User) -> str:
    """What the reader's chat shows them, every row of it."""
    rows = await session.scalars(
        select(ConversationMessage.content).where(ConversationMessage.conversation_id == reader.id)
    )
    return "\n".join(rows)


async def _next_turn(session: AsyncSession, reader: User) -> str:
    rows = await ConversationRepository(session).get_proactive_messages_after(
        reader.id, datetime.now(UTC) - timedelta(hours=1), limit=20
    )
    return "\n".join(content_for_model(out_of_graph_message(row)) for row in rows)


async def _heartbeat(session: AsyncSession, reader: User) -> str:
    told = await fetch_recent_other_notifications(session, reader.id, reader)
    return "\n".join(row["content"] for row in told or [])


async def _radio(session: AsyncSession, reader: User) -> str:
    now = datetime.now(UTC)
    drafts = await radio.read_notifications(reader.id, now=now, tz=UTC)
    flash = await radio.read_flash_notes(reader.id, after=now - timedelta(hours=1), limit=20)
    return "\n".join([*(draft.text for draft in drafts), *(note.excerpt for note in flash)])


async def _opening(session: AsyncSession, reader: User) -> str:
    """What a call or a proactive message opens from."""
    exchanges = await read_recent_exchanges(
        reader.id,
        flatten=lambda text: text,
        limit=20,
        max_chars=500,
        conversation_id=reader.id,
    )
    return "\n".join(exchange.text for exchange in exchanges)


async def _journal(session: AsyncSession, reader: User) -> str:
    """What the journal's nightly pass — and so the portrait — reads of the period."""
    period = await read_period(
        session,
        reader.id,
        since=datetime.now(UTC) - timedelta(hours=1),
        limit=50,
        words_max_chars=500,
    )
    assert period is not None, "the history is on by default: a refusal would prove nothing"
    return "\n".join(item.words for item in period.items)


READERS = {
    "the next turn": _next_turn,
    "the heartbeat": _heartbeat,
    "the radio": _radio,
    "an opening": _opening,
    "the journal": _journal,
}


async def test_the_administrator_is_shown_the_words(
    async_session: AsyncSession, told: People
) -> None:
    """Out of their assistant, never out of their sight."""
    shown = await _shown(async_session, told.admin)
    assert TITLE in shown and COMMENT in shown


@pytest.mark.parametrize("reader", READERS)
async def test_no_reader_of_theirs_is_handed_another_accounts_words(
    async_session: AsyncSession, told: People, reader: str
) -> None:
    read = await READERS[reader](async_session, told.admin)
    assert "Zanzibar" not in read and "Quagmire" not in read


@pytest.mark.parametrize("reader", READERS)
async def test_the_answer_an_author_was_given_is_read_like_any_notice(
    async_session: AsyncSession, told: People, reader: str
) -> None:
    assert ANSWER in await READERS[reader](async_session, told.owner)


async def test_the_next_turn_knows_a_report_came_and_how_to_read_it(
    async_session: AsyncSession, told: People
) -> None:
    """« What is that ticket? » is answered by reading it, not by having been fed it."""
    ticket_id = await async_session.scalar(
        select(ConversationMessage.message_metadata["ticket_id"].astext)
        .where(ConversationMessage.conversation_id == told.admin.id)
        .limit(1)
    )
    read = await _next_turn(async_session, told.admin)
    assert read.count(str(ticket_id)) == 3, "one account per notice: filed, commented, moved"


async def test_notices_never_use_up_what_an_opening_reads(
    async_session: AsyncSession, told: People
) -> None:
    """Three notices came after the administrator's last words: read by three rows, their
    conversation must still be found, never told as « no exchange yet »."""
    async_session.add(
        ConversationMessage(
            conversation_id=told.admin.id,
            role="user",
            content="Book the plumber",
            created_at=datetime.now(UTC) - timedelta(minutes=5),
        )
    )
    await async_session.commit()
    exchanges = await read_recent_exchanges(
        told.admin.id,
        flatten=lambda text: text,
        limit=3,
        max_chars=200,
        conversation_id=told.admin.id,
    )
    assert [exchange.text for exchange in exchanges] == ["Book the plumber"]


async def test_the_history_keeps_none_of_it_for_the_administrator(
    async_session: AsyncSession, told: People
) -> None:
    async def kept(reader: User) -> int:
        return int(
            await async_session.scalar(
                select(func.count())
                .select_from(ExchangeRecord)
                .where(ExchangeRecord.user_id == reader.id)
            )
            or 0
        )

    assert (await kept(told.admin), await kept(told.owner)) == (0, 1)


async def test_a_row_that_declares_nothing_is_never_left_out(
    async_session: AsyncSession, told: People
) -> None:
    """A row with no metadata at all reads as « no declaration », never as unknown."""
    async_session.add_all(
        [
            ConversationMessage(
                conversation_id=told.admin.id, role="user", content="bare", message_metadata=None
            ),
            ConversationMessage(
                conversation_id=told.admin.id,
                role="assistant",
                content="declared false",
                message_metadata={FIELD_ADMINISTRATION_NOTICE: False},
            ),
        ]
    )
    await async_session.commit()
    kept = await async_session.scalars(
        without_administration_notices(
            select(ConversationMessage.content).where(
                ConversationMessage.conversation_id == told.admin.id
            )
        )
    )
    assert sorted(kept) == ["bare", "declared false"]
