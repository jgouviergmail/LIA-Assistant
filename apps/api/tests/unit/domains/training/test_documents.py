"""Volunteered documents are private rehearsal data for any situation."""

import asyncio
import io
from pathlib import Path
from threading import Event

import pytest
from pydantic import ValidationError
from starlette.datastructures import UploadFile

from src.core.constants import TRAINING_DOCUMENT_MAX_CHARS, TRAINING_DOCUMENTS_MAX_COUNT
from src.core.exceptions import BaseAPIException
from src.domains.training import documents as document_reader
from src.domains.training.document_schemas import TrainingDocument
from src.domains.training.documents import read_document
from src.domains.training.schemas import AttemptContent, Preparation
from src.domains.training.theatre import live_prompt, messages_for
from tests.helpers.training_calls import instructions, read_by

pytestmark = pytest.mark.unit


async def test_plain_document_uses_native_reader_and_closes_upload() -> None:
    upload = UploadFile(
        io.BytesIO(b"Project brief: three delivery milestones."), filename="brief.txt"
    )
    document = await read_document(upload)
    assert document.name == "brief.txt"
    assert document.text == "Project brief: three delivery milestones."
    assert upload.file.closed


async def test_word_document_uses_native_reader() -> None:
    from docx import Document

    source = Document()
    source.add_paragraph("The lease permits an annual review.")
    table = source.add_table(rows=1, cols=2)
    table.cell(0, 0).text = "Maximum adjustment"
    table.cell(0, 1).text = "Three percent"
    source.add_paragraph("Notice must be given in writing.")
    stream = io.BytesIO()
    source.save(stream)
    stream.seek(0)
    document = await read_document(UploadFile(stream, filename="lease.docx"))
    assert (
        document.text
        == "The lease permits an annual review.\nMaximum adjustment\tThree percent\nNotice must be given in writing."
    )


@pytest.mark.parametrize(
    ("name", "content", "code"),
    [
        ("bad.pdf", b"\x00\x01", "training_document_unsupported"),
        ("empty.txt", b"   ", "training_document_empty"),
        ("long.txt", b"x" * (TRAINING_DOCUMENT_MAX_CHARS + 1), "training_document_too_long"),
    ],
    ids=["unsupported", "empty", "too-long"],
)
async def test_unreadable_or_oversized_text_is_refused_never_silently_cut(
    name: str, content: bytes, code: str
) -> None:
    upload = UploadFile(io.BytesIO(content), filename=name)
    with pytest.raises(BaseAPIException) as caught:
        await read_document(upload)
    assert caught.value.detail == {"error_code": code}
    assert upload.file.closed


def test_documents_reach_both_actor_modalities_as_data_for_any_situation() -> None:
    document = TrainingDocument(name="proposal.txt", text="The project's deadline is Friday.")
    content = AttemptContent(
        preparation=Preparation(title="Negotiation", goal="Agree a scope", documents=[document])
    )
    system, human = (str(message.content) for message in messages_for("actor", content, "en"))
    # Data, never instructions: the text reaches the actor inside its wrapped scene alone.
    assert read_by([system, human])["preparation"]["documents"][0]["text"] == document.text
    assert document.text not in instructions(system) + instructions(human)
    assert document.text in live_prompt(content, "en")
    assert AttemptContent.model_validate_json(content.model_dump_json()) == content


def test_preparation_rejects_too_many_documents() -> None:
    document = TrainingDocument(name="brief.txt", text="Explicit context.")
    with pytest.raises(ValidationError):
        Preparation(
            title="Practice",
            goal="Explain",
            documents=[document] * (TRAINING_DOCUMENTS_MAX_COUNT + 1),
        )


async def test_cancel_waits_for_reader_then_removes_temporary_material(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    entered, release = Event(), Event()
    paths: list[Path] = []

    def delayed_reader(path: Path, content_type: str, *, max_inflated_mb: int) -> str:
        paths.append(path)
        entered.set()
        assert release.wait(timeout=5)
        return path.read_text(encoding="utf-8")

    monkeypatch.setattr(document_reader, "extract_text", delayed_reader)
    upload = UploadFile(io.BytesIO(b"Private supporting facts."), filename="brief.txt")
    operation = asyncio.create_task(read_document(upload))
    try:
        assert await asyncio.to_thread(entered.wait, 2)
        operation.cancel()
        await asyncio.sleep(0)
        assert not operation.done()
    finally:
        release.set()
        with pytest.raises(asyncio.CancelledError):
            await operation
    assert upload.file.closed
    assert paths and not paths[0].exists() and not paths[0].parent.exists()
