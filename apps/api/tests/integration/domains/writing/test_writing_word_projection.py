"""Projection upgrades preserve receipt replay and the exact retained Word source."""

from io import BytesIO
from uuid import UUID, uuid4

import pytest
from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from src.core.config import settings
from src.core.exceptions import BaseAPIException
from src.domains.writing.exports import render_file
from src.domains.writing.schemas import SaveDocument
from src.domains.writing.service import WritingService
from src.domains.writing.word_files import import_word
from tests.helpers.committed_users import commit_owner

pytestmark = pytest.mark.integration


def _source(text: str) -> bytes:
    document = Document()
    paragraph = document.add_paragraph(text)
    tabs = OxmlElement("w:tabs")
    stop = OxmlElement("w:tab")
    stop.set(qn("w:val"), "right")
    stop.set(qn("w:pos"), "9062")
    tabs.append(stop)
    paragraph._p.get_or_add_pPr().append(tabs)
    stream = BytesIO()
    document.save(stream)
    return stream.getvalue()


async def test_a_pre_upgrade_upload_replays_without_reinterpreting_its_revision(
    async_engine: AsyncEngine, committed_user_ids: list[UUID], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "writing_enabled", True)
    monkeypatch.setattr(settings, "writing_docx_enabled", True)
    owner = await commit_owner(async_engine, committed_user_ids)
    raw = _source("Entry\t2")
    modern = import_word(uuid4(), "toc.docx", raw)
    legacy_blocks = (modern.word_blocks[0].model_copy(update={"text": "\tEntry\t2"}),)
    legacy = modern.model_copy(
        update={
            "word_blocks": legacy_blocks,
            "text": legacy_blocks[0].text,
            "word_projection_version": 1,
        }
    )
    async with AsyncSession(async_engine) as db:
        initial = await WritingService(db).create(owner, legacy, original=raw)
        await db.commit()
    async with AsyncSession(async_engine) as db:
        service = WritingService(db)
        replay = await service.create(owner, modern, original=raw)
        assert replay.document.id == initial.document.id
        assert replay.document.revision == 1
        assert replay.word_projection_version == 1
        assert replay.text == legacy.text
        assert (await render_file(replay, raw)).content == raw
        saved = await service.save(
            owner,
            initial.document.id,
            SaveDocument(
                command_id=uuid4(),
                expected_revision=1,
                title="Renamed",
            ),
        )
        assert saved.word_projection_version == 1
        assert (await service.history(owner, initial.document.id, 0)).total == 2
        await db.commit()
    other_raw = _source("Another entry\t9")
    other = import_word(modern.command_id, "toc.docx", other_raw)
    async with AsyncSession(async_engine) as db:
        with pytest.raises(BaseAPIException) as refused:
            await WritingService(db).create(owner, other, original=other_raw)
        assert refused.value.status_code == 409
        await db.rollback()
