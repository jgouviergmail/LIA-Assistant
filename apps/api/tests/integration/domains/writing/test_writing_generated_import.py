"""An explicit copy of LIA's generated Word file starts an independent draft."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from src.core.config import settings
from src.core.exceptions import BaseAPIException
from src.domains.attachments.models import Attachment, AttachmentOrigin, AttachmentStatus
from src.domains.users.models import User
from src.domains.writing import router
from src.domains.writing.schemas import CreateDocument, ImportGeneratedDocument
from src.domains.writing.service import WritingService
from src.domains.writing.word_files import new_word
from tests.helpers.committed_users import commit_owner

pytestmark = pytest.mark.integration


async def test_only_the_owner_can_open_a_generated_word_file_as_a_draft(
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    monkeypatch.setattr(settings, "writing_enabled", True)
    monkeypatch.setattr(settings, "writing_docx_enabled", True)
    monkeypatch.setattr(settings, "attachments_storage_path", str(tmp_path))
    owner = await commit_owner(async_engine, committed_user_ids)
    other = await commit_owner(async_engine, committed_user_ids)
    _, source = new_word(
        CreateDocument(command_id=uuid4(), title="Report", format="docx", text="Draft from LIA")
    )
    asset_id = uuid4()
    relative_path = f"{owner}/{asset_id}.docx"
    (tmp_path / str(owner)).mkdir()
    (tmp_path / relative_path).write_bytes(source)

    @asynccontextmanager
    async def session() -> AsyncIterator[AsyncSession]:
        async with AsyncSession(async_engine, expire_on_commit=False) as db, db.begin():
            yield db

    monkeypatch.setattr(router, "get_db_context", session)
    async with session() as db:
        db.add(
            Attachment(
                id=asset_id,
                user_id=owner,
                original_filename="report.docx",
                stored_filename=f"{asset_id}.docx",
                content_type="document",
                mime_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                file_size=len(source),
                file_path=relative_path,
                origin=AttachmentOrigin.GENERATED_DOCUMENT.value,
                status=AttachmentStatus.READY,
            )
        )
        author = await db.get(User, owner)
        stranger = await db.get(User, other)
    assert author is not None and stranger is not None
    request = ImportGeneratedDocument(command_id=uuid4(), attachment_id=asset_id)
    with pytest.raises(BaseAPIException) as refused:
        await router.import_generated_document(request, stranger)
    assert refused.value.status_code == 404
    draft = await router.import_generated_document(request, author)
    replay = await router.import_generated_document(request, author)
    assert draft.document.id == replay.document.id
    assert draft.text == "Draft from LIA"
    reopened = await router.read_document(draft.document.id, None, author)
    assert len(reopened.word_layout) == len(reopened.word_blocks) == 1
    assert reopened.to_content() == draft.to_content()
    assert reopened.document.revision == draft.document.revision
    with pytest.raises(BaseAPIException) as hidden:
        await router.read_document(draft.document.id, None, stranger)
    assert hidden.value.status_code == 404
    async with session() as db:
        assert await WritingService(db).original(owner, draft.document.id) == source
    assert (tmp_path / relative_path).read_bytes() == source
