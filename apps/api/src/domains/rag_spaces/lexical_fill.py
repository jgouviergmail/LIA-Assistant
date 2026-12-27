"""Write the words of the passages stored before the lexical column existed.

ADR-242 amendment 2026-12-21. The migration that added ``rag_chunks.lexemes`` left it
NULL on every existing passage, on purpose (its docstring says why); the maintenance
tick calls this fill until nothing is pending. A new passage never needs it: the write
door writes its words (``RAGChunkRepository.bulk_create_chunks``).

Each batch reads pending passages through the partial index
``ix_rag_chunks_lexemes_pending`` in one short session, tokenizes them in a thread with
no session open (ADR-304), and writes them in a second short session, conditioned on
the passage still being pending: a passage deleted or written meanwhile is left as it is.
Like every row a scheduler consumes, the write locks what it writes in identifier order
with ``SKIP LOCKED``: a passage a deletion or a reindex holds is skipped, never waited
for, and stays pending for a later tick; a batch that writes nothing ends the run, so
the fill never spins on passages held elsewhere.
"""

from __future__ import annotations

import asyncio
import time
from collections.abc import Sequence
from uuid import UUID

import structlog
from sqlalchemy import CursorResult, select, text

from src.domains.rag_spaces.lexical_terms import lexeme_literals
from src.domains.rag_spaces.models import RAGChunk
from src.infrastructure.database.session import get_db_context

logger = structlog.get_logger(__name__)

# One statement per batch, its count exact: the measured UPDATE FROM unnest (2026-12-18
# bench), restricted to the still-pending passages it could lock without waiting.
_WRITE_WORDS = text(
    "WITH words AS ("
    " SELECT * FROM unnest(CAST(:ids AS uuid[]), CAST(:literals AS text[])) AS w(id, lexemes)"
    "), held AS ("
    " SELECT chunk.id FROM rag_chunks AS chunk JOIN words ON words.id = chunk.id"
    " WHERE chunk.lexemes IS NULL ORDER BY chunk.id FOR UPDATE OF chunk SKIP LOCKED"
    ") "
    "UPDATE rag_chunks AS chunk SET lexemes = CAST(words.lexemes AS tsvector) "
    "FROM words JOIN held ON held.id = words.id WHERE chunk.id = words.id"
)


async def fill_pending_lexemes(*, batch_size: int, budget_seconds: float) -> int:
    """Write the words of pending passages, batch by batch, within a time budget.

    The budget is checked after each batch, so a call writes at least one batch
    when anything is pending; a batch that writes nothing (every passage it read
    is held by another transaction or gone) ends the call.

    Args:
        batch_size: Passages read and written per batch.
        budget_seconds: Time after which no new batch starts.

    Returns:
        The number of passages whose words were written.
    """
    started = time.monotonic()
    filled = batches = 0
    while True:
        pending = await _read_batch(batch_size)
        if not pending:
            break
        literals = await asyncio.to_thread(lexeme_literals, [content for _, content in pending])
        written = await _write_batch([chunk_id for chunk_id, _ in pending], literals)
        filled += written
        batches += 1
        if not written or time.monotonic() - started >= budget_seconds:
            break
    if filled:
        logger.info(
            "rag_lexemes_filled",
            filled=filled,
            batches=batches,
            duration_ms=round((time.monotonic() - started) * 1000),
        )
    return filled


async def _read_batch(batch_size: int) -> list[tuple[UUID, str]]:
    """Read the next pending passages, in identifier order, in a short session."""
    async with get_db_context() as db:
        rows = await db.execute(
            select(RAGChunk.id, RAGChunk.content)
            .where(RAGChunk.lexemes.is_(None))
            .order_by(RAGChunk.id)
            .limit(batch_size)
        )
        return [(chunk_id, content) for chunk_id, content in rows.all()]


async def _write_batch(ids: Sequence[UUID], literals: Sequence[str]) -> int:
    """Write the words of the passages still pending and free; return how many were written."""
    async with get_db_context() as db:
        result = await db.execute(_WRITE_WORDS, {"ids": list(ids), "literals": list(literals)})
        return result.rowcount if isinstance(result, CursorResult) else 0
