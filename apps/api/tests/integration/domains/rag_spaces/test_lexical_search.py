"""The lexical road reads the passages' words in the database (ADR-242 amendment 2026-12-21).

A rare word of the question adds a bounded bonus: rare means present in at most
``max(ceil(5 % of the scope), 50)`` passages of the scope, so a small account keeps its
frequent words and a word in most passages weighs nothing. Every count stays inside
the owner's spaces of one embedding generation; a passage whose words are not written
yet is neither counted nor scored. Expected values below are derived by hand.
"""

import math
from collections.abc import Sequence
from typing import Any
from unittest.mock import AsyncMock
from uuid import UUID, uuid4

import pytest
from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from src.domains.llm_config.jev_settings import JevSnapshot
from src.domains.rag_spaces import jev_rerank, rerank_offer
from src.domains.rag_spaces.jev_rerank import RerankPlan
from src.domains.rag_spaces.lexical import LexicalScope, LexicalScores, score_lexical
from src.domains.rag_spaces.models import RAGChunk
from src.domains.rag_spaces.repository import RAGChunkRepository
from src.domains.rag_spaces.retrieval import retrieve_rag_context
from src.domains.users.models import User
from src.infrastructure.llm.decision_types import DecisionAttempt
from src.infrastructure.llm.typesafe_client import NoulAnswer
from tests.helpers.committed_users import commit_owner
from tests.helpers.rag_passages import (
    SYNTHETIC_MODEL,
    SYNTHETIC_VECTOR,
    build_passages,
    seed_document,
    seed_passages,
)

pytestmark = pytest.mark.integration

_NOTHING = LexicalScores(bonuses={}, best=())


async def _account(db: AsyncSession) -> UUID:
    account = User(
        email=f"lexical-{uuid4().hex[:12]}@example.test",
        full_name="Fictional second account",
        is_active=True,
        is_verified=True,
        is_superuser=False,
    )
    db.add(account)
    await db.flush()
    return account.id


async def _indexed(
    db: AsyncSession,
    owner: UUID | None,
    contents: Sequence[str],
    *,
    space_id: UUID | None = None,
    vector: Sequence[float] = SYNTHETIC_VECTOR,
) -> tuple[UUID, list[UUID]]:
    """Store passages through the write door, so each carries its words."""
    document = await seed_document(db, owner, space_id=space_id)
    chunks = build_passages(document, contents, vector=vector)
    await RAGChunkRepository(db).bulk_create_chunks(chunks)
    return document.space_id, [chunk.id for chunk in chunks]


def _scope(owner: UUID | None, *spaces: UUID, dimensions: int | None = None) -> LexicalScope:
    return LexicalScope(
        user_id=owner, space_ids=tuple(spaces), model=SYNTHETIC_MODEL, dimensions=dimensions
    )


def _idf(passages: int, holding: int) -> float:
    return math.log((passages - holding + 0.5) / (holding + 0.5) + 1)


async def test_another_account_is_never_read(db_session: AsyncSession, test_user: User) -> None:
    """Counted across accounts, « zeta » would be in 61 passages, past the floor of 50."""
    space, (zeta, alpha, _beta) = await _indexed(
        db_session, test_user.id, ["A zeta mention", "alpha", "beta"]
    )
    await _indexed(db_session, await _account(db_session), ["zeta everywhere"] * 60)

    scores = await score_lexical(
        db_session, _scope(test_user.id, space), "zeta", {zeta, alpha}, keep=5
    )

    assert scores == LexicalScores(bonuses={zeta: 1.0}, best=(zeta,))


async def test_a_word_beyond_the_cap_gives_nothing_and_one_at_the_cap_counts(
    db_session: AsyncSession, test_user: User
) -> None:
    """2,000 passages: the cap is ceil(5 % × 2,000) = 100."""
    contents = [
        f"filler{index}" + (" overcap" if index < 101 else " atcap" if index < 201 else "")
        for index in range(2000)
    ]
    space, ids = await _indexed(db_session, test_user.id, contents)
    over, at = ids[0], ids[101]

    scores = await score_lexical(
        db_session, _scope(test_user.id, space), "overcap atcap", {over, at}, keep=1
    )

    assert scores.bonuses == {at: 1.0}
    assert scores.best == (min(ids[101:201]),)


async def test_a_small_scope_keeps_its_frequent_words(
    db_session: AsyncSession, test_user: User
) -> None:
    """40 passages: 5 % is 2, the floor of 50 keeps a word held by 30 of them."""
    space, ids = await _indexed(
        db_session,
        test_user.id,
        [f"other{index}" + (" frequent" if index < 30 else "") for index in range(40)],
    )

    scores = await score_lexical(
        db_session, _scope(test_user.id, space), "frequent", {ids[0], ids[35]}, keep=1
    )

    assert scores.bonuses == {ids[0]: 1.0}


async def test_two_rare_words_outrank_one_and_ties_follow_the_id(
    db_session: AsyncSession, test_user: User
) -> None:
    fillers = [f"gamma{index}" for index in range(10)]
    space, (both, only_alpha, only_beta, *_) = await _indexed(
        db_session, test_user.id, ["alpha beta", "alpha", "beta", *fillers]
    )
    scope = _scope(test_user.id, space)

    ranked = await score_lexical(db_session, scope, "alpha beta", set(), keep=3)
    first = await score_lexical(db_session, scope, "alpha beta", set(), keep=1)

    assert ranked.best == (both, *sorted([only_alpha, only_beta]))
    assert first.best == (both,)


async def test_bonuses_are_relative_to_the_best_of_the_scope(
    db_session: AsyncSession, test_user: User
) -> None:
    """The best passage need not be a candidate: a candidate's bonus is its share of it."""
    fillers = [f"delta filler{index}" for index in range(7)]
    space, (best, one, none, *_) = await _indexed(
        db_session, test_user.id, ["alpha beta", "alpha", "gamma", *fillers]
    )

    scores = await score_lexical(
        db_session, _scope(test_user.id, space), "alpha beta", {one, none}, keep=1
    )

    alpha, beta = _idf(10, 2), _idf(10, 1)
    assert scores.best == (best,)
    assert scores.bonuses.keys() == {one}
    assert scores.bonuses[one] == pytest.approx(alpha / (alpha + beta), rel=1e-9)


async def test_unfilled_rows_are_neither_scored_nor_counted(
    db_session: AsyncSession, test_user: User
) -> None:
    """Counting 1,100 pending passages would lift the cap to 105 and make « eighty » rare."""
    filled = [
        f"filler{index}" + (" eighty" if index < 80 else "") + (" rareword" if index == 500 else "")
        for index in range(1000)
    ]
    space, ids = await _indexed(db_session, test_user.id, filled)
    pending = await seed_passages(
        db_session,
        await seed_document(db_session, test_user.id, space_id=space),
        ["eighty rareword pending"] * 1100,
    )

    scores = await score_lexical(
        db_session,
        _scope(test_user.id, space),
        "eighty rareword",
        {ids[0], ids[500], pending[0].id},
        keep=3,
    )

    assert scores == LexicalScores(bonuses={ids[500]: 1.0}, best=(ids[500],))


async def test_a_question_of_common_words_gives_no_bonus(
    db_session: AsyncSession, test_user: User
) -> None:
    space, ids = await _indexed(
        db_session, test_user.id, [f"common words {index}0" for index in range(200)]
    )

    scope = _scope(test_user.id, space)
    assert await score_lexical(db_session, scope, "common words", set(ids), keep=1) == _NOTHING
    assert await score_lexical(db_session, scope, "?!", set(ids), keep=1) == _NOTHING


async def test_the_dimension_filter_separates_two_generations_of_one_model(
    db_session: AsyncSession, test_user: User
) -> None:
    space, (three,) = await _indexed(db_session, test_user.id, ["threedims"])
    _, (four,) = await _indexed(
        db_session, test_user.id, ["fourdims"], space_id=space, vector=(1.0, 0.0, 0.0, 0.0)
    )

    narrow = _scope(test_user.id, space, dimensions=3)
    wide = _scope(test_user.id, space, dimensions=4)
    assert await score_lexical(db_session, narrow, "fourdims", {three, four}, keep=1) == _NOTHING
    assert await score_lexical(
        db_session, wide, "fourdims", {three, four}, keep=1
    ) == LexicalScores(bonuses={four: 1.0}, best=(four,))


async def test_a_reranked_search_scores_its_lexical_candidates_in_their_own_generation(
    db_session: AsyncSession, test_user: User
) -> None:
    """``similarity_of``: the query's model and dimensions alone, cosine as the semantic
    road computes it (a reranked search's lexical candidates, ADR-242 amendment (b))."""
    space, (near, far) = await _indexed(db_session, test_user.id, ["close words", "distant words"])
    _, (wider,) = await _indexed(
        db_session, test_user.id, ["four dimensions"], space_id=space, vector=(1.0, 0.0, 0.0, 0.0)
    )
    _, (renamed,) = await _indexed(db_session, test_user.id, ["another model"], space_id=space)
    await db_session.execute(
        update(RAGChunk).where(RAGChunk.id == far).values(embedding=[0.6, 0.8, 0.0])
    )
    await db_session.execute(
        update(RAGChunk).where(RAGChunk.id == renamed).values(embedding_model="another-model")
    )
    repository = RAGChunkRepository(db_session)

    found = await repository.similarity_of(
        [near, far, wider, renamed], list(SYNTHETIC_VECTOR), SYNTHETIC_MODEL
    )

    assert sorted((chunk.id, round(score, 6)) for chunk, score in found) == sorted(
        [(near, 1.0), (far, 0.6)]
    )
    assert await repository.similarity_of([], list(SYNTHETIC_VECTOR), SYNTHETIC_MODEL) == []


async def test_a_chinese_question_meets_its_passage(
    db_session: AsyncSession, test_user: User
) -> None:
    space, (calendar, weather) = await _indexed(
        db_session, test_user.id, ["如何连接我的谷歌日历", "今天天气很好"]
    )

    scores = await score_lexical(
        db_session, _scope(test_user.id, space), "谷歌日历", {calendar, weather}, keep=1
    )

    assert scores == LexicalScores(bonuses={calendar: 1.0}, best=(calendar,))


@pytest.mark.parametrize(
    "written",
    ["Signature de l'avenant", "Signature de l\u2019avenant", "Avenant signé"],
    ids=["keyboard-apostrophe", "typographic-apostrophe", "no-article"],
)
async def test_an_elided_word_meets_its_passage(
    db_session: AsyncSession, test_user: User, written: str
) -> None:
    """The question elides its article; the passage writes the word as its author did."""
    space, (amendment, contract) = await _indexed(
        db_session, test_user.id, [written, "Le contrat initial"]
    )

    scores = await score_lexical(
        db_session, _scope(test_user.id, space), "Où est l'avenant ?", {amendment, contract}, keep=1
    )

    assert scores == LexicalScores(bonuses={amendment: 1.0}, best=(amendment,))


async def test_system_spaces_are_their_own_scope(db_session: AsyncSession, test_user: User) -> None:
    """Rare in the system scope (1 of 1), common in the account's (60 of 60, past 50)."""
    system, (help_passage,) = await _indexed(db_session, None, ["systemword help"])
    private, private_ids = await _indexed(db_session, test_user.id, ["systemword"] * 60)

    system_scores = await score_lexical(
        db_session, _scope(None, system), "systemword", {help_passage}, keep=1
    )
    private_scores = await score_lexical(
        db_session, _scope(test_user.id, private), "systemword", set(private_ids), keep=1
    )

    assert system_scores == LexicalScores(bonuses={help_passage: 1.0}, best=(help_passage,))
    assert private_scores == _NOTHING


@pytest.mark.parametrize("words_written", [True, False])
async def test_the_search_puts_the_rare_word_first_or_keeps_the_semantic_order(
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
    monkeypatch: pytest.MonkeyPatch,
    words_written: bool,
) -> None:
    """End to end on PostgreSQL: the bonus reorders, pending words cost no error.

    The plain passage is the semantic first (cosine 1.0); the other holds the
    question's rare word at cosine 0.99, so 0.99 + 0.05 outranks 1.0.
    """
    owner = await commit_owner(async_engine, committed_user_ids)
    async with AsyncSession(async_engine) as db:
        space, _ = await _indexed(db, owner, ["A plain passage about invoices"])
        await _indexed(
            db, owner, ["The AZ4471 invoice"], space_id=space, vector=(0.99, 0.141067, 0.0)
        )
        if not words_written:
            await db.execute(update(RAGChunk).where(RAGChunk.user_id == owner).values(lexemes=None))
        await db.commit()
    monkeypatch.setattr(
        "src.domains.rag_spaces.retrieval.embed_rag_query_cached",
        AsyncMock(return_value=list(SYNTHETIC_VECTOR)),
    )

    context = await retrieve_rag_context(owner, "Where is the AZ4471 invoice?")

    assert context is not None
    order = [chunk.content for chunk in context.chunks]
    expected = ["The AZ4471 invoice", "A plain passage about invoices"]
    assert order == (expected if words_written else expected[::-1])


async def test_a_reranked_search_serves_a_passage_only_its_rare_word_found(
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """End to end on PostgreSQL (ADR-242 amendment (b)), the decision door alone a double.

    A passage far from the question's vector, under the semantic gate, holds its rare word.
    Switched off, the search serves the semantic passage alone. With the application on,
    the lexical passage is read in the same snapshot, offered after the admitted one, and
    served first when the judgement keeps it. The admitted one stays behind it in a search
    asked for, and is left out under the floor only of a context added unasked (ADR-325
    amendment 2026-12-23 (c)).
    """
    owner = await commit_owner(async_engine, committed_user_ids)
    async with AsyncSession(async_engine) as db:
        space, _ = await _indexed(db, owner, ["A plain passage about invoices"])
        await _indexed(db, owner, ["The AZ4471 invoice"], space_id=space, vector=(0.0, 1.0, 0.0))
        await db.commit()
    monkeypatch.setattr(
        "src.domains.rag_spaces.retrieval.embed_rag_query_cached",
        AsyncMock(return_value=list(SYNTHETIC_VECTOR)),
    )
    question = "Where is the AZ4471 invoice?"

    shipped = await retrieve_rag_context(owner, question)
    assert shipped is not None
    assert [chunk.content for chunk in shipped.chunks] == ["A plain passage about invoices"]

    asked: dict[str, Any] = {}

    async def door(**kwargs: Any) -> DecisionAttempt:
        asked.update(kwargs)
        nouls: dict[str, NoulAnswer] = {}
        for key, passage in kwargs["state"]["passages"].items():
            judged = 0.9 if "AZ4471" in passage else 0.1
            nouls[f"answers_{key}"] = NoulAnswer(type="noul", noul=judged)
            nouls[f"useful_{key}"] = NoulAnswer(type="noul", noul=judged)
        return DecisionAttempt(outcome="success", nouls=nouls)

    on, off = JevSnapshot(True, "ready"), JevSnapshot(False, "ready")
    monkeypatch.setattr(rerank_offer, "rerank_plan", AsyncMock(return_value=RerankPlan(on, off)))
    monkeypatch.setattr(jev_rerank, "choose_many_with_jev", door)
    monkeypatch.setattr(jev_rerank, "record_action", AsyncMock())

    reranked = await retrieve_rag_context(owner, question)

    assert list(asked["state"]["passages"].values()) == [
        "A plain passage about invoices",
        "The AZ4471 invoice",
    ]
    assert reranked is not None
    # Asked for, a search loses no passage it admitted: the judgement only orders them.
    assert [chunk.content for chunk in reranked.chunks] == [
        "The AZ4471 invoice",
        "A plain passage about invoices",
    ]

    unasked = await retrieve_rag_context(owner, question, unasked=True)

    assert unasked is not None
    assert [chunk.content for chunk in unasked.chunks] == ["The AZ4471 invoice"]
