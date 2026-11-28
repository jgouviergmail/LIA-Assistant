"""A space document read whole, on real PostgreSQL (owner request 2026-11-26).

Only the account's own documents are read: another account's answers as one that does not exist;
a document still indexing says so; the text is the passages of the document's OWN generation, in
their order, each overlap removed (a reindex may hold a second generation beside it).
"""

from __future__ import annotations

from uuid import UUID

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from src.domains.rag_spaces.document_text import DocumentTextRefusal, document_text_of
from src.domains.rag_spaces.models import RAGChunk, RAGDocument, RAGDocumentStatus, RAGSpace
from tests.fixtures.factories import UserFactory

pytestmark = pytest.mark.integration

_MODEL = "models/gemini-embedding-001"
_OTHER_MODEL = "models/text-embedding-004"


async def _document(
    db: AsyncSession, space: RAGSpace, status: str, passages: list[str], model: str = _MODEL
) -> RAGDocument:
    document = RAGDocument(
        space_id=space.id,
        user_id=space.user_id,
        filename="pv.bin",
        original_filename="PV AG 2017.docx",
        file_size=10,
        content_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        status=status,
        embedding_model=model,
    )
    db.add(document)
    await db.flush()
    # Stored out of order: the reading order is the chunk index, never the insertion.
    for index in reversed(range(len(passages))):
        db.add(
            RAGChunk(
                document_id=document.id,
                space_id=space.id,
                user_id=space.user_id,
                chunk_index=index,
                content=passages[index],
                embedding=[0.1, 0.2, 0.3],
                embedding_model=model,
            )
        )
    await db.flush()
    return document


async def _spaces(db: AsyncSession) -> tuple[RAGSpace, RAGSpace, UUID]:
    owner, other = UserFactory.create(), UserFactory.create()
    db.add_all([owner, other])
    await db.flush()
    mine = RAGSpace(name="Copro", user_id=owner.id, is_active=True)
    theirs = RAGSpace(name="Theirs", user_id=other.id, is_active=True)
    db.add_all([mine, theirs])
    await db.flush()
    return mine, theirs, owner.id


_PASSAGES = [
    "Résolution 11-3 : le calendrier des appels de fonds travaux est adopté.",
    "appels de fonds travaux est adopté. Résolution 11-4 : le mandat du syndic est renouvelé.",
]


async def test_the_owner_reads_the_whole_text_in_order(async_session: AsyncSession) -> None:
    mine, _, owner = await _spaces(async_session)
    document = await _document(async_session, mine, RAGDocumentStatus.READY, _PASSAGES)
    # A second generation beside it (a reindex under way) is never read with it.
    await async_session.execute(
        RAGChunk.__table__.insert().values(
            document_id=document.id,
            space_id=mine.id,
            user_id=mine.user_id,
            chunk_index=0,
            content="Ancienne génération.",
            embedding=[0.4, 0.5],
            embedding_model=_OTHER_MODEL,
        )
    )
    await async_session.commit()

    read = await document_text_of(async_session, owner, document.id)

    assert not isinstance(read, DocumentTextRefusal)
    assert read.text == (
        "Résolution 11-3 : le calendrier des appels de fonds travaux est adopté. "
        "Résolution 11-4 : le mandat du syndic est renouvelé."
    )
    assert (read.filename, read.space_name) == ("PV AG 2017.docx", "Copro")


async def test_another_account_s_document_does_not_exist(async_session: AsyncSession) -> None:
    mine, theirs, owner = await _spaces(async_session)
    document = await _document(async_session, theirs, RAGDocumentStatus.READY, _PASSAGES)
    await async_session.commit()

    read = await document_text_of(async_session, owner, document.id)

    assert read is DocumentTextRefusal.NOT_FOUND


async def test_a_document_still_indexing_says_so(async_session: AsyncSession) -> None:
    mine, _, owner = await _spaces(async_session)
    document = await _document(async_session, mine, RAGDocumentStatus.PROCESSING, _PASSAGES)
    await async_session.commit()

    read = await document_text_of(async_session, owner, document.id)

    assert read is DocumentTextRefusal.NOT_READY
