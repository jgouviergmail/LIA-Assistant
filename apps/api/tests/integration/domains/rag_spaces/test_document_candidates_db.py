"""A reranked search reads the nearest passages of its first documents (plan 2026-12-24, lot 1).

On PostgreSQL: the read stays inside the owner's spaces of one embedding generation, as the
semantic search does; it ranks each document's passages exactly (no approximate index
decides how many come back), never offers a passage the search already holds, and settles
ties by the identifier. End to end, the decision door alone a double: a question that names
its document is served the passage deep in it that the search did not admit, a search that
is not reranked sends none of these reads, and a candidate is said like any other passage.
"""

import math
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from datetime import UTC, datetime
from typing import Any
from unittest.mock import AsyncMock
from uuid import UUID, uuid4

import pytest
from sqlalchemy import event, inspect, text, update
from sqlalchemy.exc import InvalidRequestError
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession
from structlog.testing import capture_logs

from src.core.constants import RAG_DOCUMENT_CANDIDATES_PER_DOCUMENT
from src.domains.llm_config.jev_settings import JevSnapshot
from src.domains.rag_spaces import jev_rerank, rerank_offer, retrieval
from src.domains.rag_spaces.document_candidates import nearest_in_documents
from src.domains.rag_spaces.jev_rerank import CandidateRoad, RerankPlan
from src.domains.rag_spaces.mail_provenance import MailProvenance
from src.domains.rag_spaces.mail_render import render_thread
from src.domains.rag_spaces.models import RAGChunk, RAGDocumentSourceType
from src.domains.rag_spaces.repository import RAGChunkRepository
from src.domains.rag_spaces.retrieval import retrieve_rag_context
from src.domains.users.models import User
from src.infrastructure.database import session as application_database
from src.infrastructure.llm.decision_types import DecisionAttempt
from src.infrastructure.llm.typesafe_client import NoulAnswer
from tests.helpers.committed_users import commit_owner
from tests.helpers.rag_passages import (
    SYNTHETIC_MODEL,
    SYNTHETIC_VECTOR,
    build_passages,
    seed_document,
)

pytestmark = pytest.mark.integration

PER_DOCUMENT = RAG_DOCUMENT_CANDIDATES_PER_DOCUMENT


def _at(similarity: float) -> tuple[float, float, float]:
    """A unit vector whose cosine with the query's is ``similarity``."""
    return (similarity, math.sqrt(1.0 - similarity * similarity), 0.0)


async def _account(db: AsyncSession) -> UUID:
    account = User(
        email=f"candidates-{uuid4().hex[:12]}@example.test",
        full_name="Fictional second account",
        is_active=True,
        is_verified=True,
        is_superuser=False,
    )
    db.add(account)
    await db.flush()
    return account.id


async def _document(
    db: AsyncSession,
    owner: UUID | None,
    similarities: Sequence[float],
    *,
    space_id: UUID | None = None,
    contents: Sequence[str] | None = None,
    source_type: str | None = None,
) -> tuple[UUID, UUID, list[UUID]]:
    """One ready document whose passages lie at these similarities from the query.

    Returns the space, the document and its passages, in the order given.
    """
    document = await seed_document(db, owner, space_id=space_id)
    if source_type is not None:
        document.source_type = source_type
    words = contents or [f"passage {index}" for index in range(len(similarities))]
    chunks: list[RAGChunk] = []
    for index, (similarity, content) in enumerate(zip(similarities, words, strict=True)):
        (chunk,) = build_passages(document, [content], vector=_at(similarity))
        chunk.chunk_index = index
        chunks.append(chunk)
    await RAGChunkRepository(db).bulk_create_chunks(chunks)
    return document.space_id, document.id, [chunk.id for chunk in chunks]


async def _read(
    db: AsyncSession,
    owner: UUID | None,
    spaces: Sequence[UUID],
    documents: Sequence[UUID],
    *,
    held: Sequence[UUID] = (),
    per_document: int = PER_DOCUMENT,
    vector: Sequence[float] = SYNTHETIC_VECTOR,
    model: str = SYNTHETIC_MODEL,
) -> list[tuple[UUID, float]]:
    found = await nearest_in_documents(
        db,
        user_id=owner,
        space_ids=list(spaces),
        documents=list(documents),
        vector=list(vector),
        model=model,
        held=set(held),
        per_document=per_document,
    )
    return [(chunk.id, round(similarity, 4)) for chunk, similarity in found]


async def test_each_document_gives_its_nearest_passages_in_the_order_asked(
    db_session: AsyncSession, test_user: User
) -> None:
    """Seven passages in one document, three in the other: five of the first, nearest
    first, then the three of the second, each with its similarity to the question."""
    space, first, a = await _document(
        db_session, test_user.id, [0.30, 0.90, 0.50, 0.70, 0.10, 0.80, 0.60]
    )
    _, second, b = await _document(db_session, test_user.id, [0.20, 0.95, 0.40], space_id=space)

    found = await _read(db_session, test_user.id, [space], [second, first])

    assert found == [
        (b[1], 0.95),
        (b[2], 0.40),
        (b[0], 0.20),
        (a[1], 0.90),
        (a[5], 0.80),
        (a[3], 0.70),
        (a[6], 0.60),
        (a[2], 0.50),
    ]


async def test_a_passage_the_search_already_holds_is_never_offered_twice(
    db_session: AsyncSession, test_user: User
) -> None:
    """The two nearest are held (admitted, or lexical candidates): the next five come."""
    space, document, ids = await _document(
        db_session, test_user.id, [0.99, 0.98, 0.90, 0.80, 0.70, 0.60, 0.50, 0.40]
    )

    found = await _read(db_session, test_user.id, [space], [document], held=ids[:2])

    assert [identity for identity, _ in found] == ids[2:7]


async def test_another_account_is_never_read(db_session: AsyncSession, test_user: User) -> None:
    """Named by mistake or not, a document of another account gives nothing, and its
    passages, however near, never take a place."""
    space, mine, ids = await _document(db_session, test_user.id, [0.50, 0.40])
    other_space, theirs, _ = await _document(db_session, await _account(db_session), [1.0] * 40)

    found = await _read(db_session, test_user.id, [space, other_space], [mine, theirs])

    assert [identity for identity, _ in found] == ids


async def test_a_space_the_search_does_not_read_gives_nothing(
    db_session: AsyncSession, test_user: User
) -> None:
    """A paused space is not among the spaces searched: its document is not read either."""
    active, searched, ids = await _document(db_session, test_user.id, [0.50])
    _paused, set_aside, _ = await _document(db_session, test_user.id, [0.99, 0.98])

    found = await _read(db_session, test_user.id, [active], [searched, set_aside])

    assert [identity for identity, _ in found] == ids


async def test_another_generation_is_never_compared(
    db_session: AsyncSession, test_user: User
) -> None:
    """A passage filed under another model, or of another width under the same name, is
    not a passage of the generation the question was embedded for."""
    space, document, (kept, renamed, wider) = await _document(
        db_session, test_user.id, [0.50, 0.99, 0.98]
    )
    await db_session.execute(
        update(RAGChunk).where(RAGChunk.id == renamed).values(embedding_model="another-model")
    )
    await db_session.execute(
        update(RAGChunk).where(RAGChunk.id == wider).values(embedding=[1.0, 0.0, 0.0, 0.0])
    )

    found = await _read(db_session, test_user.id, [space], [document])

    assert [identity for identity, _ in found] == [kept]


async def test_ties_are_settled_by_the_identifier(
    db_session: AsyncSession, test_user: User
) -> None:
    space, document, ids = await _document(db_session, test_user.id, [0.80] * 9)

    found = await _read(db_session, test_user.id, [space], [document])

    assert [identity for identity, _ in found] == sorted(ids)[:PER_DOCUMENT]


async def test_the_nearest_of_a_document_come_back_whatever_lies_nearer_elsewhere(
    db_session: AsyncSession, test_user: User
) -> None:
    """Exact, not approximate: 400 passages of other documents and of another account lie
    nearer to the question than this document's, and its five nearest still come back."""
    space, document, ids = await _document(
        db_session, test_user.id, [0.31, 0.37, 0.33, 0.39, 0.35, 0.32, 0.38, 0.34, 0.36]
    )
    await _document(db_session, test_user.id, [0.99] * 200, space_id=space)
    await _document(db_session, await _account(db_session), [1.0] * 200)

    found = await _read(db_session, test_user.id, [space], [document])

    assert found == [(ids[3], 0.39), (ids[6], 0.38), (ids[1], 0.37), (ids[8], 0.36), (ids[4], 0.35)]


async def test_the_approximate_index_never_orders_a_document_s_passages(
    db_session: AsyncSession, test_user: User
) -> None:
    """Its scan is bounded and its filters apply afterwards: ordering by it would lose
    passages without a word. Every other road closed to the planner, a plain ordering by
    distance takes it (the control), and the document's ranking still sorts for itself."""
    space, document, _ = await _document(db_session, test_user.id, [0.50, 0.40, 0.30])
    index = "ix_lot1_test_hnsw"
    await db_session.execute(
        text(
            f"CREATE INDEX {index} ON rag_chunks USING hnsw "
            "((embedding::vector(3)) vector_cosine_ops) WHERE vector_dims(embedding) = 3"
        )
    )
    await db_session.execute(text("SET LOCAL enable_seqscan = off"))
    await db_session.execute(text("SET LOCAL enable_sort = off"))
    await db_session.execute(text("SET LOCAL enable_bitmapscan = off"))
    sent: list[tuple[str, tuple[object, ...]]] = []

    def record(
        _connection: object,
        _cursor: object,
        statement: str,
        parameters: tuple[object, ...],
        *_: Any,
    ) -> None:
        sent.append((statement, parameters))

    connection = (await db_session.connection()).sync_connection
    event.listen(connection, "before_cursor_execute", record)
    try:
        found = await _read(db_session, test_user.id, [space], [document])
    finally:
        event.remove(connection, "before_cursor_execute", record)
    assert [similarity for _, similarity in found] == [0.50, 0.40, 0.30]
    ((statement, parameters),) = [entry for entry in sent if "row_number()" in entry[0]]
    raw = (await (await db_session.connection()).get_raw_connection()).driver_connection
    assert raw is not None
    control = await raw.fetch(
        "EXPLAIN SELECT id FROM rag_chunks WHERE document_id = $1 AND vector_dims(embedding) = 3 "
        "ORDER BY embedding::vector(3) <=> '[1,0,0]' LIMIT 5",
        document,
    )
    plan = await raw.fetch("EXPLAIN " + statement, *parameters)
    assert index in "\n".join(row[0] for row in control)
    assert index not in "\n".join(row[0] for row in plan)


async def test_a_similarity_stays_between_nothing_and_one(
    db_session: AsyncSession, test_user: User
) -> None:
    """A passage pointing away from the question is worth zero, as the semantic search says."""
    space, document, _ = await _document(db_session, test_user.id, [0.50, -0.50])

    found = await _read(db_session, test_user.id, [space], [document])

    assert [similarity for _, similarity in found] == [0.50, 0.0]


async def test_no_document_or_no_place_reads_nothing(
    db_session: AsyncSession, test_user: User
) -> None:
    space, document, _ = await _document(db_session, test_user.id, [0.50, 0.40])

    assert await _read(db_session, test_user.id, [space], []) == []
    assert await _read(db_session, test_user.id, [], [document]) == []
    assert await _read(db_session, test_user.id, [space], [document], per_document=0) == []


async def test_the_system_spaces_are_their_own_owner(
    db_session: AsyncSession, test_user: User
) -> None:
    """The predicates are the semantic search's own: no owner reads the passages no
    account owns, and an account never reads them."""
    system_space, system_document, system_ids = await _document(db_session, None, [0.60])

    as_system = await _read(db_session, None, [system_space], [system_document])
    as_account = await _read(db_session, test_user.id, [system_space], [system_document])

    assert [identity for identity, _ in as_system] == system_ids
    assert as_account == []


async def test_no_read_of_a_search_loads_a_passage_s_vector(
    async_engine: AsyncEngine, committed_user_ids: list[UUID]
) -> None:
    """The nearest passages, the lexical candidates and the documents' read give words and
    places. A passage's vector is 1,536 numbers parsed for nobody: thirty passages took
    43 ms with it and 19 without (measured 2026-12-24). Asked for, it is refused in so many
    words rather than read behind the caller's back."""
    owner = await commit_owner(async_engine, committed_user_ids)
    async with AsyncSession(async_engine) as db:
        space, document, ids = await _document(db, owner, [0.9, 0.8, 0.7])
        await db.commit()
    vector = list(SYNTHETIC_VECTOR)

    async with AsyncSession(async_engine) as db:
        repository = RAGChunkRepository(db)
        reads = {
            "nearest": await repository.search_by_similarity(
                owner, [space], vector, limit=3, embedding_model=SYNTHETIC_MODEL
            ),
            "by identifier": await repository.similarity_of(ids, vector, SYNTHETIC_MODEL),
            "documents": await nearest_in_documents(
                db,
                user_id=owner,
                space_ids=[space],
                documents=[document],
                vector=vector,
                model=SYNTHETIC_MODEL,
                held=set(),
                per_document=PER_DOCUMENT,
            ),
        }
        for name, found in reads.items():
            assert sorted(round(score, 2) for _, score in found) == [0.7, 0.8, 0.9], name
            for chunk, _ in found:
                assert "embedding" in inspect(chunk).unloaded, name
                assert chunk.content.startswith("passage"), name
                with pytest.raises(InvalidRequestError, match="embedding"):
                    _ = chunk.embedding


class _Judge:
    """The decision door, faked: a passage holding ``marker`` answers, no other does."""

    def __init__(self, marker: str) -> None:
        self.marker = marker
        self.asked: list[list[str]] = []

    async def __call__(self, **kwargs: Any) -> DecisionAttempt:
        passages: dict[str, str] = kwargs["state"]["passages"]
        self.asked.append(list(passages.values()))
        nouls: dict[str, NoulAnswer] = {}
        for key, passage in passages.items():
            judged = 0.9 if self.marker in passage else 0.1
            nouls[f"answers_{key}"] = NoulAnswer(type="noul", noul=judged)
            nouls[f"useful_{key}"] = NoulAnswer(type="noul", noul=judged)
        return DecisionAttempt(outcome="success", nouls=nouls)


def _reranked(monkeypatch: pytest.MonkeyPatch, marker: str) -> _Judge:
    """Switch the application on for this test, the judgement a double."""
    on, off = JevSnapshot(True, "ready"), JevSnapshot(False, "ready")
    judge = _Judge(marker)
    monkeypatch.setattr(rerank_offer, "rerank_plan", AsyncMock(return_value=RerankPlan(on, off)))
    monkeypatch.setattr(jev_rerank, "choose_many_with_jev", judge)
    monkeypatch.setattr(jev_rerank, "record_action", AsyncMock())
    return judge


@pytest.fixture(autouse=True)
def _one_vector_for_the_question(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "src.domains.rag_spaces.retrieval.embed_rag_query_cached",
        AsyncMock(return_value=list(SYNTHETIC_VECTOR)),
    )


@contextmanager
def _statements() -> Iterator[list[str]]:
    """Every statement the application sends while the block runs."""
    sent: list[str] = []

    def record(*args: object) -> None:
        sent.append(str(args[2]))

    engine = application_database.engine.sync_engine  # the one the suite put in place
    event.listen(engine, "before_cursor_execute", record)
    try:
        yield sent
    finally:
        event.remove(engine, "before_cursor_execute", record)


async def _a_quote_among_other_papers(
    engine: AsyncEngine, identities: list[UUID]
) -> tuple[UUID, list[str]]:
    """A quote whose opening is the nearest passage and whose price list lies far from the
    question, under the admission score, beside a report that fills the pool.

    Returns the account and the quote's passages.
    """
    owner = await commit_owner(engine, identities)
    quote = [
        "Quote of the Morel roofing company, opening page",
        "Quote, general terms",
        "Quote, price of the ridge tiles: 1,240 euros",
        "Quote, guarantees",
    ]
    async with AsyncSession(engine) as db:
        space, _, _ = await _document(db, owner, [0.95, 0.40, 0.45, 0.30], contents=quote)
        await _document(
            db,
            owner,
            [0.90 - index / 100 for index in range(20)],
            space_id=space,
            contents=[f"Report about roofs, page {index:02d}" for index in range(20)],
        )
        await db.commit()
    return owner, quote


async def test_a_question_that_names_its_document_is_served_the_passage_deep_in_it(
    async_engine: AsyncEngine, committed_user_ids: list[UUID], monkeypatch: pytest.MonkeyPatch
) -> None:
    """The lot's case, from the question to the passages served. Not reranked, the search
    serves the openings. Reranked, the passages of its first documents are read in the same
    snapshot and asked after the fifteen it admitted, and the one that answers is served
    first — in a search asked for and in a context added unasked alike. The result counts it
    among what matched, beside the fifteen the search admitted; the log lines count it alone
    among what came back, and no candidate left without a place."""
    owner, quote = await _a_quote_among_other_papers(async_engine, committed_user_ids)
    # No word in common with the passage that answers: the lexical road never finds it.
    question = "Combien coûte la faîtière dans le devis Morel ?"

    with capture_logs() as logs:
        shipped = await retrieve_rag_context(owner, question, limit=5, min_score=0.62)
        judge = _reranked(monkeypatch, "1,240 euros")
        asked = await retrieve_rag_context(owner, question, limit=5, min_score=0.62)
        unasked = await retrieve_rag_context(owner, question, limit=5, min_score=0.62, unasked=True)

    assert shipped is not None and quote[2] not in [chunk.content for chunk in shipped.chunks]
    assert asked is not None and unasked is not None
    texts = judge.asked[0]
    pages = [f"Report about roofs, page {index:02d}" for index in range(20)]
    assert texts[:15] == [quote[0], *pages[:14]]
    # The three passages left of the quote, nearest first, then five more of the report.
    assert texts[15:] == [quote[2], quote[1], quote[3], *pages[14:19]]
    assert judge.asked[1] == texts
    first = asked.chunks[0]
    assert (first.content, round(first.score, 2)) == (quote[2], 0.45)
    assert (first.document_id, first.chunk_index) == (asked.chunks[1].document_id, 2)
    assert len(asked.chunks) == 5  # the ones it admitted follow, none is lost
    assert [chunk.content for chunk in unasked.chunks] == [quote[2]]
    assert asked.coverage is not None and shipped.coverage is not None
    assert (shipped.coverage.matched, shipped.coverage.more_may_match) == (15, True)
    assert (asked.coverage.matched, asked.coverage.more_may_match) == (16, True)
    searches = [entry for entry in logs if entry["event"] == "rag_retrieval_complete"]
    assert [entry["document_candidates_returned"] for entry in searches] == [0, 1, 1]
    judged = [entry for entry in logs if entry["event"] == "rag_rerank_completed"]
    assert [(entry["candidates"], entry["no_room"]) for entry in judged] == [(23, 0), (23, 0)]


@pytest.mark.parametrize("road", [CandidateRoad.LEXICAL, CandidateRoad.DOCUMENT])
async def test_a_read_that_fails_in_the_snapshot_costs_its_road_alone(
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
    monkeypatch: pytest.MonkeyPatch,
    road: CandidateRoad,
) -> None:
    """PostgreSQL refuses every statement of a transaction after one that failed. A road's
    failed read is rolled back to its savepoint: in the same snapshot the other road still
    finds the passage that answers, and the sizes the result states are still read."""
    owner, quote = await _a_quote_among_other_papers(async_engine, committed_user_ids)

    async def refused(db: AsyncSession, **_kwargs: object) -> list[tuple[RAGChunk, float]]:
        await db.execute(text("SELECT 1 / 0"))
        raise AssertionError("the statement was accepted")

    async def refused_method(
        repository: RAGChunkRepository, *_args: object
    ) -> list[tuple[RAGChunk, float]]:
        return await refused(repository.db)

    if road is CandidateRoad.LEXICAL:
        monkeypatch.setattr(RAGChunkRepository, "similarity_of", refused_method)
    else:
        monkeypatch.setattr(retrieval, "nearest_in_documents", refused)
    _reranked(monkeypatch, "1,240 euros")

    # Its words are the passage's own: the lexical road finds it, as the document road does.
    context = await retrieve_rag_context(owner, "ridge tiles", limit=5, min_score=0.62)

    assert context is not None and context.chunks[0].content == quote[2]
    assert len(context.chunks) == 5
    assert context.coverage is not None
    assert sum(space.documents for space in context.coverage.spaces) == 2


async def test_a_search_that_is_not_reranked_sends_no_read_of_its_documents(
    async_engine: AsyncEngine, committed_user_ids: list[UUID], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Both usages off: the statements are the ones the search always sent. Reranked, ONE
    more reads the documents, whatever number of them."""
    owner, _ = await _a_quote_among_other_papers(async_engine, committed_user_ids)

    def reads(statements: list[str]) -> int:
        return sum("row_number()" in statement for statement in statements)

    off = AsyncMock(
        return_value=RerankPlan(JevSnapshot(False, "ready"), JevSnapshot(False, "ready"))
    )
    monkeypatch.setattr(rerank_offer, "rerank_plan", off)
    with _statements() as shipped:
        await retrieve_rag_context(owner, "ridge tiles", limit=5, min_score=0.62)
    _reranked(monkeypatch, "nothing")
    with _statements() as reranked:
        await retrieve_rag_context(owner, "ridge tiles", limit=5, min_score=0.62)

    assert shipped and (reads(shipped), reads(reranked)) == (0, 1)


async def test_a_document_candidate_of_a_mail_thread_names_its_message(
    async_engine: AsyncEngine, committed_user_ids: list[UUID], monkeypatch: pytest.MonkeyPatch
) -> None:
    """A followed thread: the search admits its opening, the reranking serves the end of the
    second message, whose header stands in an earlier passage, and that end says when and by
    whom it was written."""
    sent = [datetime(2026, 3, 2, hour, 0, tzinfo=UTC) for hour in (9, 10)]
    messages: list[dict[str, Any]] = [
        {
            "id": f"m{index}",
            "subject": "Quarterly plan" if index == 0 else "",
            "from": f"Sender {index} <s{index}@example.test>",
            "internalDate": str(int(instant.timestamp() * 1000)),
            "body": body,
            "payload": {},
        }
        for index, (instant, body) in enumerate(
            zip(sent, ["The plan, first draft.", "The calendar, as agreed."], strict=True)
        )
    ]
    thread = render_thread({"id": "thread", "messages": messages}, max_chars=100_000).markdown
    opening, second = (
        thread[: thread.index("## 2026-03-02T10")],
        thread[thread.index("## 2026-03-02T10") :],
    )
    owner = await commit_owner(async_engine, committed_user_ids)
    async with AsyncSession(async_engine) as db:
        await _document(
            db,
            owner,
            [0.95, 0.30, 0.40],
            contents=[opening, second, "The zebra figure is 42."],
            source_type=RAGDocumentSourceType.MAIL,
        )
        await db.commit()
    judge = _reranked(monkeypatch, "zebra")

    # No word in common with the passage: only its document leads to it.
    context = await retrieve_rag_context(owner, "Quel montant est dû ?", limit=5, min_score=0.62)

    assert judge.asked == [[opening, "The zebra figure is 42.", second]]
    assert context is not None
    assert [(chunk.content, chunk.provenance) for chunk in context.chunks][0] == (
        "The zebra figure is 42.",
        MailProvenance(sent_at=sent[1], sender="Sender 1 <s1@example.test>"),
    )
