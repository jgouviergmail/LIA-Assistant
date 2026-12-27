"""The gestures that write, on a real server (spec 2026-12-22, « Gestures »).

A note a gesture writes is in the notebook once the gesture has answered; a discussion a
gesture opens is one of the account's, named by its id from then on; a discussion opened
since the wake is found by reading the account's discussions again. The door is a double
here: what a turn does is proven where the door is (``test_door_flow.py``).
"""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.conversation_selection import ConversationSelection
from src.domains.conversations.catalogue_schemas import ConversationCreateRequest
from src.domains.conversations.catalogue_service import ConversationCatalogueService
from src.domains.conversations.models import Conversation
from src.domains.resident import gestures as module
from src.domains.resident.gestures import SessionContext, build_gestures
from src.domains.resident.notebook import Notebook
from src.domains.resident.repository import ResidentRepository
from src.domains.resident.wake_packet import own_discussions
from src.domains.users.models import User
from src.infrastructure.resident.assistant_gateway import (
    Arrivals,
    DiscussionReading,
    DiscussionRef,
    ResidentTurn,
    TurnOutcome,
    TurnReading,
)
from tests.helpers.resident_door import door_installed

pytestmark = pytest.mark.integration

_NOW = datetime(2026, 4, 4, 1, 30, tzinfo=UTC)


class _Door:
    """A door that records the turns it is asked and answers each."""

    def __init__(self) -> None:
        self.spoken: list[ResidentTurn] = []

    async def speak(self, turn: ResidentTurn) -> TurnReading:
        self.spoken.append(turn)
        return TurnReading(TurnOutcome.ANSWERED, text="D'accord.", ran=True)

    async def waiting(self, _: uuid.UUID) -> tuple[Any, ...]:
        return ()

    async def arrivals(self, *_: Any) -> Arrivals:
        return Arrivals(0, (), None)

    async def read(self, *_: Any) -> DiscussionReading:
        return DiscussionReading(0, ())


@pytest.fixture
def door(async_session: AsyncSession, monkeypatch: pytest.MonkeyPatch) -> Iterator[_Door]:
    @asynccontextmanager
    async def session() -> AsyncIterator[AsyncSession]:
        yield async_session

    monkeypatch.setattr(module, "get_db_context", session)
    stub = _Door()
    with door_installed(stub):
        yield stub


async def _session(db: AsyncSession) -> SessionContext:
    user = User(
        email=f"resident_gestures_{uuid.uuid4().hex[:8]}@example.com",
        hashed_password="x",
        is_active=True,
        is_verified=True,
        is_superuser=False,
        full_name="Camille Martin",
    )
    db.add(user)
    await db.flush()
    await ResidentRepository(db).ensure(user.id, now=_NOW)
    main = await ConversationCatalogueService(db).resolve_target(
        user.id, ConversationSelection(), create_primary=True
    )
    assert main is not None
    return SessionContext(
        user_id=user.id,
        session_id=uuid.uuid4(),
        zone=ZoneInfo("Pacific/Auckland"),
        main_id=main.id,
        annexes={},
    )


async def _does(session: SessionContext, name: str, **arguments: object) -> str:
    gesture = next(one for one in build_gestures(session) if one.name == name)
    return await gesture.run(gesture.arguments(**arguments))


class TestTheNotebookItKeeps:
    async def test_a_note_written_rewritten_and_dropped_is_what_the_notebook_holds(
        self, async_session: AsyncSession, door: _Door
    ) -> None:
        session = await _session(async_session)
        notebook = Notebook(async_session, session.user_id)

        first = await _does(session, "write_note", text="suivre le rappel")
        second = await _does(session, "write_note", text="écrire à Paul")
        assert first.startswith("Note 1 kept.") and second.startswith("Note 2 kept.")
        assert await notebook.notes() == ["suivre le rappel", "écrire à Paul"]

        rewritten = await _does(session, "rewrite_note", number=1, text="rappel vu")
        assert rewritten.startswith("Note 1 rewritten.")
        dropped = await _does(session, "drop_note", number=1)
        assert dropped.startswith("Note 1 dropped")
        assert await notebook.notes() == ["écrire à Paul"]

    async def test_a_note_that_does_not_exist_says_how_many_the_notebook_holds(
        self, async_session: AsyncSession, door: _Door
    ) -> None:
        session = await _session(async_session)
        await _does(session, "write_note", text="une seule")

        result = await _does(session, "drop_note", number=4)

        assert "no note carries number 4. Your notebook holds 1 notes" in result


class TestTheDiscussionsItNames:
    async def test_a_discussion_it_opens_is_the_accounts_and_is_spoken_in(
        self, async_session: AsyncSession, door: _Door
    ) -> None:
        session = await _session(async_session)

        result = await _does(session, "say", text="Bonjour", discussion="new: Jardin")

        (identity,) = session.annexes
        row = await async_session.get(Conversation, identity)
        assert row is not None and (row.user_id, row.title) == (session.user_id, "Jardin")
        assert door.spoken[0].discussion == DiscussionRef(identity, row.revision)
        assert result.startswith(f"Discussion {identity} is open")
        listed = await own_discussions(async_session, session.user_id)
        assert [one.conversation_id for one in listed if not one.main] == [identity]

    async def test_a_discussion_opened_since_the_wake_is_found_by_reading_them_again(
        self, async_session: AsyncSession, door: _Door
    ) -> None:
        session = await _session(async_session)
        late = await ConversationCatalogueService(async_session).create_secondary(
            session.user_id, ConversationCreateRequest(request_id=uuid.uuid4(), title="Née après")
        )

        await _does(session, "say", text="Bonjour", discussion=str(late.conversation.id))

        assert door.spoken[0].discussion == DiscussionRef(
            late.conversation.id, late.conversation.revision
        )

    async def test_another_accounts_discussion_is_none_of_this_ones(
        self, async_session: AsyncSession, door: _Door
    ) -> None:
        mine, theirs = await _session(async_session), await _session(async_session)
        private = await ConversationCatalogueService(async_session).create_secondary(
            theirs.user_id, ConversationCreateRequest(request_id=uuid.uuid4(), title="Privé")
        )

        result = await _does(mine, "say", text="Bonjour", discussion=str(private.conversation.id))

        assert "no discussion of yours is named" in result and door.spoken == []
