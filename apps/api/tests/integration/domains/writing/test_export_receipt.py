"""Frozen export content and an acknowledged effect have one durable identity."""

from uuid import UUID, uuid4

import pytest
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from src.core.config import settings
from src.core.exceptions import BaseAPIException
from src.domains.writing.exports import ExportCommand, WritingExports
from src.domains.writing.schemas import CreateDocument, SaveDocument
from src.domains.writing.service import WritingService
from src.domains.writing.word_files import new_word
from tests.helpers.committed_users import commit_owner

pytestmark = pytest.mark.integration


async def test_a_lost_export_ack_does_not_create_a_second_copy(
    async_engine: AsyncEngine, committed_user_ids: list[UUID], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "writing_enabled", True)
    owner = await commit_owner(async_engine, committed_user_ids)
    async with AsyncSession(async_engine) as db:
        doc = (
            await WritingService(db).create(
                owner,
                CreateDocument(
                    command_id=uuid4(),
                    title="Private",
                    format="txt",
                    text="first saved version",
                ),
            )
        ).document.id
        await db.commit()
    command = ExportCommand(
        command_id=uuid4(), revision=1, destination="knowledge", space_id=uuid4()
    )
    async with AsyncSession(async_engine) as db:
        receipt, ticket = await WritingExports(db).claim(owner, doc, command)
        await db.commit()
    assert ticket is not None and ticket.snapshot.text == "first saved version"
    async with AsyncSession(async_engine) as db:
        await WritingService(db).save(
            owner, doc, SaveDocument(command_id=uuid4(), expected_revision=1, text="later text")
        )
        await db.commit()
    async with AsyncSession(async_engine) as db:
        again, second_ticket = await WritingExports(db).claim(owner, doc, command)
        assert second_ticket is None and again.id == receipt.id and again.revision == 1


@pytest.mark.parametrize("native_revisions", [True, None])
async def test_a_word_copy_with_pending_or_unknown_native_review_is_refused(
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
    monkeypatch: pytest.MonkeyPatch,
    native_revisions: bool | None,
) -> None:
    monkeypatch.setattr(settings, "writing_enabled", True)
    monkeypatch.setattr(settings, "writing_docx_enabled", True)
    owner = await commit_owner(async_engine, committed_user_ids)
    imported, original = new_word(
        CreateDocument(command_id=uuid4(), title="Draft", format="docx", text="Draft body")
    )
    pending = imported.model_copy(update={"has_native_revisions": native_revisions})
    async with AsyncSession(async_engine) as db:
        created = await WritingService(db).create(owner, pending, original=original)
        await db.commit()
    async with AsyncSession(async_engine) as db:
        with pytest.raises(BaseAPIException) as error:
            await WritingExports(db).claim(
                owner,
                created.document.id,
                ExportCommand(
                    command_id=uuid4(), revision=1, destination="knowledge", space_id=uuid4()
                ),
            )
        detail: object = error.value.detail
        assert (
            isinstance(detail, dict) and detail.get("error_code") == "writing_word_review_pending"
        )
