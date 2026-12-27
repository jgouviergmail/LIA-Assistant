"""What arrived for a lived-in account, and the end of a discussion, on a real server.

The door reads for the holder what the chat shows: LIA's own messages since the last
reading — the answers to the holder's own turns left out, since it has read them —, with
their exact count and the instant of the newest, and the last messages of one discussion.
Everything it hands back is plain text.
"""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from typing import Any, Final

import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.conversation_selection import ConversationSelection
from src.core.conversation_target import ConversationRef
from src.core.field_names import FIELD_RESIDENT
from src.domains.agents.api import resident_reading
from src.domains.conversations.catalogue_schemas import ConversationCreateRequest
from src.domains.conversations.catalogue_service import ConversationCatalogueService
from src.domains.conversations.models import Conversation, ConversationMessage
from src.domains.users.models import User
from src.infrastructure.resident.assistant_gateway import DiscussionRef

pytestmark = pytest.mark.integration

_READ_AT = datetime(2026, 3, 29, 1, 30, tzinfo=UTC)
#: A row written with no metadata at all: the column is SQL NULL, where a Python None
#: handed to it is stored as the JSON ``null``. The statement must keep both.
_NO_METADATA: Final = object()


async def _account(session: AsyncSession) -> uuid.UUID:
    user = User(
        email=f"resident_arrivals_{uuid.uuid4().hex[:8]}@test.local",
        hashed_password="x",
        is_active=True,
        is_verified=True,
        is_superuser=False,
        full_name="An account",
    )
    session.add(user)
    await session.flush()
    return user.id


async def _main(session: AsyncSession, user_id: uuid.UUID) -> ConversationRef:
    target = await ConversationCatalogueService(session).resolve_target(
        user_id, ConversationSelection(), create_primary=True
    )
    assert target is not None
    return target


async def _annex(session: AsyncSession, user_id: uuid.UUID, title: str) -> DiscussionRef:
    created = await ConversationCatalogueService(session).create_secondary(
        user_id, ConversationCreateRequest(request_id=uuid.uuid4(), title=title)
    )
    return DiscussionRef(created.conversation.id, created.conversation.revision)


async def _write(
    session: AsyncSession,
    conversation_id: uuid.UUID,
    content: str,
    *,
    after: float = 30.0,
    role: str = "assistant",
    hidden: bool = False,
    metadata: object = _NO_METADATA,
) -> uuid.UUID:
    values: dict[str, Any] = {
        "conversation_id": conversation_id,
        "role": role,
        "content": content,
        "hidden": hidden,
        "created_at": _READ_AT + timedelta(seconds=after),
    }
    if metadata is not _NO_METADATA:
        values["message_metadata"] = metadata
    message = ConversationMessage(**values)
    session.add(message)
    await session.flush()
    return message.id


@pytest.fixture
def reading(async_session: AsyncSession, monkeypatch: pytest.MonkeyPatch) -> AsyncSession:
    """The door's reads, on the test's own session."""

    @asynccontextmanager
    async def session() -> AsyncIterator[AsyncSession]:
        yield async_session

    monkeypatch.setattr(resident_reading, "get_db_context", session)
    return async_session


class TestWhatArrived:
    async def test_what_arrived_during_a_session_is_read_at_the_next_wake(
        self, reading: AsyncSession
    ) -> None:
        user_id = await _account(reading)
        main = await _main(reading, user_id)
        await _write(reading, main.id, "**Rappel**<br/>arroser")

        found = await resident_reading.arrivals(user_id, _READ_AT, 5)

        assert found.total == 1
        (arrival,) = found.shown
        assert arrival.text == "Rappel\narroser"
        assert (arrival.conversation_id, arrival.written_at) == (
            main.id,
            _READ_AT + timedelta(seconds=30),
        )
        assert found.newest == arrival.written_at

    async def test_the_residents_own_turns_are_no_arrival(self, reading: AsyncSession) -> None:
        user_id = await _account(reading)
        main = await _main(reading, user_id)
        stamp = {FIELD_RESIDENT: {"session_id": str(uuid.uuid4())}}
        await _write(reading, main.id, "réponse à son propre tour", metadata=stamp)

        assert (await resident_reading.arrivals(user_id, _READ_AT, 5)).total == 0

    @pytest.mark.parametrize(
        ("metadata", "stored_as"),
        [
            (_NO_METADATA, None),
            (None, "null"),
            ({}, "object"),
            ({"run_id": "r-1"}, "object"),
        ],
        ids=["no metadata (SQL NULL)", "None (JSON null)", "an empty object", "another stamp"],
    )
    async def test_a_message_no_turn_of_the_holder_wrote_arrives_whatever_it_carries(
        self, reading: AsyncSession, metadata: object, stored_as: str | None
    ) -> None:
        user_id = await _account(reading)
        main = await _main(reading, user_id)
        message_id = await _write(reading, main.id, "nouvelle", metadata=metadata)
        # The case is the one its name says: what the column really holds.
        assert (
            await reading.scalar(
                select(func.jsonb_typeof(ConversationMessage.message_metadata)).where(
                    ConversationMessage.id == message_id
                )
            )
        ) == stored_as

        assert (await resident_reading.arrivals(user_id, _READ_AT, 5)).total == 1

    async def test_only_what_the_chat_shows_of_lia_after_the_last_reading_arrives(
        self, reading: AsyncSession
    ) -> None:
        user_id, other = await _account(reading), await _account(reading)
        main, theirs = await _main(reading, user_id), await _main(reading, other)
        await _write(reading, main.id, "avant la lecture", after=-1)
        await _write(reading, main.id, "à l'instant même de la lecture", after=0)
        await _write(reading, main.id, "ligne d'un ticket", hidden=True)
        await _write(reading, main.id, "ses propres mots", role="user")
        await _write(reading, theirs.id, "le compte d'un autre")
        await _write(reading, main.id, "la seule arrivée", after=1)

        found = await resident_reading.arrivals(user_id, _READ_AT, 5)

        assert (found.total, [one.text for one in found.shown]) == (1, ["la seule arrivée"])

    async def test_a_discussion_removed_since_brings_nothing(self, reading: AsyncSession) -> None:
        user_id = await _account(reading)
        annex = await _annex(reading, user_id, "Jardin")
        await _write(reading, annex.conversation_id, "dans une annexe supprimée")
        row = await reading.get(Conversation, annex.conversation_id)
        assert row is not None
        row.deleted_at = _READ_AT + timedelta(minutes=5)
        await reading.flush()

        assert (await resident_reading.arrivals(user_id, _READ_AT, 5)).total == 0

    async def test_the_cut_keeps_the_exact_total_and_shows_the_oldest_first(
        self, reading: AsyncSession
    ) -> None:
        user_id = await _account(reading)
        main = await _main(reading, user_id)
        annex = await _annex(reading, user_id, "Jardin")
        for number in range(9):
            where = annex.conversation_id if number % 2 else main.id
            await _write(reading, where, f"arrivée {number}", after=10 + number)

        found = await resident_reading.arrivals(user_id, _READ_AT, 5)

        assert found.total == 9
        assert [one.text for one in found.shown] == [f"arrivée {n}" for n in range(5)]
        assert found.shown[1].conversation_id == annex.conversation_id
        # The newest of ALL that arrived, shown or not: what a reading settles on.
        assert found.newest == _READ_AT + timedelta(seconds=18)

    async def test_nothing_arrived_is_an_exact_zero(self, reading: AsyncSession) -> None:
        user_id = await _account(reading)
        await _main(reading, user_id)

        found = await resident_reading.arrivals(user_id, _READ_AT, 5)

        assert (found.total, found.shown, found.newest) == (0, (), None)

    async def test_a_count_alone_may_be_asked(self, reading: AsyncSession) -> None:
        user_id = await _account(reading)
        main = await _main(reading, user_id)
        for number in range(3):
            await _write(reading, main.id, f"arrivée {number}", after=10 + number)

        found = await resident_reading.arrivals(user_id, _READ_AT, 0)

        assert (found.total, found.shown) == (3, ())
        assert found.newest == _READ_AT + timedelta(seconds=12)


class TestTheEndOfADiscussion:
    async def test_the_last_messages_are_read_oldest_first_with_who_wrote_them(
        self, reading: AsyncSession
    ) -> None:
        user_id = await _account(reading)
        main = await _main(reading, user_id)
        await _write(reading, main.id, "Bonjour", role="user", after=1)
        await _write(reading, main.id, "**Bonjour** à toi", after=2)
        await _write(reading, main.id, "Quelle heure ?", role="user", after=3)
        await _write(reading, main.id, "une ligne cachée", hidden=True, after=4)
        await _write(reading, main.id, "Il est midi.", after=5)

        found = await resident_reading.read_discussion(user_id, None, 3)

        assert found is not None and found.total == 4
        assert [(one.mine, one.text) for one in found.shown] == [
            (False, "Bonjour à toi"),
            (True, "Quelle heure ?"),
            (False, "Il est midi."),
        ]
        assert found.shown[-1].written_at == _READ_AT + timedelta(seconds=5)

    async def test_an_annex_is_read_by_its_reference_and_holds_its_own_messages(
        self, reading: AsyncSession
    ) -> None:
        user_id = await _account(reading)
        main = await _main(reading, user_id)
        annex = await _annex(reading, user_id, "Jardin")
        await _write(reading, main.id, "dans la principale")
        await _write(reading, annex.conversation_id, "dans l'annexe")

        found = await resident_reading.read_discussion(user_id, annex, 10)

        assert found is not None
        assert [one.text for one in found.shown] == ["dans l'annexe"]

    async def test_a_discussion_nobody_spoke_in_yet_reads_as_empty_never_as_gone(
        self, reading: AsyncSession
    ) -> None:
        user_id = await _account(reading)
        annex = await _annex(reading, user_id, "Jardin")

        found = await resident_reading.read_discussion(user_id, annex, 5)

        assert found is not None and (found.total, found.shown) == (0, ())

    async def test_a_discussion_that_is_no_longer_what_its_reference_names_reads_as_none(
        self, reading: AsyncSession
    ) -> None:
        user_id, other = await _account(reading), await _account(reading)
        annex = await _annex(reading, user_id, "Jardin")
        theirs = await _annex(reading, other, "Privé")

        reset = DiscussionRef(annex.conversation_id, annex.revision + 1)
        unknown = DiscussionRef(uuid.uuid4(), 0)

        assert await resident_reading.read_discussion(user_id, reset, 5) is None
        assert await resident_reading.read_discussion(user_id, unknown, 5) is None
        # Another account's discussion does not exist for this one.
        assert await resident_reading.read_discussion(user_id, theirs, 5) is None

    async def test_an_account_that_never_spoke_has_an_empty_main_discussion(
        self, reading: AsyncSession
    ) -> None:
        user_id = await _account(reading)

        found = await resident_reading.read_discussion(user_id, None, 5)

        assert found is not None and (found.total, found.shown) == (0, ())
