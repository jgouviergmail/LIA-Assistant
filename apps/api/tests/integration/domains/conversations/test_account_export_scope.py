"""The streaming account export includes every discussion and no retired or foreign row."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from uuid import UUID, uuid4

import pytest
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from src.core.constants import EXCHANGE_HISTORY_VECTOR_DIMENSIONS
from src.core.conversation_target import ConversationKind
from src.domains.account_export import builder
from src.domains.conversations.exchange_history_models import ExchangeAuthor, ExchangeRecord
from src.domains.conversations.lifecycle import ConversationLifecycle
from src.domains.conversations.models import Conversation, ConversationMessage
from src.domains.memories.models import Memory
from tests.helpers.committed_users import commit_owner

pytestmark = pytest.mark.integration


async def test_export_pages_all_discussions_and_never_recreates_retired_messages(
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Exercise the actual server cursor across a partition boundary, then reset one source."""
    owner = await commit_owner(async_engine, committed_user_ids)
    foreign = await commit_owner(async_engine, committed_user_ids)
    targets = [owner, uuid4(), uuid4()]
    async with AsyncSession(async_engine) as db:
        for identity in [*targets, foreign]:
            db.add(
                Conversation(
                    id=identity,
                    user_id=foreign if identity == foreign else owner,
                    kind=(
                        ConversationKind.MAIN
                        if identity in (owner, foreign)
                        else ConversationKind.SECONDARY
                    ),
                    runtime_id=uuid4(),
                    title="Fictional export discussion",
                )
            )
        await db.flush()
        for identity in [*targets, foreign]:
            for index in range(31):
                db.add(
                    ConversationMessage(
                        conversation_id=identity,
                        role="user" if index % 2 == 0 else "assistant",
                        content=f"Fictional export row {index}",
                        hidden=index == 0,
                    )
                )
        await db.commit()

    @asynccontextmanager
    async def session() -> AsyncIterator[AsyncSession]:
        async with AsyncSession(async_engine) as db:
            yield db

    monkeypatch.setattr(builder, "get_db_context", session)
    before = [row async for row in builder._iter_table_rows("conversation_messages", owner)]
    assert len(before) == 93
    assert {row["conversation_id"] for row in before} == set(targets)
    assert sum(row["hidden"] is True for row in before) == 3

    async with AsyncSession(async_engine) as db:
        await ConversationLifecycle(db).request_reset(
            owner, targets[1], operation_id=uuid4(), expected_revision=0
        )
    after = [row async for row in builder._iter_table_rows("conversation_messages", owner)]
    assert len(after) == 62
    assert {row["id"] for row in after} == {
        row["id"] for row in before if row["conversation_id"] != targets[1]
    }


async def test_export_carries_the_words_of_a_memory_and_an_exchange_never_their_vectors(
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A vector is derived from words the row already exports: the cursor never reads it."""
    owner = await commit_owner(async_engine, committed_user_ids)
    vector = [0.0] * EXCHANGE_HISTORY_VECTOR_DIMENSIONS
    vector[0] = 1.0
    async with AsyncSession(async_engine) as db:
        db.add(
            Memory(
                user_id=owner,
                content="Prefers the morning train",
                category="preference",
                embedding=vector,
                keyword_embedding=vector,
            )
        )
        db.add(
            ExchangeRecord(
                user_id=owner,
                message_id=uuid4(),
                conversation_id=owner,
                run_id="run-export",
                author=ExchangeAuthor.PERSON,
                words="Which train tomorrow?",
                written_at=datetime(2026, 11, 3, 8, 0, tzinfo=UTC),
                embedding=vector,
            )
        )
        await db.commit()

    @asynccontextmanager
    async def session() -> AsyncIterator[AsyncSession]:
        async with AsyncSession(async_engine) as db:
            yield db

    monkeypatch.setattr(builder, "get_db_context", session)
    (memory,) = [row async for row in builder._iter_table_rows("memories", owner)]
    (exchange,) = [row async for row in builder._iter_table_rows("exchange_history", owner)]

    assert memory["content"] == "Prefers the morning train"
    assert exchange["words"] == "Which train tomorrow?"
    assert not {"embedding", "keyword_embedding"} & set(memory)
    assert "embedding" not in exchange
