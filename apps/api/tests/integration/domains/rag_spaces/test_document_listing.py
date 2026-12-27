"""Which documents a request about a SET is about, on real PostgreSQL.

A search answers passages. A request about « all my sheets » needs the documents: the exact
list of a space, or every document ranked by its best passage for a subject. Only the real
statements prove what a stub cannot: an exact ranking over every passage (no approximate
index, no threshold), a total that is the whole filtered set, paused spaces and other
accounts left out, one ranking across the embedding generations the spaces serve, and the
opening words that tell two look-alike documents apart.
"""

from __future__ import annotations

import math
from uuid import UUID

import pytest
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from src.core.config import settings
from src.domains.rag_spaces import retrieval
from src.domains.rag_spaces.document_listing import (
    DocumentFilter,
    list_documents,
    rank_documents,
)
from src.domains.rag_spaces.document_text import (
    DocumentText,
    DocumentTextRefusal,
    read_documents_text,
)
from src.domains.rag_spaces.models import RAGChunk, RAGDocument, RAGDocumentStatus, RAGSpace
from src.infrastructure.llm.embedding_context import (
    get_embedding_context,
    restore_embedding_context,
    set_embedding_context,
)
from tests.helpers.committed_users import commit_owner

pytestmark = pytest.mark.integration

NOTHING = DocumentFilter()


def _vector(cosine: float) -> list[float]:
    """A unit vector whose cosine with the query's is ``cosine``."""
    rest = [0.0] * (settings.rag_spaces_embedding_dimensions - 2)
    return [cosine, math.sqrt(1.0 - cosine * cosine), *rest]


def _query() -> list[float]:
    return [1.0] + [0.0] * (settings.rag_spaces_embedding_dimensions - 1)


async def _space(
    engine: AsyncEngine,
    owner: UUID,
    name: str,
    documents: dict[str, list[float]],
    *,
    active: bool = True,
    model: str | None = None,
    status: str = RAGDocumentStatus.READY,
) -> dict[str, UUID]:
    """Commit a space; each document is its passages' cosines with the query. name -> id."""
    served = model or settings.rag_spaces_embedding_model
    held: dict[str, UUID] = {}
    async with AsyncSession(engine) as db:
        space = RAGSpace(name=name, user_id=owner, is_active=active, serving_embedding_model=model)
        db.add(space)
        await db.flush()
        for filename, cosines in documents.items():
            document = RAGDocument(
                space_id=space.id,
                user_id=owner,
                filename=f"{filename}.bin",
                original_filename=filename,
                file_size=10,
                content_type="text/plain",
                status=status,
                chunk_count=len(cosines),
                embedding_model=served,
            )
            db.add(document)
            await db.flush()
            held[filename] = document.id
            for place, cosine in enumerate(cosines):
                db.add(
                    RAGChunk(
                        document_id=document.id,
                        user_id=owner,
                        space_id=space.id,
                        chunk_index=place,
                        content=f"{filename} — partie {place + 1}.\n  Suite   du texte.",
                        embedding=_vector(cosine),
                        embedding_model=served,
                    )
                )
        await db.commit()
    return held


@pytest.fixture
def asked_models(monkeypatch: pytest.MonkeyPatch) -> list[str | None]:
    """The query is embedded as the fixed vector; the models it was asked in are kept."""
    asked: list[str | None] = []

    async def embed(
        query: str, *, model: str | None = None, dimensions: int | None = None
    ) -> list[float]:
        asked.append(model)
        return _query()

    monkeypatch.setattr(retrieval, "embed_rag_query_cached", embed)
    return asked


# --------------------------------------------------------------------------- the exact list


async def test_a_space_s_ready_documents_are_listed_in_name_order_with_their_opening(
    async_engine: AsyncEngine, committed_user_ids: list[UUID]
) -> None:
    owner = await commit_owner(async_engine, committed_user_ids)
    held = await _space(
        async_engine, owner, "Club de natation", {"Fiche_T2.txt": [0.1], "Fiche_T1.txt": [0.1, 0.2]}
    )

    page = await list_documents(owner, NOTHING, limit=10, offset=0)

    assert [(d.filename, d.parts) for d in page.documents] == [
        ("Fiche_T1.txt", 2),
        ("Fiche_T2.txt", 1),
    ]
    assert [d.document_id for d in page.documents] == [held["Fiche_T1.txt"], held["Fiche_T2.txt"]]
    first = page.documents[0]
    # The opening is the document's first words, on one line; an exact list ranks nothing.
    assert first.opening == "Fiche_T1.txt — partie 1. Suite du texte."
    assert (first.space_name, first.relevance) == ("Club de natation", None)
    assert (page.total, page.offset, page.next_offset) == (2, 0, None)


async def test_the_total_is_the_whole_filtered_set_whatever_the_page(
    async_engine: AsyncEngine, committed_user_ids: list[UUID]
) -> None:
    owner = await commit_owner(async_engine, committed_user_ids)
    await _space(async_engine, owner, "Comptes", {f"Facture_{n:02d}.txt": [0.1] for n in range(7)})

    first = await list_documents(owner, NOTHING, limit=3, offset=0)
    last = await list_documents(owner, NOTHING, limit=3, offset=6)
    beyond = await list_documents(owner, NOTHING, limit=3, offset=30)

    assert (len(first.documents), first.total, first.next_offset) == (3, 7, 3)
    assert ([d.filename for d in last.documents], last.total, last.next_offset) == (
        ["Facture_06.txt"],
        7,
        None,
    )
    # A page past the end is empty, and still says how many there are.
    assert (beyond.documents, beyond.total, beyond.next_offset) == ((), 7, None)


async def test_only_ready_documents_of_the_account_s_active_spaces_are_listed(
    async_engine: AsyncEngine, committed_user_ids: list[UUID]
) -> None:
    owner = await commit_owner(async_engine, committed_user_ids)
    other = await commit_owner(async_engine, committed_user_ids)
    await _space(async_engine, owner, "Club", {"kept.txt": [0.1]})
    await _space(async_engine, owner, "Archives", {"paused.txt": [0.1]}, active=False)
    await _space(async_engine, owner, "Dépôt", {"indexing.txt": [0.1]}, status="processing")
    await _space(async_engine, other, "Theirs", {"theirs.txt": [0.1]})

    page = await list_documents(owner, NOTHING, limit=10, offset=0)

    assert ([d.filename for d in page.documents], page.total) == (["kept.txt"], 1)


async def test_a_space_is_named_by_words_of_its_name_whatever_the_accents_and_the_case(
    async_engine: AsyncEngine, committed_user_ids: list[UUID]
) -> None:
    owner = await commit_owner(async_engine, committed_user_ids)
    await _space(async_engine, owner, "Comptabilité 2025", {"facture.txt": [0.1]})
    await _space(async_engine, owner, "Club de natation", {"fiche.txt": [0.1]})

    named = await list_documents(owner, DocumentFilter(space="comptabilite"), limit=10, offset=0)
    unknown = await list_documents(owner, DocumentFilter(space="Voyages"), limit=10, offset=0)

    assert [(d.filename, d.space_name) for d in named.documents] == [
        ("facture.txt", "Comptabilité 2025")
    ]
    assert named.unknown_space is False
    # A space nobody has lists nothing, never the other spaces in its place; it says so,
    # beside the names of the spaces there are.
    assert (unknown.documents, unknown.total) == ((), 0)
    assert unknown.unknown_space is True
    assert unknown.active_spaces == ("Club de natation", "Comptabilité 2025")


async def test_a_file_name_is_matched_on_its_words_and_a_wildcard_is_a_character(
    async_engine: AsyncEngine, committed_user_ids: list[UUID]
) -> None:
    owner = await commit_owner(async_engine, committed_user_ids)
    await _space(
        async_engine,
        owner,
        "Comptes",
        {"Facture_2025-01.txt": [0.1], "Relevé_100%.txt": [0.1], "Devis.txt": [0.1]},
    )

    async def named(words: str) -> list[str]:
        page = await list_documents(owner, DocumentFilter(name_contains=words), limit=9, offset=0)
        assert page.total == len(page.documents)
        return [document.filename for document in page.documents]

    assert await named("facture") == ["Facture_2025-01.txt"]
    # Whatever the accents, in the name or in the words looked for.
    assert await named("releve") == ["Relevé_100%.txt"]
    assert await named("RELEVÉ") == ["Relevé_100%.txt"]
    # A wildcard is a character like another.
    assert await named("100%") == ["Relevé_100%.txt"]
    assert await named("%") == ["Relevé_100%.txt"]
    assert await named("_") == ["Facture_2025-01.txt", "Relevé_100%.txt"]
    assert await named("contrat") == []


async def test_an_opening_is_the_start_of_what_a_whole_read_returns_bounded(
    async_engine: AsyncEngine, committed_user_ids: list[UUID], monkeypatch: pytest.MonkeyPatch
) -> None:
    owner = await commit_owner(async_engine, committed_user_ids)
    held = await _space(async_engine, owner, "Club", {"long.txt": [0.1, 0.1]})
    own, other = settings.rag_spaces_embedding_model, "models/another-generation"
    async with AsyncSession(async_engine) as db:
        space_id = await db.scalar(
            select(RAGDocument.space_id).where(RAGDocument.id == held["long.txt"])
        )
        second = RAGDocument(
            space_id=space_id,
            user_id=owner,
            filename="second.bin",
            original_filename="second.txt",
            file_size=10,
            content_type="text/plain",
            status=RAGDocumentStatus.READY,
            chunk_count=1,
            embedding_model=own,
        )
        db.add(second)
        await db.flush()
        # A reindex under way holds a second generation beside a document's own. Its first
        # passage is never the document's opening, whichever of the two was stored first:
        # after the document's own for the first document, before it for the second.
        for document, model, content in (
            (held["long.txt"], other, "Texte d'une autre génération."),
            (second.id, other, "Texte d'une autre génération."),
            (second.id, own, "second.txt — partie 1."),
        ):
            db.add(
                RAGChunk(
                    document_id=document,
                    user_id=owner,
                    space_id=space_id,
                    chunk_index=0,
                    content=content,
                    embedding=_vector(0.1),
                    embedding_model=model,
                )
            )
            await db.flush()
        await db.commit()
    monkeypatch.setattr(settings, "rag_spaces_document_opening_chars", 12)

    page = await list_documents(owner, NOTHING, limit=5, offset=0)

    first, stored_after = page.documents
    (whole,) = await read_documents_text(owner, [held["long.txt"]])
    assert isinstance(whole, DocumentText)
    assert first.opening == " ".join(whole.text.split())[:12] == "long.txt — p"
    assert stored_after.opening == "second.txt —"
    monkeypatch.setattr(settings, "rag_spaces_document_opening_chars", 0)
    assert (await list_documents(owner, NOTHING, limit=5, offset=0)).documents[0].opening == ""


async def test_the_documents_listed_are_read_whole_in_the_order_asked_each_for_itself(
    async_engine: AsyncEngine, committed_user_ids: list[UUID]
) -> None:
    # What a listing names, a whole read takes: several documents in one call, another
    # account's answering as one that does not exist, without the others being lost.
    owner = await commit_owner(async_engine, committed_user_ids)
    other = await commit_owner(async_engine, committed_user_ids)
    mine = await _space(async_engine, owner, "Club", {"a.txt": [0.1], "b.txt": [0.1, 0.1]})
    theirs = await _space(async_engine, other, "Theirs", {"theirs.txt": [0.1]})
    page = await list_documents(owner, NOTHING, limit=10, offset=0)
    asked = [page.documents[1].document_id, theirs["theirs.txt"], page.documents[0].document_id]

    second, refused, first = await read_documents_text(owner, asked)

    assert refused is DocumentTextRefusal.NOT_FOUND
    assert isinstance(first, DocumentText) and isinstance(second, DocumentText)
    assert (first.document_id, first.filename) == (str(mine["a.txt"]), "a.txt")
    assert (second.document_id, second.filename) == (str(mine["b.txt"]), "b.txt")
    assert first.text.startswith("a.txt — partie 1.") and "b.txt — partie 2." in second.text
    assert await read_documents_text(owner, []) == []


# --------------------------------------------------------------------------- the ranking


@pytest.mark.usefixtures("asked_models")
async def test_every_document_is_ranked_by_its_best_passage_and_none_is_left_out(
    async_engine: AsyncEngine, committed_user_ids: list[UUID]
) -> None:
    owner = await commit_owner(async_engine, committed_user_ids)
    held = await _space(
        async_engine,
        owner,
        "Club",
        {"near.txt": [0.2, 0.9, 0.3], "middle.txt": [0.6], "far.txt": [0.05, 0.1]},
    )

    page = await rank_documents(owner, "les fiches de Camille", NOTHING, limit=10, offset=0)

    assert [d.filename for d in page.documents] == ["near.txt", "middle.txt", "far.txt"]
    assert [d.relevance for d in page.documents] == pytest.approx([0.9, 0.6, 0.1], abs=1e-3)
    # No threshold: a document far from the subject is still one of the set, ranked last.
    assert (page.total, page.next_offset) == (3, None)
    assert page.documents[0].document_id == held["near.txt"]
    assert (page.documents[0].parts, page.documents[0].opening) == (
        3,
        "near.txt — partie 1. Suite du texte.",
    )


@pytest.mark.usefixtures("asked_models")
async def test_a_ranking_is_read_page_by_page_under_one_exact_total(
    async_engine: AsyncEngine, committed_user_ids: list[UUID]
) -> None:
    owner = await commit_owner(async_engine, committed_user_ids)
    await _space(async_engine, owner, "Club", {f"doc_{n}.txt": [0.9 - n / 10] for n in range(5)})

    first = await rank_documents(owner, "sujet", NOTHING, limit=2, offset=0)
    second = await rank_documents(owner, "sujet", NOTHING, limit=2, offset=2)

    assert [d.filename for d in first.documents] == ["doc_0.txt", "doc_1.txt"]
    assert [d.filename for d in second.documents] == ["doc_2.txt", "doc_3.txt"]
    assert (first.total, first.next_offset, second.next_offset) == (5, 2, 4)


@pytest.mark.usefixtures("asked_models")
async def test_a_ranking_leaves_out_paused_spaces_other_accounts_and_unready_documents(
    async_engine: AsyncEngine, committed_user_ids: list[UUID]
) -> None:
    owner = await commit_owner(async_engine, committed_user_ids)
    other = await commit_owner(async_engine, committed_user_ids)
    await _space(async_engine, owner, "Club", {"kept.txt": [0.5]})
    await _space(async_engine, owner, "Archives", {"paused.txt": [0.99]}, active=False)
    await _space(async_engine, owner, "Dépôt", {"indexing.txt": [0.99]}, status="processing")
    await _space(async_engine, other, "Theirs", {"theirs.txt": [0.99]})

    page = await rank_documents(owner, "sujet", NOTHING, limit=10, offset=0)

    assert ([d.filename for d in page.documents], page.total) == (["kept.txt"], 1)


@pytest.mark.usefixtures("asked_models")
async def test_a_ranking_narrows_to_a_named_space_and_to_words_of_a_file_name(
    async_engine: AsyncEngine, committed_user_ids: list[UUID]
) -> None:
    owner = await commit_owner(async_engine, committed_user_ids)
    await _space(async_engine, owner, "Club", {"Fiche_T1.txt": [0.9], "Courrier.txt": [0.8]})
    await _space(async_engine, owner, "Comptes", {"Fiche_de_paie.txt": [0.7]})

    in_space = await rank_documents(owner, "sujet", DocumentFilter(space="club"), limit=9, offset=0)
    by_name = await rank_documents(
        owner, "sujet", DocumentFilter(name_contains="fiche"), limit=9, offset=0
    )
    nowhere = await rank_documents(
        owner, "sujet", DocumentFilter(space="Voyages"), limit=9, offset=0
    )

    assert [d.filename for d in in_space.documents] == ["Fiche_T1.txt", "Courrier.txt"]
    assert [d.filename for d in by_name.documents] == ["Fiche_T1.txt", "Fiche_de_paie.txt"]
    assert (nowhere.documents, nowhere.total) == ((), 0)


async def test_spaces_served_by_different_generations_are_one_ranking(
    async_engine: AsyncEngine, committed_user_ids: list[UUID], asked_models: list[str | None]
) -> None:
    # Each space is searched in the generation it serves; the documents are ranked together.
    owner = await commit_owner(async_engine, committed_user_ids)
    await _space(async_engine, owner, "Ancien", {"old.txt": [0.4]}, model="ranking-old-generation")
    await _space(async_engine, owner, "Neuf", {"new.txt": [0.8]}, model="ranking-new-generation")

    page = await rank_documents(owner, "sujet", NOTHING, limit=10, offset=0)

    assert [d.filename for d in page.documents] == ["new.txt", "old.txt"]
    assert sorted(model or "" for model in asked_models) == [
        "ranking-new-generation",
        "ranking-old-generation",
    ]


async def test_an_account_with_no_active_space_ranks_nothing_and_embeds_nothing(
    async_engine: AsyncEngine, committed_user_ids: list[UUID], asked_models: list[str | None]
) -> None:
    owner = await commit_owner(async_engine, committed_user_ids)
    await _space(async_engine, owner, "Archives", {"paused.txt": [0.9]}, active=False)

    page = await rank_documents(owner, "sujet", NOTHING, limit=10, offset=0)

    assert (page.documents, page.total) == ((), 0)
    assert asked_models == []


async def test_a_space_paused_while_the_subject_is_embedded_is_not_ranked(
    async_engine: AsyncEngine, committed_user_ids: list[UUID], monkeypatch: pytest.MonkeyPatch
) -> None:
    # The ranking reads in the search's own snapshot discipline: what it ranks is what the
    # account's chat searches at the instant of the read, never what it did before the wait.
    owner = await commit_owner(async_engine, committed_user_ids)
    await _space(async_engine, owner, "Club", {"kept.txt": [0.5]})
    await _space(async_engine, owner, "Comptes", {"paused meanwhile.txt": [0.9]})

    async def embed(
        query: str, *, model: str | None = None, dimensions: int | None = None
    ) -> list[float]:
        async with AsyncSession(async_engine) as writer:
            await writer.execute(
                update(RAGSpace)
                .where(RAGSpace.user_id == owner, RAGSpace.name == "Comptes")
                .values(is_active=False)
            )
            await writer.commit()
        return _query()

    monkeypatch.setattr(retrieval, "embed_rag_query_cached", embed)

    page = await rank_documents(owner, "sujet", NOTHING, limit=10, offset=0)

    assert ([d.filename for d in page.documents], page.total) == (["kept.txt"], 1)
    assert page.active_spaces == ("Club",)


async def test_a_ranking_s_embedding_is_filed_for_its_account_and_its_turn(
    async_engine: AsyncEngine, committed_user_ids: list[UUID], monkeypatch: pytest.MonkeyPatch
) -> None:
    owner = await commit_owner(async_engine, committed_user_ids)
    await _space(async_engine, owner, "Club", {"kept.txt": [0.5]})
    filed: list[tuple[str, str | None]] = []

    async def embed(
        query: str, *, model: str | None = None, dimensions: int | None = None
    ) -> list[float]:
        context = get_embedding_context()
        assert context is not None
        filed.append((context.user_id, context.run_id))
        return _query()

    monkeypatch.setattr(retrieval, "embed_rag_query_cached", embed)
    outer = get_embedding_context()
    set_embedding_context(user_id="the-caller", session_id="the-caller-s-session")
    caller = get_embedding_context()
    try:
        await rank_documents(owner, "sujet", NOTHING, limit=10, offset=0, run_id="run-of-the-turn")

        assert filed == [(str(owner), "run-of-the-turn")]
        # The caller's own accounting identity is handed back, the very object.
        assert get_embedding_context() is caller
    finally:
        restore_embedding_context(outer)


@pytest.mark.usefixtures("asked_models")
async def test_a_passage_of_a_generation_its_space_does_not_serve_ranks_nothing(
    async_engine: AsyncEngine, committed_user_ids: list[UUID]
) -> None:
    # A space that declares the generation it serves, while passages of another one sit
    # beside them with the same dimensions (a rebuild under way). They were not embedded as
    # the subject was: they rank nothing.
    owner = await commit_owner(async_engine, committed_user_ids)
    held = await _space(
        async_engine,
        owner,
        "Club",
        {"kept.txt": [0.4]},
        model=settings.rag_spaces_embedding_model,
    )
    async with AsyncSession(async_engine) as db:
        space_id = await db.scalar(
            select(RAGDocument.space_id).where(RAGDocument.id == held["kept.txt"])
        )
        db.add(
            RAGChunk(
                document_id=held["kept.txt"],
                user_id=owner,
                space_id=space_id,
                chunk_index=0,
                content="Texte d'une autre génération.",
                embedding=_vector(0.99),
                embedding_model="models/another-generation",
            )
        )
        await db.commit()

    page = await rank_documents(owner, "sujet", NOTHING, limit=10, offset=0)

    assert [(d.filename, d.relevance) for d in page.documents] == [("kept.txt", 0.4)]


async def test_a_space_nobody_has_ranks_nothing_and_buys_no_embedding(
    async_engine: AsyncEngine, committed_user_ids: list[UUID], asked_models: list[str | None]
) -> None:
    owner = await commit_owner(async_engine, committed_user_ids)
    await _space(async_engine, owner, "Club", {"kept.txt": [0.5]})

    page = await rank_documents(owner, "sujet", DocumentFilter(space="Voyages"), limit=10, offset=0)

    assert (page.documents, page.total, page.unknown_space) == ((), 0, True)
    assert page.active_spaces == ("Club",)
    assert asked_models == []


@pytest.mark.usefixtures("asked_models")
async def test_a_row_another_account_owns_is_never_listed_nor_ranked(
    async_engine: AsyncEngine, committed_user_ids: list[UUID]
) -> None:
    # Rows that should not exist: another account's document filed in this account's
    # space, and another account's passage filed under this account's document. The
    # readings are held to the account's own rows, whatever a space holds.
    owner = await commit_owner(async_engine, committed_user_ids)
    other = await commit_owner(async_engine, committed_user_ids)
    held = await _space(async_engine, owner, "Club", {"mine.txt": [0.5]})
    own = settings.rag_spaces_embedding_model
    async with AsyncSession(async_engine) as db:
        space_id = await db.scalar(
            select(RAGDocument.space_id).where(RAGDocument.id == held["mine.txt"])
        )
        foreign = RAGDocument(
            space_id=space_id,
            user_id=other,
            filename="theirs.bin",
            original_filename="theirs.txt",
            file_size=10,
            content_type="text/plain",
            status=RAGDocumentStatus.READY,
            chunk_count=1,
            embedding_model=own,
        )
        db.add(foreign)
        await db.flush()
        for document, place in ((foreign.id, 0), (held["mine.txt"], 7)):
            db.add(
                RAGChunk(
                    document_id=document,
                    user_id=other,
                    space_id=space_id,
                    chunk_index=place,
                    content="Le texte d'un autre compte.",
                    embedding=_vector(0.99),
                    embedding_model=own,
                )
            )
        await db.commit()

    listed = await list_documents(owner, NOTHING, limit=10, offset=0)
    named = await list_documents(owner, DocumentFilter(name_contains="txt"), limit=10, offset=0)
    ranked = await rank_documents(owner, "sujet", NOTHING, limit=10, offset=0)

    for page in (listed, named, ranked):
        assert ([d.filename for d in page.documents], page.total) == (["mine.txt"], 1)
    assert ranked.documents[0].relevance == 0.5
