"""The maintenance writes the words of the passages stored before the column existed.

ADR-242 amendment 2026-12-21: the migration adds an empty column and never fills it
(every migration runs in one transaction, inside the container's start budget). The
fill reads pending passages by the partial index, writes their words in short
sessions, and never overwrites a passage whose words another writer set meanwhile.
Like every row a scheduler consumes, a passage another transaction holds is
skipped, never waited for.
"""

import asyncio
import time
from collections.abc import Awaitable, Callable, Sequence
from uuid import UUID

import pytest
import structlog
from sqlalchemy import delete, func, select, text, update
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from src.domains.rag_spaces import lexical_fill
from src.domains.rag_spaces.lexical_fill import fill_pending_lexemes
from src.domains.rag_spaces.lexical_terms import tsquery_literal, tsvector_literal
from src.domains.rag_spaces.models import RAGChunk
from tests.helpers.committed_users import commit_owner
from tests.helpers.rag_passages import seed_document, seed_passages

pytestmark = pytest.mark.integration

_PENDING = 1203
_BATCH = 500


async def _seed_pending(
    engine: AsyncEngine, identities: list[UUID], contents: Sequence[str]
) -> UUID:
    """Commit a document whose passages were stored before the column (words NULL)."""
    # Another test may have left committed passages pending: the counts below are this
    # document's alone only once the shared test database holds nothing else to fill.
    await fill_pending_lexemes(batch_size=_BATCH, budget_seconds=60)
    owner = await commit_owner(engine, identities)
    async with AsyncSession(engine) as db:
        document = await seed_document(db, owner)
        await seed_passages(db, document, contents)
        document_id = document.id
        await db.commit()
    return document_id


async def _pending(engine: AsyncEngine, document_id: UUID) -> int:
    async with AsyncSession(engine) as db:
        count = await db.scalar(
            select(func.count())
            .select_from(RAGChunk)
            .where(RAGChunk.document_id == document_id, RAGChunk.lexemes.is_(None))
        )
        return int(count or 0)


async def _matching(engine: AsyncEngine, document_id: UUID, term: str) -> list[str]:
    async with AsyncSession(engine) as db:
        rows = await db.scalars(
            text(
                "SELECT content FROM rag_chunks WHERE document_id = :document "
                "AND lexemes @@ CAST(:query AS tsquery) ORDER BY chunk_index"
            ),
            {"document": document_id, "query": tsquery_literal([term])},
        )
        return list(rows.all())


def _contents() -> list[str]:
    return [f"Passage {index} quotes the contract AZ{index:04d}" for index in range(_PENDING)]


async def test_fills_every_pending_row_by_batches(
    async_engine: AsyncEngine, committed_user_ids: list[UUID]
) -> None:
    document_id = await _seed_pending(async_engine, committed_user_ids, _contents())

    with structlog.testing.capture_logs() as logs:
        filled = await fill_pending_lexemes(batch_size=_BATCH, budget_seconds=60)

    assert filled == _PENDING
    assert await _pending(async_engine, document_id) == 0
    assert await _matching(async_engine, document_id, "az0042") == [
        "Passage 42 quotes the contract AZ0042"
    ]
    events = [log for log in logs if log["event"] == "rag_lexemes_filled"]
    assert len(events) == 1
    assert events[0]["filled"] == _PENDING and events[0]["batches"] == 3
    assert isinstance(events[0]["duration_ms"], int)


async def test_a_second_pass_finds_nothing_and_says_nothing(
    async_engine: AsyncEngine, committed_user_ids: list[UUID]
) -> None:
    await _seed_pending(async_engine, committed_user_ids, _contents())
    await fill_pending_lexemes(batch_size=_BATCH, budget_seconds=60)

    with structlog.testing.capture_logs() as logs:
        filled = await fill_pending_lexemes(batch_size=_BATCH, budget_seconds=60)

    assert filled == 0
    assert not [log for log in logs if log["event"] == "rag_lexemes_filled"]


async def test_a_spent_budget_stops_after_one_batch(
    async_engine: AsyncEngine, committed_user_ids: list[UUID]
) -> None:
    document_id = await _seed_pending(async_engine, committed_user_ids, _contents())

    assert await fill_pending_lexemes(batch_size=_BATCH, budget_seconds=0) == _BATCH
    assert await _pending(async_engine, document_id) == _PENDING - _BATCH


async def test_a_row_deleted_or_filled_meanwhile_is_left_alone(
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    contents = ["First passage", "Second passage", "Third passage"]
    document_id = await _seed_pending(async_engine, committed_user_ids, contents)
    async with AsyncSession(async_engine) as db:
        first, second, _third = (
            await db.scalars(
                select(RAGChunk.id)
                .where(RAGChunk.document_id == document_id)
                .order_by(RAGChunk.chunk_index)
            )
        ).all()
    written_meanwhile = tsvector_literal(["written", "meanwhile"])
    real_write: Callable[[Sequence[UUID], Sequence[str]], Awaitable[int]] = (
        lexical_fill._write_batch
    )

    async def write_after_a_concurrent_change(ids: Sequence[UUID], literals: Sequence[str]) -> int:
        async with AsyncSession(async_engine) as other:
            await other.execute(delete(RAGChunk).where(RAGChunk.id == first))
            await other.execute(
                update(RAGChunk).where(RAGChunk.id == second).values(lexemes=written_meanwhile)
            )
            await other.commit()
        return await real_write(ids, literals)

    monkeypatch.setattr(lexical_fill, "_write_batch", write_after_a_concurrent_change)

    assert await fill_pending_lexemes(batch_size=_BATCH, budget_seconds=60) == 1
    assert await _pending(async_engine, document_id) == 0
    assert await _matching(async_engine, document_id, "meanwhile") == ["Second passage"]
    assert await _matching(async_engine, document_id, "third") == ["Third passage"]


async def test_a_row_another_transaction_holds_is_skipped_then_written(
    async_engine: AsyncEngine, committed_user_ids: list[UUID]
) -> None:
    """A deletion or a reindex holding a passage costs the fill no wait and no spin.

    The held passage stays pending: the fill writes the others, stops instead of
    reading the same passage again until its budget runs out, and the next fill,
    once the passage is released, writes it.
    """
    document_id = await _seed_pending(
        async_engine, committed_user_ids, ["First passage", "Second passage"]
    )
    async with AsyncSession(async_engine) as holder:
        first = (
            await holder.scalars(
                select(RAGChunk.id)
                .where(RAGChunk.document_id == document_id)
                .order_by(RAGChunk.chunk_index)
            )
        ).first()
        await holder.execute(select(RAGChunk.id).where(RAGChunk.id == first).with_for_update())
        started = time.monotonic()
        filled = await asyncio.wait_for(
            fill_pending_lexemes(batch_size=_BATCH, budget_seconds=60), timeout=20
        )
        elapsed = time.monotonic() - started
        await holder.rollback()

    assert filled == 1
    assert elapsed < 5
    assert await _pending(async_engine, document_id) == 1
    assert await fill_pending_lexemes(batch_size=_BATCH, budget_seconds=60) == 1
    assert await _pending(async_engine, document_id) == 0


async def test_every_script_reads_back_as_its_terms(
    async_engine: AsyncEngine, committed_user_ids: list[UUID]
) -> None:
    """A wordless passage is written too (the EMPTY vector): never selected again."""
    contents = [
        "L'école naïve de la façade",
        "Привет из Москвы",
        "مرحبا بالعالم",
        "如何连接我的谷歌日历",
        "under_score 😀 and a quote's end",
        "?! … 😀",
    ]
    document_id = await _seed_pending(async_engine, committed_user_ids, contents)

    assert await fill_pending_lexemes(batch_size=_BATCH, budget_seconds=60) == len(contents)
    assert await _pending(async_engine, document_id) == 0
    assert await fill_pending_lexemes(batch_size=_BATCH, budget_seconds=60) == 0

    for term, content in [
        ("école", contents[0]),
        ("москвы", contents[1]),
        ("بالعالم", contents[2]),
        ("谷歌", contents[3]),
        ("under_score", contents[4]),
        ("quote", contents[4]),
    ]:
        assert await _matching(async_engine, document_id, term) == [content]
