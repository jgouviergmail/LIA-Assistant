"""Native edits remain immutable, owned and replayable through saves and restoration."""

from uuid import UUID, uuid4

import pytest
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from src.core.config import settings
from src.core.exceptions import BaseAPIException
from src.domains.writing.exports import render_file
from src.domains.writing.schemas import (
    CreateDocument,
    DuplicateDocument,
    RestoreDocument,
    SaveDocument,
    WordReplacement,
)
from src.domains.writing.service import WritingService
from src.domains.writing.structure_writer import commit_native_edit
from src.domains.writing.word_files import import_word, new_word
from src.domains.writing.word_insertions import InsertWord, insert_word
from src.domains.writing.word_layout import read_word_presentation
from tests.helpers.committed_users import commit_owner

pytestmark = pytest.mark.integration


async def test_native_table_survives_save_replay_restore_and_keeps_original(
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "writing_enabled", True)
    monkeypatch.setattr(settings, "writing_docx_enabled", True)
    owner = await commit_owner(async_engine, committed_user_ids)
    stranger = await commit_owner(async_engine, committed_user_ids)
    payload, original = new_word(
        CreateDocument(command_id=uuid4(), title="Draft", format="docx", text="Before after")
    )
    async with AsyncSession(async_engine) as db:
        first = await WritingService(db).create(owner, payload, original=original)
        await db.commit()
    command = InsertWord(
        command_id=uuid4(),
        expected_revision=1,
        block_id=0,
        offset=6,
        kind="table",
        rows=2,
        columns=2,
    )
    changed = insert_word(original, command)
    imported = import_word(command.command_id, "document.docx", changed)
    async with AsyncSession(async_engine) as db:
        second = await commit_native_edit(
            db, owner, first.document.id, command, changed, imported=imported
        )
        await db.commit()
    async with AsyncSession(async_engine) as db:
        service = WritingService(db)
        replay = await commit_native_edit(
            db, owner, first.document.id, command, changed, imported=imported
        )
        assert replay.document.revision == second.document.revision == 2
        saved = await service.save(
            owner,
            first.document.id,
            SaveDocument(
                command_id=uuid4(),
                expected_revision=2,
                word_edits=[WordReplacement(id=1, text="Cell")],
            ),
        )
        source = await service.native_source(owner, saved)
        exported = await render_file(saved, source)
        assert "Cell" in saved.text
        assert len(read_word_presentation(exported.content).structure) == 3
        assert await service.original(owner, first.document.id) == original
        restored = await service.restore(
            owner,
            first.document.id,
            RestoreDocument(command_id=uuid4(), expected_revision=3, source_revision=1),
        )
        assert (
            await render_file(restored, await service.native_source(owner, restored))
        ).content == original
        old = await service.read(owner, first.document.id, 3)
        assert (
            await render_file(old, await service.native_source(owner, old))
        ).content == exported.content
        duplicate = await service.duplicate(
            owner,
            first.document.id,
            DuplicateDocument(command_id=uuid4(), expected_revision=3, title="Copy"),
        )
        assert await service.original(owner, duplicate.document.id) == original
        assert (
            await render_file(duplicate, await service.native_source(owner, duplicate))
        ).content == exported.content
        await db.commit()
    async with AsyncSession(async_engine) as db:
        with pytest.raises(BaseAPIException) as refused:
            await commit_native_edit(
                db, stranger, first.document.id, command, changed, imported=imported
            )
        assert refused.value.status_code == 404
