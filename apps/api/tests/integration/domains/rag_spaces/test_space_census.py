"""The knowledge spaces' census counts the rows that exist, whoever created them.

The gauges it feeds used to be moved at each event by the worker that served it, so a
restart reset them and a deletion of an older row took them negative. The reading is an
aggregate over the tables (ADR-185): a system space and its documents belong to no account
and are left out, a paused space counts as a space and not as an active one, and every
document status is present. Real PostgreSQL: the ``FILTER`` clause and the join are the
reading. The database is shared with other tests, so every assertion is on what this test's
own rows ADD to the census.
"""

from __future__ import annotations

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from src.domains.rag_spaces.census import DOCUMENT_STATUSES, SpaceCensus, space_census
from src.domains.rag_spaces.models import (
    RAGDocument,
    RAGDocumentStatus,
    RAGMailSource,
    RAGSpace,
)
from tests.fixtures.factories import UserFactory

pytestmark = pytest.mark.integration


async def _document(db: AsyncSession, space: RAGSpace, name: str, status: str) -> None:
    db.add(
        RAGDocument(
            space_id=space.id,
            user_id=space.user_id,
            filename=f"{name}.bin",
            original_filename=name,
            file_size=10,
            content_type="text/plain",
            status=status,
        )
    )
    await db.flush()


def _added(before: SpaceCensus, after: SpaceCensus) -> SpaceCensus:
    return SpaceCensus(
        spaces=after.spaces - before.spaces,
        active_spaces=after.active_spaces - before.active_spaces,
        documents_by_status={
            status: after.documents_by_status[status] - before.documents_by_status[status]
            for status in DOCUMENT_STATUSES
        },
        drive_sources=after.drive_sources - before.drive_sources,
        mail_sources=after.mail_sources - before.mail_sources,
    )


async def test_counts_the_accounts_spaces_documents_and_sources(
    async_session: AsyncSession,
) -> None:
    before = await space_census(async_session)

    user = UserFactory.create()
    async_session.add(user)
    await async_session.flush()
    active = RAGSpace(name="Contracts", user_id=user.id, is_active=True)
    paused = RAGSpace(name="Archive", user_id=user.id, is_active=False)
    system = RAGSpace(name="lia-faq-census", user_id=None, is_system=True, is_active=True)
    async_session.add_all([active, paused, system])
    await async_session.flush()
    await _document(async_session, active, "lease.pdf", RAGDocumentStatus.READY)
    await _document(async_session, active, "indexing.pdf", RAGDocumentStatus.PROCESSING)
    await _document(async_session, paused, "old lease.pdf", RAGDocumentStatus.READY)
    await _document(async_session, paused, "broken.pdf", RAGDocumentStatus.ERROR)
    await _document(async_session, system, "faq.md", RAGDocumentStatus.READY)
    async_session.add(
        RAGMailSource(
            space_id=active.id,
            user_id=user.id,
            label_id="Label_1",
            label_name="Invoices",
        )
    )
    await async_session.flush()

    added = _added(before, await space_census(async_session))

    assert added.spaces == 2
    assert added.active_spaces == 1
    assert added.documents_by_status == {
        RAGDocumentStatus.PENDING: 0,
        RAGDocumentStatus.PROCESSING: 1,
        RAGDocumentStatus.READY: 2,
        RAGDocumentStatus.ERROR: 1,
        RAGDocumentStatus.REINDEXING: 0,
    }
    assert added.drive_sources == 0
    assert added.mail_sources == 1


async def test_a_deleted_space_leaves_the_census(async_session: AsyncSession) -> None:
    user = UserFactory.create()
    async_session.add(user)
    await async_session.flush()
    space = RAGSpace(name="Short lived", user_id=user.id, is_active=True)
    async_session.add(space)
    await async_session.flush()
    await _document(async_session, space, "note.txt", RAGDocumentStatus.READY)
    held = await space_census(async_session)

    await async_session.delete(space)
    await async_session.flush()

    removed = _added(held, await space_census(async_session))
    assert removed.spaces == -1
    assert removed.active_spaces == -1
    assert removed.documents_by_status[RAGDocumentStatus.READY] == -1
