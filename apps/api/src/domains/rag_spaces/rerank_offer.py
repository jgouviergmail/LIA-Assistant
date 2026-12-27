"""What a search offers a reranking, and the order it serves back.

The search's side of the passage reranking (``jev_rerank``; ADR-325 and ADR-242 amendments
2026-12-21 and 2026-12-24): whether a usage asks at all, the candidates the search read
beside the passages it admitted, the road each passage declares it came by, and the order
the search then serves. Nothing here reads the database: the reads belong to the search's
snapshot (``retrieval``), which hands their results over.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from itertools import zip_longest
from uuid import UUID

from src.core.constants import RAG_DOCUMENT_CANDIDATES, RAG_LEXICAL_CANDIDATES
from src.domains.rag_spaces.jev_rerank import (
    CandidateRoad,
    RerankCandidate,
    RerankPlan,
    rerank_or_observe,
    rerank_plan,
)
from src.domains.rag_spaces.retrieved_context import RAGRetrievedChunk


@dataclass(frozen=True, slots=True)
class Beside:
    """The candidates a search read beside the passages it admitted; none unless a
    reranking asks.

    No semantic gate admitted them: they are offered to a reranking and never served in
    the shipped order.

    Attributes:
        lexical: The lexical best of the scope the semantic search did not admit, in the
            lexical order.
        documents: The nearest passages of the first documents the search admitted that it
            does not hold yet, each document in turn.
    """

    lexical: tuple[RAGRetrievedChunk, ...] = ()
    documents: tuple[RAGRetrievedChunk, ...] = ()


def _in_turn(
    parts: Sequence[Sequence[RAGRetrievedChunk]], keep: int
) -> tuple[RAGRetrievedChunk, ...]:
    """The first of each part, then the second of each, ``keep`` at most."""
    taken = [chunk for place in zip_longest(*parts) for chunk in place if chunk is not None]
    return tuple(taken[:keep])


def merged(parts: Sequence[Beside]) -> Beside:
    """Several generations' candidates as one offer: on each road, each generation's in turn.

    A space may serve more than one embedding generation, each with its own candidates; a
    reranking is offered as many of them in all as for one, so a second generation never
    takes more places in its request.

    Args:
        parts: Each generation's candidates, best first on each road.

    Returns:
        The search's candidates.
    """
    return Beside(
        lexical=_in_turn([part.lexical for part in parts], RAG_LEXICAL_CANDIDATES),
        documents=_in_turn([part.documents for part in parts], RAG_DOCUMENT_CANDIDATES),
    )


async def search_rerank_plan(user_id: UUID | None, system_only: bool) -> RerankPlan | None:
    """The reranking usages' snapshots for this search; none for the system spaces."""
    if system_only or user_id is None:
        return None
    return await rerank_plan()


def reranking_asks(plan: RerankPlan | None) -> bool:
    """Whether a usage asks for this search: only then does it read candidates beside its
    pool."""
    return plan is not None and plan.wanted


def candidates_of(shipped: Sequence[RAGRetrievedChunk], beside: Beside) -> list[RerankCandidate]:
    """Each passage offered to a reranking, declaring the road it came by.

    Args:
        shipped: The passages the search admitted, in the shipped order.
        beside: The candidates it read beside them.

    Returns:
        One candidate a passage, its rank its place on its own road, from one.
    """
    roads = (
        (CandidateRoad.ADMITTED, shipped),
        (CandidateRoad.LEXICAL, beside.lexical),
        (CandidateRoad.DOCUMENT, beside.documents),
    )
    return [
        RerankCandidate(chunk_id=chunk.chunk_id, text=chunk.content, rank=rank, road=road)
        for road, chunks in roads
        for rank, chunk in enumerate(chunks, start=1)
        if chunk.chunk_id
    ]


async def ordered(
    plan: RerankPlan | None,
    user_id: UUID | None,
    run_id: str | None,
    query: str,
    shipped: list[RAGRetrievedChunk],
    beside: Beside,
    limit: int,
    *,
    unasked: bool,
) -> list[RAGRetrievedChunk]:
    """The passages to serve, best first: the shipped order, or a reranking's.

    ``unasked`` is the search's own declaration, which decides whether that reranking may
    leave an admitted passage out (``jev_rerank.read_rerank``).

    Args:
        plan: The usages' snapshots; None for a search that is never reranked.
        user_id: The person searching.
        run_id: The turn's run, when the caller names one.
        query: The question.
        shipped: The passages admitted, in the shipped order.
        beside: The candidates read beside them.
        limit: How many passages the search serves.
        unasked: Whether the passages are added to a message that asked for nothing.

    Returns:
        The passages in the order to serve, before the limit.
    """
    offered = [*shipped, *beside.lexical, *beside.documents]
    if (
        plan is None
        or not plan.wanted
        or user_id is None
        or any(chunk.chunk_id is None for chunk in offered)
    ):
        return shipped
    by_id = {chunk.chunk_id: chunk for chunk in offered if chunk.chunk_id}
    order = await rerank_or_observe(
        plan,
        user_id=user_id,
        run_id=run_id,
        question=query,
        candidates=candidates_of(shipped, beside),
        shipped=[chunk.chunk_id for chunk in shipped if chunk.chunk_id],
        limit=limit,
        unasked=unasked,
    )
    return [by_id[identity] for identity in order if identity in by_id]


def matched_count(shipped: Sequence[RAGRetrievedChunk], served: Sequence[RAGRetrievedChunk]) -> int:
    """How many passages a search matched: the ones it admitted, and the candidates read
    beside them that a reranking let in.

    Such a candidate, once served, takes the place of an admitted passage: counted on the
    admitted ones alone, a result that leaves some out would say it shows them all.

    Args:
        shipped: The passages admitted.
        served: The passages to serve, before the limit (``ordered``).

    Returns:
        The count a result states what it shows against (``coverage``).
    """
    admitted = {chunk.chunk_id for chunk in shipped}
    return len(shipped) + sum(chunk.chunk_id not in admitted for chunk in served)


def brought_by_documents(beside: Beside, returned: Sequence[RAGRetrievedChunk]) -> int:
    """How many of the passages a search returns only its document reading brought.

    That reading leaves out what the search already holds on another road
    (``document_candidates.nearest_in_documents``): each passage counted is one the result
    would lack without it, which says whether the reading earns its place.

    Args:
        beside: The candidates read beside the passages admitted.
        returned: The passages the search returns, its limit and text budget applied.

    Returns:
        The count the search's log line carries.
    """
    brought = {chunk.chunk_id for chunk in beside.documents}
    return sum(chunk.chunk_id in brought for chunk in returned)
