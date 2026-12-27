"""The sizes a search's coverage is counted from, read on real PostgreSQL.

A result says « 5 passages shown, from 4 of the 13 documents of the space »: the 13 and the
passages behind it are read from the documents' own rows, in the session the search reads its
passages with. A stubbed session has no ``GROUP BY``: only the real statement proves that a
space counts its READY documents alone, that a document still indexing is not one of them,
and that nothing is counted for a document nobody asked about.
"""

from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID, uuid4

import pytest
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from src.core.config import settings
from src.domains.rag_spaces import coverage as coverage_module
from src.domains.rag_spaces import retrieval
from src.domains.rag_spaces.coverage import CorpusSizes, SpaceSize, read_sizes, snapshot_sizes
from src.domains.rag_spaces.models import RAGChunk, RAGDocument, RAGDocumentStatus, RAGSpace
from tests.fixtures.factories import UserFactory
from tests.helpers.committed_users import commit_owner

pytestmark = pytest.mark.integration


async def _document(
    db: AsyncSession, space: RAGSpace, name: str, *, parts: int, status: str
) -> RAGDocument:
    document = RAGDocument(
        space_id=space.id,
        user_id=space.user_id,
        filename=f"{name}.bin",
        original_filename=name,
        file_size=10,
        content_type="text/plain",
        status=status,
        chunk_count=parts,
    )
    db.add(document)
    await db.flush()
    return document


async def _owner(db: AsyncSession) -> UUID:
    owner = UserFactory.create()
    db.add(owner)
    await db.flush()
    return UUID(str(owner.id))


async def _space(db: AsyncSession, name: str, owner: UUID | None = None) -> RAGSpace:
    """A space of ``owner``, or of an account of its own."""
    space = RAGSpace(name=name, user_id=owner or await _owner(db), is_active=True)
    db.add(space)
    await db.flush()
    return space


def _of(space: RAGSpace) -> UUID:
    """The account a space belongs to."""
    assert space.user_id is not None
    return space.user_id


async def test_a_document_s_parts_and_what_its_space_holds_are_read_from_the_rows(
    async_session: AsyncSession,
) -> None:
    club = await _space(async_session, "Club")
    first = await _document(async_session, club, "first", parts=7, status=RAGDocumentStatus.READY)
    await _document(async_session, club, "second", parts=12, status=RAGDocumentStatus.READY)
    await _document(async_session, club, "third", parts=1, status=RAGDocumentStatus.READY)

    sizes = await read_sizes(async_session, _of(club), [first.id])

    assert sizes.parts == {first.id: 7}
    assert sizes.space_of == {first.id: club.id}
    # The space is counted whole, whichever of its documents the search touched.
    assert sizes.spaces == {club.id: SpaceSize(documents=3, passages=20)}


async def test_a_space_counts_its_ready_documents_alone(async_session: AsyncSession) -> None:
    club = await _space(async_session, "Club")
    ready = await _document(async_session, club, "ready", parts=4, status=RAGDocumentStatus.READY)
    for status in (
        RAGDocumentStatus.PENDING,
        RAGDocumentStatus.PROCESSING,
        RAGDocumentStatus.ERROR,
    ):
        await _document(async_session, club, status, parts=9, status=status)

    sizes = await read_sizes(async_session, _of(club), [ready.id])

    assert sizes.spaces[club.id] == SpaceSize(documents=1, passages=4)


async def test_each_space_of_the_documents_given_is_counted_and_no_other(
    async_session: AsyncSession,
) -> None:
    owner = await _owner(async_session)
    club = await _space(async_session, "Club", owner)
    accounts = await _space(async_session, "Comptes", owner)
    elsewhere = await _space(async_session, "Ailleurs", owner)
    sheet = await _document(async_session, club, "sheet", parts=2, status=RAGDocumentStatus.READY)
    invoice = await _document(
        async_session, accounts, "invoice", parts=3, status=RAGDocumentStatus.READY
    )
    await _document(async_session, elsewhere, "other", parts=5, status=RAGDocumentStatus.READY)

    sizes = await read_sizes(async_session, owner, [sheet.id, invoice.id])

    assert sizes.parts == {sheet.id: 2, invoice.id: 3}
    assert sizes.spaces == {
        club.id: SpaceSize(documents=1, passages=2),
        accounts.id: SpaceSize(documents=1, passages=3),
    }


async def test_another_account_s_document_is_never_counted_even_when_named(
    async_session: AsyncSession,
) -> None:
    # The ids a search hands over are its own account's; the read holds to it all the same:
    # asked about a document of another account, it says nothing of it nor of its space.
    mine = await _space(async_session, "Club")
    theirs = await _space(async_session, "Theirs")
    own = await _document(async_session, mine, "own", parts=2, status=RAGDocumentStatus.READY)
    other = await _document(async_session, theirs, "other", parts=9, status=RAGDocumentStatus.READY)

    sizes = await read_sizes(async_session, _of(mine), [own.id, other.id])

    assert sizes.parts == {own.id: 2}
    assert sizes.spaces == {mine.id: SpaceSize(documents=1, passages=2)}


async def test_a_document_still_indexing_says_its_parts_and_is_not_one_of_its_space_s(
    async_session: AsyncSession,
) -> None:
    # A re-read document keeps serving its passages while its row is being processed.
    club = await _space(async_session, "Club")
    indexing = await _document(
        async_session, club, "indexing", parts=6, status=RAGDocumentStatus.PROCESSING
    )

    sizes = await read_sizes(async_session, _of(club), [indexing.id])

    assert sizes.parts == {indexing.id: 6}
    assert sizes.space_of == {indexing.id: club.id}
    # No ready document: the space has no size, and a coverage names it no total.
    assert sizes.spaces == {}


async def test_nothing_is_counted_for_no_document_or_an_unknown_one(
    async_session: AsyncSession,
) -> None:
    club = await _space(async_session, "Club")
    await _document(async_session, club, "kept", parts=3, status=RAGDocumentStatus.READY)

    assert await read_sizes(async_session, _of(club), []) == CorpusSizes()
    assert await read_sizes(async_session, _of(club), [uuid4()]) == CorpusSizes()


@dataclass(frozen=True)
class _Passage:
    document_id: str | None
    space_name: str = "Club"
    chunk_index: int = 0


async def test_a_size_read_that_fails_leaves_the_search_s_transaction_usable(
    async_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    # The sizes are read in the middle of a transaction the search still reads in: a failed
    # statement must not abort it. Without its savepoint the next read here is refused.
    club = await _space(async_session, "Club")
    document = await _document(async_session, club, "kept", parts=3, status=RAGDocumentStatus.READY)

    async def broken(db: AsyncSession, owner: UUID, document_ids: object) -> CorpusSizes:
        await db.execute(text("SELECT 1 FROM a_table_that_does_not_exist"))
        return CorpusSizes()

    monkeypatch.setattr(coverage_module, "read_sizes", broken)

    sizes = await snapshot_sizes(async_session, _of(club), [_Passage(str(document.id))])

    assert sizes == CorpusSizes()
    kept = await async_session.scalar(
        select(RAGDocument.chunk_count).where(RAGDocument.id == document.id)
    )
    assert kept == 3


# --------------------------------------------------------------------------- the search itself


def _near() -> list[float]:
    """The vector every seeded passage and every query share: all of them match."""
    return [1.0] + [0.0] * (settings.rag_spaces_embedding_dimensions - 1)


async def _committed_space(
    engine: AsyncEngine, owner: UUID, name: str, parts: list[int], *, active: bool = True
) -> dict[UUID, int]:
    """Commit a space whose documents hold the given numbers of passages; document -> parts."""
    held: dict[UUID, int] = {}
    async with AsyncSession(engine) as db:
        space = RAGSpace(name=name, user_id=owner, is_active=active)
        db.add(space)
        await db.flush()
        for index, count in enumerate(parts):
            document = await _document(
                db, space, f"{name}-{index}", parts=count, status=RAGDocumentStatus.READY
            )
            document.embedding_model = settings.rag_spaces_embedding_model
            held[document.id] = count
            for place in range(count):
                db.add(
                    RAGChunk(
                        document_id=document.id,
                        user_id=owner,
                        space_id=space.id,
                        chunk_index=place,
                        content=f"Passage {place + 1} of {name}-{index}.",
                        embedding=_near(),
                        embedding_model=settings.rag_spaces_embedding_model,
                    )
                )
        await db.commit()
    return held


@pytest.fixture
def every_passage_matches(monkeypatch: pytest.MonkeyPatch) -> None:
    """The query's vector is the passages' own, and the threshold lets every one in."""

    async def embed(
        query: str, *, model: str | None = None, dimensions: int | None = None
    ) -> list[float]:
        return _near()

    monkeypatch.setattr(settings, "rag_spaces_retrieval_min_score", 0.2)
    monkeypatch.setattr(retrieval, "embed_rag_query_cached", embed)


@pytest.mark.usefixtures("every_passage_matches")
async def test_a_search_states_its_coverage_from_the_rows_it_searched(
    async_engine: AsyncEngine, committed_user_ids: list[UUID]
) -> None:
    owner = await commit_owner(async_engine, committed_user_ids)
    held = await _committed_space(async_engine, owner, "Club", [3, 2, 1])

    context = await retrieval.retrieve_rag_context(owner, "question", limit=4)

    assert context is not None and context.coverage is not None
    coverage = context.coverage
    # Six passages matched, four are served: the pool of twelve was not full, the count is exact.
    assert (coverage.shown, coverage.matched, coverage.more_may_match) == (4, 6, False)
    (space,) = coverage.spaces
    assert (space.name, space.documents, space.passages) == ("Club", 3, 6)
    assert space.documents_shown == len({chunk.document_id for chunk in context.chunks})
    for chunk in context.chunks:
        assert chunk.document_id is not None
        assert coverage.place_of(chunk) == (chunk.chunk_index + 1, held[UUID(chunk.document_id)])
    assert 'of the 3 documents of the space "Club" (6 passages in all)' in (
        context.to_prompt_context()
    )


@pytest.mark.usefixtures("every_passage_matches")
async def test_what_a_paused_space_or_another_account_holds_is_never_counted(
    async_engine: AsyncEngine, committed_user_ids: list[UUID]
) -> None:
    owner = await commit_owner(async_engine, committed_user_ids)
    other = await commit_owner(async_engine, committed_user_ids)
    await _committed_space(async_engine, owner, "Club", [2])
    await _committed_space(async_engine, owner, "Archives", [1, 1, 1, 1, 1], active=False)
    await _committed_space(async_engine, other, "Theirs", [1, 1, 1, 1, 1, 1, 1])

    context = await retrieval.retrieve_rag_context(owner, "question", limit=5)

    assert context is not None and context.coverage is not None
    assert (context.coverage.shown, context.coverage.matched) == (2, 2)
    assert [(s.name, s.documents, s.passages) for s in context.coverage.spaces] == [("Club", 1, 2)]
    assert context.coverage.partial is False


@pytest.mark.usefixtures("every_passage_matches")
async def test_a_pool_that_comes_back_full_says_more_may_match(
    async_engine: AsyncEngine, committed_user_ids: list[UUID]
) -> None:
    owner = await commit_owner(async_engine, committed_user_ids)
    await _committed_space(async_engine, owner, "Club", [7])

    context = await retrieval.retrieve_rag_context(owner, "question", limit=2)

    assert context is not None and context.coverage is not None
    # Seven passages match; the search read its six nearest and stopped.
    assert (context.coverage.shown, context.coverage.matched) == (2, 6)
    assert context.coverage.more_may_match is True
    assert "out of at least 6 that matched" in context.to_prompt_context()


@pytest.mark.usefixtures("every_passage_matches")
async def test_a_size_read_that_fails_leaves_the_search_serving(
    async_engine: AsyncEngine, committed_user_ids: list[UUID], monkeypatch: pytest.MonkeyPatch
) -> None:
    owner = await commit_owner(async_engine, committed_user_ids)
    await _committed_space(async_engine, owner, "Club", [3])

    async def broken(db: AsyncSession, owner: UUID, document_ids: object) -> CorpusSizes:
        await db.execute(text("SELECT 1 FROM a_table_that_does_not_exist"))
        return CorpusSizes()

    monkeypatch.setattr(coverage_module, "read_sizes", broken)

    context = await retrieval.retrieve_rag_context(owner, "question", limit=2)

    # The statement failed inside the search's snapshot: its savepoint is rolled back, the
    # passages are served, and the result says what the search itself counted.
    assert context is not None and context.coverage is not None
    assert [chunk.content for chunk in context.chunks]
    assert (context.coverage.shown, context.coverage.matched) == (2, 3)
    assert (context.coverage.spaces, context.coverage.sample) == ((), True)
    assert context.coverage.place_of(context.chunks[0]) is None
    # And the account's next search reads on a clean connection.
    again = await retrieval.retrieve_rag_context(owner, "question", limit=2)
    assert again is not None and len(again.chunks) == 2
