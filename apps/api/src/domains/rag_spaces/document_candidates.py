"""The nearest passages of the documents a search already found, offered to a reranking.

Plan 2026-12-24, lot 1 (ADR-242 and ADR-325 amendments 2026-12-24). A question that names
its document is often answered by a passage the semantic search ranks far in the corpus
and near within its document: the search admits the document's opening, the reranking
never sees the passage that holds the answer. Measured on the repository's frozen bench
(2026-12-24, 374 questions with an answer, a search of ten passages): the right passage is
among the ones ONE request judges for 335 questions with these candidates, against 323
with the whole admitted pool and 307 before; on 90 questions written after the bench was
frozen, served for 84 against 76, none lost.

When a reranking asks, the search reads, for the first documents of the passages it
admitted, their passages nearest to the question that it does not hold yet. They are
candidates and nothing more: no semantic gate admitted them, so the reranking's floor is
their only door into a result (``jev_rerank``), asked for or not.
"""

from __future__ import annotations

from collections.abc import Collection, Iterable, Sequence
from uuid import UUID

from pgvector.sqlalchemy import Vector
from sqlalchemy import cast, func, literal_column, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import defer

from src.domains.rag_spaces.models import RAGChunk


def best_documents(documents: Iterable[str | None], keep: int) -> list[str]:
    """The first documents of the passages a search admitted.

    Args:
        documents: Each admitted passage's document, the nearest passage first; None for
            a passage that names none, which takes no place.
        keep: How many documents to name at most.

    Returns:
        Each document once, in the order its first passage stands.
    """
    return list(dict.fromkeys(document for document in documents if document))[:keep]


async def nearest_in_documents(
    db: AsyncSession,
    *,
    user_id: UUID | None,
    space_ids: Sequence[UUID],
    documents: Sequence[UUID],
    vector: Sequence[float],
    model: str,
    held: Collection[UUID],
    per_document: int,
) -> list[tuple[RAGChunk, float]]:
    """Each document's passages nearest to the question that the search does not hold.

    The semantic search's own predicates (``RAGChunkRepository.search_by_similarity``):
    the owner, the spaces searched, the generation the question was embedded for. Each
    document's passages are ranked exactly — the ordering is no index's, so no bounded
    scan decides how many come back —, ties by the identifier. One statement, in the
    caller's snapshot; nothing is committed here. Measured 2026-12-24 on the development
    database: 16 ms for a document of 734 passages, its passages read without their
    vector, as the search's other reads are.

    Args:
        db: The caller's session.
        user_id: The account, or None for the passages no account owns.
        space_ids: The spaces the search reads.
        documents: The documents to read, in the order their passages are wanted.
        vector: The question's vector in that generation.
        model: The generation's embedding model.
        held: The passages the search already holds; never returned.
        per_document: How many passages of each document at most.

    Returns:
        ``(passage, similarity)`` with the similarity in [0, 1]: the documents in the
        order given, each one's passages nearest first.
    """
    if not documents or not space_ids or per_document < 1:
        return []
    dimensions = len(vector)
    distance = cast(RAGChunk.embedding, Vector(dimensions)).cosine_distance(list(vector))
    owner = RAGChunk.user_id.is_(None) if user_id is None else RAGChunk.user_id == user_id
    # ``+ 0`` keeps the approximate index out of the ordering, as the semantic search's
    # exact form does: its filters apply after a bounded scan, which may return too few.
    # PostgreSQL 16 orders no window by it; from 17 an index may give the head of an
    # ordering and leave the ties to an incremental sort.
    exact = distance + 0
    ranked = (
        select(
            RAGChunk.id.label("id"),
            distance.label("distance"),
            func.row_number()
            .over(partition_by=RAGChunk.document_id, order_by=(exact, RAGChunk.id))
            .label("place"),
        )
        .where(
            owner,
            RAGChunk.space_id.in_(list(space_ids)),
            RAGChunk.embedding_model == model,
            func.vector_dims(RAGChunk.embedding) == literal_column(str(dimensions)),
            RAGChunk.document_id.in_(list(documents)),
            RAGChunk.id.not_in(list(held)),
        )
        .subquery()
    )
    rows = (
        await db.execute(
            select(RAGChunk, ranked.c.distance, ranked.c.place)
            .options(defer(RAGChunk.embedding, raiseload=True))
            .join(ranked, ranked.c.id == RAGChunk.id)
            .where(ranked.c.place <= per_document)
        )
    ).all()
    turn = {document: place for place, document in enumerate(documents)}
    rows = sorted(rows, key=lambda row: (turn[row[0].document_id], row[2]))
    return [(row[0], max(0.0, 1.0 - float(row[1]))) for row in rows]
