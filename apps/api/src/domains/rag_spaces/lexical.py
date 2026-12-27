"""The lexical road of RAG retrieval: rare words of the question, counted in the database.

ADR-242 amendment 2026-12-21. A passage stores the words the application's tokenizer
reads in it (``rag_chunks.lexemes``); a search counts them in SQL, in the caller's
snapshot, inside ONE owner's spaces of ONE embedding generation (the scope). A word is
rare when at most ``max(ceil(RAG_LEXICAL_RARE_SHARE × N), RAG_LEXICAL_RARE_FLOOR)`` of the
scope's N passages hold it; a passage's score is the sum of the inverse document
frequencies of the rare words it holds. A passage whose words are not written yet is
neither counted nor scored. The query forms are the measured ones: one capped count per
term, then one CASE sum filtered by the OR of the rare words (2026-12-18 bench; the form
joining every term in one statement took more than a second per question).
"""

import functools
import math
import operator
from collections.abc import Collection
from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import ColumnElement, Float, case, cast, func, literal, literal_column, select
from sqlalchemy.dialects.postgresql import TSQUERY
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.constants import RAG_LEXICAL_RARE_FLOOR, RAG_LEXICAL_RARE_SHARE
from src.domains.rag_spaces.lexical_terms import query_terms, tsquery_literal
from src.domains.rag_spaces.models import RAGChunk


@dataclass(frozen=True, slots=True)
class LexicalScope:
    """Where the lexical road counts and scores: one owner's spaces of one generation.

    Attributes:
        user_id: The account, or None for the system spaces.
        space_ids: The spaces searched.
        model: The embedding model of the generation.
        dimensions: Set only when the model's name alone does not designate the
            generation (two dimensions stored under one name): the predicate reads
            every vector of the scope, so it is never written when not needed.
    """

    user_id: UUID | None
    space_ids: tuple[UUID, ...]
    model: str
    dimensions: int | None


@dataclass(frozen=True, slots=True)
class LexicalScores:
    """What the lexical road found for one question in one scope.

    Attributes:
        bonuses: Each candidate holding a rare word, its score divided by the best
            score of the scope, in (0, 1].
        best: The best passages of the scope, best first, ties in identifier order.
    """

    bonuses: dict[UUID, float]
    best: tuple[UUID, ...]


async def score_lexical(
    db: AsyncSession,
    scope: LexicalScope,
    query: str,
    candidate_ids: Collection[UUID],
    *,
    keep: int,
) -> LexicalScores:
    """Score a question's rare words in a scope, in the caller's snapshot.

    Args:
        db: The caller's session; nothing is committed here.
        scope: The owner's spaces of one generation.
        query: The question.
        candidate_ids: The passages a bonus is computed for.
        keep: How many best passages of the scope to return, at least one.

    Returns:
        The candidates' bonuses and the scope's best passages; empty when the
        question holds no word that is rare in the scope.

    Raises:
        ValueError: When ``keep`` is below one.
    """
    if keep < 1:
        raise ValueError("keep must be at least one")
    terms = query_terms(query)
    if not terms or not scope.space_ids:
        return LexicalScores(bonuses={}, best=())
    in_scope = _in_scope(scope)
    passages = int(await db.scalar(select(func.count(RAGChunk.lexemes)).where(*in_scope)) or 0)
    if not passages:
        return LexicalScores(bonuses={}, best=())
    cap = rare_cap(passages)
    weights: dict[str, float] = {}
    for term in terms:
        holding = await _capped_count(db, in_scope, term, cap)
        if 1 <= holding <= cap:
            weights[term] = rare_weight(passages, holding)
    if not weights:
        return LexicalScores(bonuses={}, best=())
    score = _score(weights).label("score")
    any_rare = _holds(tsquery_literal(weights))
    best = (
        await db.execute(
            select(RAGChunk.id, score)
            .where(*in_scope, any_rare)
            .order_by(score.desc(), RAGChunk.id)
            .limit(keep)
        )
    ).all()
    if not best:
        return LexicalScores(bonuses={}, best=())
    top = float(best[0][1])
    bonuses: dict[UUID, float] = {}
    if candidate_ids:
        rows = await db.execute(
            select(RAGChunk.id, score).where(
                *in_scope, any_rare, RAGChunk.id.in_(list(candidate_ids))
            )
        )
        bonuses = {chunk_id: float(value) / top for chunk_id, value in rows.all()}
    return LexicalScores(bonuses=bonuses, best=tuple(chunk_id for chunk_id, _ in best))


def rare_cap(passages: int) -> int:
    """How many of a scope's passages may hold a word that still counts as rare.

    Args:
        passages: The passages of the scope whose words are written.

    Returns:
        ``max(ceil(passages × RAG_LEXICAL_RARE_SHARE), RAG_LEXICAL_RARE_FLOOR)``; the
        retrieval bench (``scripts/rag_bench/pairs.py``) reads the same cut.
    """
    return max(math.ceil(passages * RAG_LEXICAL_RARE_SHARE), RAG_LEXICAL_RARE_FLOOR)


def rare_weight(passages: int, holding: int) -> float:
    """The inverse document frequency of a rare word held by ``holding`` of ``passages``.

    Args:
        passages: The passages of the scope.
        holding: How many of them hold the word (at least one, at most the cap).

    Returns:
        ``ln((passages − holding + 0.5) / (holding + 0.5) + 1)``, always positive.
    """
    return math.log((passages - holding + 0.5) / (holding + 0.5) + 1)


def _in_scope(scope: LexicalScope) -> list[ColumnElement[bool]]:
    """The owner, the spaces, the generation; the dimension only when it is ambiguous."""
    owner = (
        RAGChunk.user_id.is_(None) if scope.user_id is None else RAGChunk.user_id == scope.user_id
    )
    conditions = [
        owner,
        RAGChunk.space_id.in_(scope.space_ids),
        RAGChunk.embedding_model == scope.model,
    ]
    if scope.dimensions is not None:
        conditions.append(func.vector_dims(RAGChunk.embedding) == scope.dimensions)
    return conditions


def _holds(tsquery: str) -> ColumnElement[bool]:
    """A passage holds the words of a ``tsquery`` literal (GIN ``ix_rag_chunks_lexemes``)."""
    return RAGChunk.lexemes.bool_op("@@")(cast(literal(tsquery), TSQUERY))


async def _capped_count(
    db: AsyncSession, in_scope: list[ColumnElement[bool]], term: str, cap: int
) -> int:
    """How many passages of the scope hold a term, counted up to one past the cap."""
    holding = (
        select(literal_column("1"))
        .where(*in_scope, _holds(tsquery_literal([term])))
        .limit(cap + 1)
        .subquery()
    )
    return int(await db.scalar(select(func.count()).select_from(holding)) or 0)


def _score(weights: dict[str, float]) -> ColumnElement[float]:
    """The sum of the weights of the rare words a passage holds."""
    parts: list[ColumnElement[float]] = [
        case((_holds(tsquery_literal([term])), literal(weight, Float)), else_=literal(0.0, Float))
        for term, weight in weights.items()
    ]
    return functools.reduce(operator.add, parts)
