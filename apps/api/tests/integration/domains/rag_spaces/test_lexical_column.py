"""The passage's words column (ADR-242 amendment 2026-12-21).

PostgreSQL stores exactly the terms the application's tokenizer wrote: the
literal must read back as the lexemes themselves, and a passage without a word
holds the EMPTY vector, which the maintenance fill must not take for pending.
"""

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from src.domains.rag_spaces.lexical_terms import tsquery_literal, tsvector_literal
from src.domains.rag_spaces.repository import RAGChunkRepository
from src.domains.users.models import User
from tests.helpers.rag_passages import build_passages, seed_document, seed_passages

pytestmark = pytest.mark.integration


@pytest.mark.parametrize(
    "terms",
    [("az4471", "contrat", "l'avenant", "谷歌", "a\\b"), ()],
    ids=["quotes-backslash-cjk", "no-term"],
)
async def test_a_literal_reads_back_as_the_array_postgresql_would_build(
    db_session: AsyncSession, terms: tuple[str, ...]
) -> None:
    same = await db_session.scalar(
        text("SELECT CAST(:lit AS tsvector) = array_to_tsvector(CAST(:arr AS text[]))"),
        {"lit": tsvector_literal(terms), "arr": list(terms)},
    )
    assert same is True


async def test_a_row_without_terms_is_pending_and_a_filled_one_is_not(
    db_session: AsyncSession, test_user: User
) -> None:
    document = await seed_document(db_session, test_user.id)
    pending, _wordless = await seed_passages(
        db_session, document, ["Pending passage", "?!"], lexemes=[None, ""]
    )
    rows = await db_session.scalars(
        text("SELECT id FROM rag_chunks WHERE document_id = :document AND lexemes IS NULL"),
        {"document": document.id},
    )
    assert rows.all() == [pending.id]


async def test_bulk_created_chunks_carry_their_terms(
    db_session: AsyncSession, test_user: User
) -> None:
    document = await seed_document(db_session, test_user.id)
    chunks = build_passages(document, ["Le contrat AZ4471 de l'avenant", "Another passage"])
    await RAGChunkRepository(db_session).bulk_create_chunks(chunks)
    found = await db_session.scalars(
        text(
            "SELECT id FROM rag_chunks WHERE document_id = :document "
            "AND lexemes @@ CAST(:query AS tsquery)"
        ),
        {"document": document.id, "query": tsquery_literal(["avenant"])},
    )
    assert found.all() == [chunks[0].id]


async def test_a_chunk_without_a_word_gets_an_empty_vector_not_null(
    db_session: AsyncSession, test_user: User
) -> None:
    """NULL is what the fill selects: a wordless passage written NULL would be read forever."""
    document = await seed_document(db_session, test_user.id)
    chunks = build_passages(document, ["?! …"])
    await RAGChunkRepository(db_session).bulk_create_chunks(chunks)
    empty = await db_session.scalar(
        text("SELECT lexemes = CAST('' AS tsvector) FROM rag_chunks WHERE id = :chunk"),
        {"chunk": chunks[0].id},
    )
    assert empty is True
