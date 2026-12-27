"""A document built on a dataset: the writer patterns its tables, the renderer writes the rows.

The writer's call is a double here; what is held is what leaves the service: the file holds
one row per record of EVERY document of the data, and the result says how much of the data
its tables show.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock, patch

import pytest

from src.core.config import settings as app_settings
from src.domains.document_generation import service as svc
from src.domains.document_generation.prompts import document_prompt_template
from src.domains.document_generation.schemas import DocumentType, TableSheet, TabularContent
from tests.helpers.attachment_publication import CapturingAttachmentRepository as _FakeRepo
from tests.helpers.attachment_publication import publication_session as _fake_db_context
from tests.helpers.run_authority import unit_run_authority

pytestmark = pytest.mark.unit

ENTRIES: list[dict[str, Any]] = [
    {
        "file": f"fiche-{period}.pdf",
        "document": {"period": f"Trimestre {period}"},
        "records": [
            {"discipline": f"Épreuve {row}", "score": f"{10 + row},5"} for row in range(rows)
        ],
        "remarks": [{"about": "", "text": f"Remarque {period}"}],
    }
    for period, rows in ((1, 3), (2, 4))
]
BUILT_ON = svc.DocumentBuiltOn(entries=ENTRIES, told="THE_FORM_OF_THE_DATA")
PATTERNED = TabularContent(
    filename_stem="notes",
    title="Notes",
    sheets=[
        TableSheet(
            name="Notes",
            headers=["Période", "Discipline", "Note"],
            rows=[["{document.period}", "{discipline}", "{score}"]],
        )
    ],
)


@pytest.fixture
def storage(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    monkeypatch.setattr(app_settings, "attachments_storage_path", str(tmp_path))
    _FakeRepo.snapshot = {}
    user_id, conversation_id, runtime_id = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    with (
        unit_run_authority(user_id, conversation_id, runtime_id),
        patch("src.domains.attachments.file_publication.AttachmentFileRepository", _FakeRepo),
        patch.object(svc, "get_db_context", _fake_db_context),
    ):
        yield tmp_path


async def _generate(writer: AsyncMock, **overrides: Any) -> svc.GeneratedDocumentResult:
    arguments: dict[str, Any] = {
        "user_id": uuid.uuid4(),
        "conversation_id": None,
        "doc_type": DocumentType.CSV,
        "instructions": "toutes les notes",
        "source_data": "",
        "requested_filename": "",
        "language": "fr",
        "timezone": "Europe/Paris",
        "config": None,
    }
    with patch.object(svc, "_call_document_llm", writer):
        return await svc.generate_document_for_user(**{**arguments, **overrides})


async def test_the_file_holds_one_row_per_record_of_every_document(storage: Path) -> None:
    result = await _generate(AsyncMock(return_value=PATTERNED), data=BUILT_ON)

    lines = (storage / _FakeRepo.snapshot["file_path"]).read_text("utf-8-sig").splitlines()
    assert len(lines) == 1 + 7
    assert lines[1].startswith("Trimestre 1")
    assert "Épreuve 3" in lines[-1] and lines[-1].startswith("Trimestre 2")
    # No figure was typed by a model: each is the data's, and the result counts them.
    assert result.tables.shown == {"records": 7}


async def test_the_writer_is_given_the_form_of_the_data_never_the_data() -> None:
    writer = AsyncMock(return_value=PATTERNED)
    with patch.object(svc, "store_document", AsyncMock(side_effect=RuntimeError("stop"))):
        with pytest.raises(RuntimeError, match="stop"):
            await _generate(writer, data=BUILT_ON)

    assert writer.await_args is not None
    assert writer.await_args.kwargs["data_told"] == "THE_FORM_OF_THE_DATA"
    assert "Épreuve 1" not in str(writer.await_args.kwargs)


async def test_a_document_built_on_no_dataset_is_rendered_as_it_was_typed(storage: Path) -> None:
    writer = AsyncMock(return_value=PATTERNED)

    result = await _generate(writer)

    assert writer.await_args is not None
    assert writer.await_args.kwargs["data_told"] == ""
    lines = (storage / _FakeRepo.snapshot["file_path"]).read_text("utf-8-sig").splitlines()
    assert len(lines) == 2
    assert result.tables.shown == {}


@pytest.mark.parametrize("doc_type", list(DocumentType))
def test_the_writer_is_told_how_to_pattern_a_table_only_when_there_is_data(
    doc_type: DocumentType,
) -> None:
    template = document_prompt_template(doc_type)

    def rendered(told: str) -> str:
        values = svc.prompt_values(
            doc_type=doc_type, language="fr", instructions="x", source_data="", data_told=told
        )
        return template.format(**values)

    with_data, without = rendered("THE_FORM_OF_THE_DATA"), rendered("")

    assert "THE_FORM_OF_THE_DATA" in with_data
    # The pattern is told as the writer must write it: braces, one pair.
    for reference in ("{field}", "{document.field}", "{remark.text}", "{file}", "{field=value}"):
        assert reference in with_data
        assert reference not in without
    assert "THE_FORM_OF_THE_DATA" not in without
    assert (
        with_data.replace(
            svc.prompt_values(
                doc_type=doc_type,
                language="fr",
                instructions="x",
                source_data="",
                data_told="THE_FORM_OF_THE_DATA",
            )["data"],
            "",
        )
        == without
    )
