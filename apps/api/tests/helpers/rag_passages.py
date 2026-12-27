"""Seed spaces, documents and passages for the database tests of RAG retrieval.

Every helper flushes and none commits: the caller owns the transaction, so the
rolled-back ``db_session`` of the integration suite undoes everything.
"""

from __future__ import annotations

from collections.abc import Sequence
from uuid import UUID, uuid4

from sqlalchemy.ext.asyncio import AsyncSession

from src.domains.rag_spaces.models import RAGChunk, RAGDocument, RAGDocumentStatus, RAGSpace

SYNTHETIC_MODEL = "synthetic-lexical-embedding"
SYNTHETIC_VECTOR: tuple[float, ...] = (1.0, 0.0, 0.0)


async def seed_document(
    db: AsyncSession, owner: UUID | None, *, space_id: UUID | None = None
) -> RAGDocument:
    """Create a ready document, in a new space unless one is named.

    Args:
        db: The test's session.
        owner: The account, or None for a system space.
        space_id: An existing space to put the document in.

    Returns:
        The flushed document.
    """
    if space_id is None:
        space = RAGSpace(
            user_id=owner,
            name=f"Synthetic lexical corpus {uuid4().hex[:8]}",
            is_system=owner is None,
        )
        db.add(space)
        await db.flush()
        space_id = space.id
    document = RAGDocument(
        user_id=owner,
        space_id=space_id,
        filename="synthetic.txt",
        original_filename="synthetic.txt",
        file_size=16,
        content_type="text/plain",
        status=RAGDocumentStatus.READY,
        embedding_model=SYNTHETIC_MODEL,
    )
    db.add(document)
    await db.flush()
    return document


def build_passages(
    document: RAGDocument,
    contents: Sequence[str],
    *,
    model: str = SYNTHETIC_MODEL,
    vector: Sequence[float] = SYNTHETIC_VECTOR,
) -> list[RAGChunk]:
    """Build one unsaved passage per content, as the write door receives them.

    Args:
        document: The parent document.
        contents: The passages' texts, in chunk order.
        model: The embedding model the passages are filed under.
        vector: The vector every passage carries.

    Returns:
        The passages, words not set.
    """
    return [
        RAGChunk(
            document_id=document.id,
            space_id=document.space_id,
            user_id=document.user_id,
            chunk_index=index,
            content=content,
            embedding=list(vector),
            embedding_model=model,
        )
        for index, content in enumerate(contents)
    ]


async def seed_passages(
    db: AsyncSession,
    document: RAGDocument,
    contents: Sequence[str],
    *,
    lexemes: Sequence[str | None] | None = None,
    model: str = SYNTHETIC_MODEL,
    vector: Sequence[float] = SYNTHETIC_VECTOR,
) -> list[RAGChunk]:
    """Store passages directly, words given or left pending (as before the column).

    Args:
        db: The test's session.
        document: The parent document.
        contents: The passages' texts, in chunk order.
        lexemes: Each passage's ``tsvector`` literal, None for a pending one;
            omitted, every passage is pending.
        model: The embedding model the passages are filed under.
        vector: The vector every passage carries.

    Returns:
        The flushed passages, in the order given.
    """
    chunks = build_passages(document, contents, model=model, vector=vector)
    words = list(lexemes) if lexemes is not None else [None] * len(contents)
    for chunk, literal in zip(chunks, words, strict=True):
        chunk.lexemes = literal
    db.add_all(chunks)
    await db.flush()
    return chunks
