"""What was said is read again after its discussion is gone — through the real doors (ADR-417).

No row is written by hand here: a turn is archived by the one door that archives a
message, its discussion is reset then deleted by the real lifecycle, the history is
emptied by its own erasure — and at each step the two readers of the history are asked
what they still give back: the search the field and the assistant share, and what a
turn recalls by meaning.
"""

from __future__ import annotations

from typing import Any
from uuid import UUID, uuid4

import pytest
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from src.core.constants import EXCHANGE_HISTORY_VECTOR_DIMENSIONS
from src.core.conversation_target import ConversationKind
from src.core.field_names import FIELD_RUN_ID
from src.domains.conversations.discussion_search import read_around, search_discussions
from src.domains.conversations.exchange_history import erase_exchanges
from src.domains.conversations.exchange_recall import keep_turn_vector, recall_exchanges
from src.domains.conversations.lifecycle import ConversationLifecycle
from src.domains.conversations.models import Conversation, ConversationMessage
from src.domains.conversations.service import ConversationService
from tests.helpers.committed_users import commit_owner

pytestmark = pytest.mark.integration

_ASKED = "Which room did we book for the workshop?"
_CARD = (
    '<div class="lia-response"><p>Room <strong>B12</strong> is booked for the workshop.</p></div>'
)
_ANSWER_AS_WORDS = "Room **B12** is booked for the workshop."
_TURN = "run-workshop"


def _vector(*weights: float) -> list[float]:
    vector = [0.0] * EXCHANGE_HISTORY_VECTOR_DIMENSIONS
    for index, weight in enumerate(weights):
        vector[index] = weight
    return vector


async def _annex(db: AsyncSession, owner: UUID) -> UUID:
    identity = uuid4()
    db.add(
        Conversation(
            id=identity,
            user_id=owner,
            kind=ConversationKind.SECONDARY,
            runtime_id=uuid4(),
            title="Workshop",
            message_count=0,
            total_tokens=0,
        )
    )
    await db.flush()
    return identity


async def _archive(
    db: AsyncSession, discussion: UUID, role: str, content: str
) -> ConversationMessage:
    metadata: dict[str, Any] = {FIELD_RUN_ID: _TURN}
    return await ConversationService().archive_message(
        conversation_id=discussion, role=role, content=content, metadata=metadata, db=db
    )


async def _found(db: AsyncSession, owner: UUID) -> list[tuple[str, str, bool, object, str | None]]:
    page = await search_discussions(db, owner, "workshop", limit=10)
    return [
        (hit.role, hit.content, hit.in_discussion, hit.conversation_kind, hit.conversation_title)
        for hit in page.hits
    ]


async def _recalled(
    db: AsyncSession, owner: UUID, *, on_screen: UUID | None
) -> list[tuple[str, str | None]]:
    # What the person says now resembles what they said then (cosine 0.89), without being
    # the same request issued again.
    recalled = await recall_exchanges(
        db,
        owner,
        _vector(1.0, 0.5),
        limit=3,
        min_score=0.8,
        excluding_run="another-turn",
        current_discussion=on_screen,
        turns_in_view=10,
        same_request_score=0.95,
        scan_max=100,
    )
    return [(exchange.words, exchange.answer) for exchange in recalled]


async def test_a_turn_is_found_and_recalled_while_shown_after_a_reset_after_a_delete_until_emptied(
    async_engine: AsyncEngine, committed_user_ids: list[UUID]
) -> None:
    owner = await commit_owner(async_engine, committed_user_ids)
    async with AsyncSession(async_engine, expire_on_commit=False) as db:
        annex = await _annex(db, owner)
        asked = await _archive(db, annex, "user", _ASKED)
        await _archive(db, annex, "assistant", _CARD)
        await db.commit()
        # What the turn does once it has the vector of the person's message.
        assert await keep_turn_vector(db, owner, _TURN, _vector(1.0)) is True
        await db.commit()

        # While its discussion shows it: found once, as the chat shows it…
        assert await _found(db, owner) == [
            ("assistant", _CARD, True, ConversationKind.SECONDARY, "Workshop"),
            ("user", _ASKED, True, ConversationKind.SECONDARY, "Workshop"),
        ]
        # …and recalled from any other discussion, never from the one that still shows it.
        assert await _recalled(db, owner, on_screen=None) == [(_ASKED, _ANSWER_AS_WORDS)]
        assert await _recalled(db, owner, on_screen=annex) == []

        reset = await ConversationLifecycle(db).request_reset(
            owner, annex, operation_id=uuid4(), expected_revision=0
        )

        # Reset: the chat shows nothing of it, the history gives its words back, under
        # the name of the discussion that is still there.
        assert await _found(db, owner) == [
            ("assistant", _ANSWER_AS_WORDS, False, ConversationKind.SECONDARY, "Workshop"),
            ("user", _ASKED, False, ConversationKind.SECONDARY, "Workshop"),
        ]
        # The model no longer reads it there: the turn recalls it, in that very discussion.
        assert await _recalled(db, owner, on_screen=annex) == [(_ASKED, _ANSWER_AS_WORDS)]
        around = await read_around(db, owner, asked.id, span=2)
        assert around is not None
        assert [hit.content for hit in around.hits] == [_ASKED, _ANSWER_AS_WORDS]

        await ConversationLifecycle(db).request_delete(
            owner, annex, operation_id=uuid4(), expected_revision=reset.new_revision
        )

        # Deleted: its title left with it, what was said did not.
        assert await _found(db, owner) == [
            ("assistant", _ANSWER_AS_WORDS, False, None, None),
            ("user", _ASKED, False, None, None),
        ]
        assert await _recalled(db, owner, on_screen=None) == [(_ASKED, _ANSWER_AS_WORDS)]

        assert await erase_exchanges(db, owner) == 2
        await db.commit()

        # Emptied by the person: nothing is found, nothing is recalled.
        assert await _found(db, owner) == []
        assert await _recalled(db, owner, on_screen=None) == []
