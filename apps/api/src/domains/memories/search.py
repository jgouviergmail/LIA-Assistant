"""Turning a LOOKUP into memories — the one door (ADR-313).

A lookup is a subject somebody asks about (« my dentist », « what do I drink »,
a person's name), never a line of chat. Several callers turned such a query into
memories, three different ways, and one of them did not search at all:

- the pre-planner reference resolution embedded the query itself;
- the 360° person recall went through the shared embedding cache;
- the phone's ``recall_memories`` lookup and the owner call's context handed
  their query to the chat's profile builder WITHOUT a vector — which then
  served the ten most RECENT memories whatever was asked (found 2026-09-24).

They now all come here. Two rules are load-bearing:

- the query is embedded as a KEY (``is_conversational=False``): the triviality
  patterns of chat lines collide with real names and short questions;
- the vector is computed BEFORE a session opens, and the session serves one
  query (ADR-304: no transaction held across a network call).

The embedding's cost is recorded by the embeddings wrapper into whatever
``TrackingContext`` is active — the chat turn, the routine run, the phone call
— so no caller hands tracking of its own.

A second read goes through this door (plan 2026-12-22): ``nearest_facts``, what a
turn's memory judge is offered — the facts a message's vector ranks, with no
similarity floor, for the judge and not a floor to say which ones matter. It takes
the vector the turn already computed for its message, and owns a short session too.
"""

from __future__ import annotations

from collections.abc import Collection
from typing import Final
from uuid import UUID

from src.domains.memories.models import Memory
from src.domains.memories.protection import FACT_CATEGORIES
from src.domains.memories.repository import MemoryRepository
from src.infrastructure.database.session import get_db_context
from src.infrastructure.llm.user_message_embedding import get_or_compute_embedding

#: The similarity of a fact a vector does not rank: nothing chose it.
_UNRANKED: Final = 0.0


async def embed_lookup(query: str, *, user_id: str | None = None) -> list[float] | None:
    """The vector of a lookup query.

    Args:
        query: What is looked up — a subject, a name, a question.
        user_id: Owner, for logs.

    Returns:
        The vector, or None when none could be computed (empty query, provider
        failure) — which means « could not look », never « nothing matched ».
    """
    return await get_or_compute_embedding(message=query, user_id=user_id, is_conversational=False)


async def search_memories(
    user_id: UUID,
    query: str,
    *,
    limit: int,
    min_score: float,
    categories: Collection[str] | None = None,
) -> list[tuple[Memory, float]] | None:
    """The owner's live memories most relevant to a lookup.

    Args:
        user_id: Whose memories.
        query: What is looked up.
        limit: Most rows returned.
        min_score: Similarity floor (0.0-1.0).
        categories: Families to keep; None or empty keeps every family.

    Returns:
        ``(memory, similarity)`` pairs, best first — an empty list when the
        search ran and nothing matched, None when it could not run. The rows
        carry no vector: every reader of this door reads their text.
    """
    embedding = await embed_lookup(query, user_id=str(user_id))
    if not embedding:
        return None
    async with get_db_context() as db:
        return await MemoryRepository(db).search_by_relevance(
            user_id=user_id,
            query_embedding=embedding,
            limit=limit,
            min_score=min_score,
            categories=categories,
            with_vectors=False,
        )


async def nearest_facts(
    user_id: UUID, embedding: list[float], *, limit: int
) -> list[tuple[Memory, float]]:
    """The owner's live facts a vector ranks, nearest first, with no similarity floor.

    Facts alone: a directive is read whole at every turn through its own door
    (``memories/directives``, ADR-415), never offered to a judge. A fact the vector does
    not rank at all (a similarity of zero) is left out: served on such a read, it would
    count as recalled by a search that never chose it.

    Args:
        user_id: Whose facts.
        embedding: The vector to rank them by (the message's, already computed).
        limit: Most facts read.

    Returns:
        ``(fact, similarity)`` pairs, nearest first; none without a vector. The rows
        carry no vector, and the session that read them is closed.
    """
    if not embedding:
        return []
    async with get_db_context() as db:
        found = await MemoryRepository(db).search_by_relevance(
            user_id=user_id,
            query_embedding=embedding,
            limit=limit,
            min_score=_UNRANKED,
            categories=FACT_CATEGORIES,
            with_vectors=False,
        )
    return [(memory, similarity) for memory, similarity in found if similarity > _UNRANKED]


__all__ = ["embed_lookup", "nearest_facts", "search_memories"]
