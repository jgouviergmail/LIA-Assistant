"""Native packages keep receipt authority and independently restorable immutable revisions."""

import asyncio
from io import BytesIO
from uuid import UUID, uuid4

import pytest
from docx import Document
from PIL import Image
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from src.core.config import settings
from src.core.exceptions import BaseAPIException
from src.domains.writing.exports import render_file
from src.domains.writing.native_writer import commit_native_document, prepare_native_change
from src.domains.writing.schemas import (
    CreateDocument,
    DuplicateDocument,
    RestoreDocument,
    SaveNativeDocument,
)
from src.domains.writing.service import WritingService
from src.domains.writing.word_files import new_word
from tests.helpers.committed_users import commit_owner

pytestmark = pytest.mark.integration


def _edit(raw: bytes, text: str) -> bytes:
    doc = Document(BytesIO(raw))
    doc.paragraphs[0].runs[0].text = text
    result = BytesIO()
    doc.save(result)
    return result.getvalue()


async def test_native_save_replay_restore_duplicate_and_old_exports_are_independent(
    async_engine: AsyncEngine, committed_user_ids: list[UUID], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "writing_enabled", True)
    monkeypatch.setattr(settings, "writing_docx_enabled", True)
    owner = await commit_owner(async_engine, committed_user_ids)
    stranger = await commit_owner(async_engine, committed_user_ids)
    payload, original = new_word(
        CreateDocument(command_id=uuid4(), title="Native draft", format="docx", text="Before")
    )
    async with AsyncSession(async_engine) as db:
        first = await WritingService(db).create(owner, payload, original=original)
        await db.commit()
    command = SaveNativeDocument(command_id=uuid4(), expected_revision=1, title="Native draft")
    changed = _edit(original, "After 🌿")
    prepared = prepare_native_change(first, original, changed, command)
    async with AsyncSession(async_engine) as db:
        second = await commit_native_document(
            db, owner, first.document.id, command, changed, prepared
        )
        await db.commit()
    assert second.document.revision == 2 and second.word_source_delta is not None
    assert "word/media/" not in " ".join(second.word_source_delta.changed_names)
    async with AsyncSession(async_engine) as db:
        replay = await commit_native_document(
            db, owner, first.document.id, command, changed, prepared
        )
        assert replay.document.revision == 2
        source = await WritingService(db).native_source(owner, second)
        await db.commit()
    assert (await render_file(second, source)).content
    noop = SaveNativeDocument(command_id=uuid4(), expected_revision=2, title="Native draft")
    noop_content = prepare_native_change(second, source, changed, noop)
    async with AsyncSession(async_engine) as db:
        same = await commit_native_document(
            db, owner, first.document.id, noop, changed, noop_content
        )
        assert same.document.revision == 2
        await db.commit()
    # Retrying a UUID with different bytes must not reuse another write's receipt.
    async with AsyncSession(async_engine) as db:
        with pytest.raises(BaseAPIException, match="writing_command_reused"):
            await commit_native_document(db, owner, first.document.id, command, original, prepared)
        await db.rollback()

    async with AsyncSession(async_engine) as db:
        service = WritingService(db)
        restored = await service.restore(
            owner,
            first.document.id,
            RestoreDocument(command_id=uuid4(), expected_revision=2, source_revision=1),
        )
        copy = await service.duplicate(
            owner,
            first.document.id,
            DuplicateDocument(command_id=uuid4(), expected_revision=2, title="Independent copy"),
        )
        restored_source = await service.native_source(owner, restored)
        old = await service.read(owner, first.document.id, 2)
        old_source = await service.native_source(owner, old)
        copied_source = await service.native_source(owner, copy)
        assert await service.original(owner, copy.document.id) == original
        await db.commit()
    assert (await render_file(restored, restored_source)).content == original
    assert (await render_file(old, old_source)).content == (
        await render_file(copy, copied_source)
    ).content
    assert old.text == copy.text == "After 🌿"
    assert copy.word_source_revision is None
    assert copy.word_source_delta == old.word_source_delta
    async with AsyncSession(async_engine) as db:
        with pytest.raises(BaseAPIException) as denied:
            await commit_native_document(
                db, stranger, first.document.id, noop, changed, noop_content
            )
        assert denied.value.status_code == 404
        await db.rollback()
    # A stale editor cannot overwrite a restored head, even with an admitted package.
    async with AsyncSession(async_engine) as db:
        stale = noop.model_copy(update={"command_id": uuid4()})
        with pytest.raises(BaseAPIException, match="writing_revision_conflict"):
            await commit_native_document(db, owner, first.document.id, stale, changed, noop_content)
        await db.rollback()


async def test_two_native_writers_have_one_winner_and_quota_rollback_keeps_that_head(
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "writing_enabled", True)
    monkeypatch.setattr(settings, "writing_docx_enabled", True)
    owner = await commit_owner(async_engine, committed_user_ids)
    payload, original = new_word(
        CreateDocument(command_id=uuid4(), title="Native draft", format="docx", text="Before")
    )
    async with AsyncSession(async_engine) as db:
        first = await WritingService(db).create(owner, payload, original=original)
        await db.commit()

    async def attempt(text: str) -> int:
        command = SaveNativeDocument(command_id=uuid4(), expected_revision=1, title="Native draft")
        raw = _edit(original, text)
        content = prepare_native_change(first, original, raw, command)
        async with AsyncSession(async_engine) as db:
            try:
                result = await commit_native_document(
                    db, owner, first.document.id, command, raw, content
                )
                await db.commit()
                return result.document.revision
            except BaseAPIException as error:
                await db.rollback()
                assert error.status_code == 409
                return 0

    assert sorted(await asyncio.gather(attempt("First"), attempt("Second"))) == [0, 2]
    async with AsyncSession(async_engine) as db:
        service = WritingService(db)
        before = await service.read(owner, first.document.id)
        source = await service.native_source(owner, before)
        await db.commit()
    command = SaveNativeDocument(command_id=uuid4(), expected_revision=2, title="Native draft")
    raw = _edit(original, "Refused by storage quota")
    content = prepare_native_change(before, source, raw, command)
    monkeypatch.setattr(settings, "writing_max_storage_bytes", 1)
    async with AsyncSession(async_engine) as db:
        with pytest.raises(BaseAPIException, match="writing_storage_quota"):
            await commit_native_document(db, owner, first.document.id, command, raw, content)
        await db.rollback()
    async with AsyncSession(async_engine) as db:
        current = await WritingService(db).read(owner, first.document.id)
        assert current.document.revision == 2 and current.text == before.text


async def test_binary_baseline_is_stored_once_and_survives_noop_restore_and_duplicate(
    async_engine: AsyncEngine, committed_user_ids: list[UUID], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "writing_enabled", True)
    monkeypatch.setattr(settings, "writing_docx_enabled", True)
    owner = await commit_owner(async_engine, committed_user_ids)
    payload, original = new_word(
        CreateDocument(command_id=uuid4(), title="Native pictures", format="docx", text="Before")
    )
    async with AsyncSession(async_engine) as db:
        first = await WritingService(db).create(owner, payload, original=original)
        await db.commit()
    picture = BytesIO()
    with Image.new("RGB", (20, 20), (30, 70, 120)) as image:
        image.save(picture, format="PNG")
    package = Document(BytesIO(original))
    package.add_picture(BytesIO(picture.getvalue()))
    output = BytesIO()
    package.save(output)
    inserted = output.getvalue()
    command = SaveNativeDocument(command_id=uuid4(), expected_revision=1, title="Native pictures")
    content = prepare_native_change(first, original, inserted, command)
    assert content.word_source_revision == 2 and content.word_source_base64 is not None
    assert content.word_source_delta is None
    async with AsyncSession(async_engine) as db:
        second = await commit_native_document(
            db, owner, first.document.id, command, inserted, content
        )
        baseline = await WritingService(db).native_source(owner, second)
        await db.commit()
    assert baseline == inserted
    noop = command.model_copy(update={"command_id": uuid4(), "expected_revision": 2})
    unchanged = prepare_native_change(second, baseline, inserted, noop)
    async with AsyncSession(async_engine) as db:
        same = await commit_native_document(db, owner, first.document.id, noop, inserted, unchanged)
        assert same.document.revision == 2
        await db.commit()
    changed = _edit(inserted, "After with picture")
    third_command = noop.model_copy(update={"command_id": uuid4()})
    delta = prepare_native_change(second, baseline, changed, third_command)
    assert delta.word_source_revision == 2 and delta.word_source_base64 is None
    assert delta.word_source_delta is not None
    assert not any(name.startswith("word/media/") for name in delta.word_source_delta.changed_names)
    async with AsyncSession(async_engine) as db:
        third = await commit_native_document(
            db, owner, first.document.id, third_command, changed, delta
        )
        service = WritingService(db)
        await service.restore(
            owner,
            first.document.id,
            RestoreDocument(
                command_id=uuid4(),
                expected_revision=3,
                source_revision=1,
            ),
        )
        copy = await service.duplicate(
            owner,
            first.document.id,
            DuplicateDocument(
                command_id=uuid4(),
                expected_revision=3,
                title="Independent picture copy",
            ),
        )
        old = await service.read(owner, first.document.id, 2)
        old_source = await service.native_source(owner, old)
        third_source = await service.native_source(owner, third)
        copy_source = await service.native_source(owner, copy)
        assert await service.original(owner, copy.document.id) == original
        await db.commit()
    assert (await render_file(old, old_source)).content == inserted
    exported = (await render_file(third, third_source)).content
    assert (await render_file(copy, copy_source)).content == exported
    assert len(Document(BytesIO(exported)).inline_shapes) == 1
    assert Document(BytesIO(exported)).paragraphs[0].text == "After with picture"
