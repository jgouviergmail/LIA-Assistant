"""Every list of documents says whether each original is still stored (ADR-395).

On 2026-11-19 the production instance listed and searched 2 635 documents whose
originals had been erased with the container; the composer offered them, and
the copy answered « not found ». The composer's catalogue (shared with the
assistant's space reader) and the assistant's page of a space now carry the
fact, read through one door, on real PostgreSQL rows.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.domains.rag_spaces.document_catalogue import read_document_catalogue
from src.domains.rag_spaces.models import RAGDocument, RAGDocumentStatus, RAGSpace
from src.domains.rag_spaces.ui_queries import documents_page
from tests.fixtures.factories import UserFactory

pytestmark = pytest.mark.integration


async def _seed(db: AsyncSession, storage: Path) -> tuple[RAGSpace, dict[str, RAGDocument]]:
    user = UserFactory.create()
    db.add(user)
    await db.flush()
    space = RAGSpace(name="Health", user_id=user.id, is_active=True)
    db.add(space)
    await db.flush()
    documents: dict[str, RAGDocument] = {}
    for name in ("kept.pdf", "erased.pdf"):
        doc = RAGDocument(
            space_id=space.id,
            user_id=user.id,
            filename=name,
            original_filename=name,
            file_size=4,
            content_type="application/pdf",
            status=RAGDocumentStatus.READY,
        )
        db.add(doc)
        documents[name] = doc
    await db.commit()
    directory = storage / str(user.id) / str(space.id)
    directory.mkdir(parents=True)
    (directory / "kept.pdf").write_bytes(b"%PDF")
    return space, documents


async def test_the_composer_catalogue_says_which_original_is_gone(
    async_session: AsyncSession, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(settings, "rag_spaces_storage_path", str(tmp_path))
    space, documents = await _seed(async_session, tmp_path)

    catalogue = await read_document_catalogue(
        async_session, space.user_id, q=None, limit=10, offset=0
    )

    by_name = {item.original_filename: item.original_available for item in catalogue.items}
    assert by_name == {"kept.pdf": True, "erased.pdf": False}
    assert catalogue.total == 2


async def test_the_assistant_page_of_a_space_says_it_too(
    async_session: AsyncSession, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(settings, "rag_spaces_storage_path", str(tmp_path))
    space, documents = await _seed(async_session, tmp_path)

    rows, total = await documents_page(async_session, space.id, limit=10, offset=0)

    by_id = {row.id: row.original_available for row in rows}
    assert by_id == {documents["kept.pdf"].id: True, documents["erased.pdf"].id: False}
    assert total == 2
