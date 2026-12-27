"""The data a page is built on: a dataset by its reference, or what the page already carries.

A page that presents what a set of documents gives never has its figures typed by a model.
The call names a dataset; a later revision of the page, asked when the dataset may be gone,
finds the data in the page itself. Either way the bound a page's data has is held BEFORE a
writer is paid, with the figures.
"""

from __future__ import annotations

import json
from typing import Any
from unittest.mock import AsyncMock, patch
from uuid import UUID

import pytest

from src.core.config import settings
from src.domains.agents.interactive_page import page_data as mod
from src.domains.agents.tools.common import ToolErrorCode
from src.domains.agents.tools.dataset_reading import ReadDataset, built_on, carried_bytes
from src.domains.agents.tools.output import UnifiedToolOutput
from src.domains.interactive_pages.data_slot import DATA_ELEMENT, DATA_PLACEHOLDER, encoded
from src.domains.interactive_pages.schemas import PageMode, PageSource
from src.domains.rag_spaces.datasets.control import Remark
from src.domains.rag_spaces.datasets.dataset import Dataset, DocumentData
from src.domains.rag_spaces.datasets.material import artefact_data
from src.domains.rag_spaces.datasets.record_type import FieldSpec, RecordType

pytestmark = pytest.mark.unit

OWNER = UUID("11111111-1111-1111-1111-111111111111")
REFERENCE = "ds_0123456789ab"
PAGE = f"<body><main></main>{DATA_ELEMENT}<script>render()</script></body>"


def _dataset(documents: int = 2, records: int = 3) -> Dataset:
    return Dataset(
        reference=REFERENCE,
        purpose="Every score of every sheet",
        record_type=RecordType(
            record_is="one discipline of one sheet",
            record_fields=[FieldSpec(name="discipline"), FieldSpec(name="score")],
        ),
        documents=tuple(
            DocumentData(
                document_id=f"id-{index}",
                filename=f"fiche-{index}.pdf",
                space="Club",
                document={"member": f"Membre {index}"},
                records=tuple(
                    {"discipline": f"Épreuve {index}.{row}", "score": f"{10 + row},5"}
                    for row in range(records)
                ),
                remarks=(Remark(about="", text=f"Remarque {index}"),),
                lines_checked=records + 1,
                lines_held=records + 1,
                furniture=0,
                unresolved=(),
                unwritten=(),
            )
            for index in range(documents)
        ),
    )


def _read(dataset: Dataset) -> ReadDataset:
    data = artefact_data(dataset)
    return ReadDataset(dataset=dataset, data=data, facts=built_on(data, dataset))


async def _built_on(
    reference: str,
    mode: PageMode,
    base: PageSource | None = None,
    *,
    read: Any = None,
) -> tuple[Any, AsyncMock]:
    reader = AsyncMock(return_value=read)
    with patch.object(mod, "read_artefact_dataset", reader):
        return await mod.page_built_on(OWNER, reference, mode, base), reader


def _carrying(data: list[dict[str, Any]]) -> PageSource:
    return PageSource(html=PAGE.replace(DATA_PLACEHOLDER, encoded(data)), title="Fiches")


async def test_a_page_asked_on_a_dataset_carries_all_of_it_and_is_told_its_form() -> None:
    dataset = _dataset()

    built, reader = await _built_on(REFERENCE, PageMode.CREATE, read=_read(dataset))

    reader.assert_awaited_once_with(OWNER, REFERENCE)
    assert isinstance(built, mod.PageBuiltOn)
    assert json.loads(built.data.text) == artefact_data(dataset)
    assert "one discipline of one sheet" in built.data.told
    # The reference is a word between tools: what is said of the page never has it.
    assert REFERENCE not in json.dumps(built.read.facts)
    assert (built.read.facts["documents"], built.read.facts["records"]) == (2, 6)


async def test_a_dataset_past_what_a_page_carries_is_refused_with_the_figures(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    dataset = _dataset(documents=4, records=40)
    weight = carried_bytes(artefact_data(dataset))
    monkeypatch.setattr(settings, "interactive_page_data_max_bytes", weight - 1)

    refused, _ = await _built_on(REFERENCE, PageMode.CREATE, read=_read(dataset))

    assert isinstance(refused, UnifiedToolOutput)
    assert refused.success is False
    assert refused.error_code == ToolErrorCode.CONSTRAINT_VIOLATION.value
    for figure in (weight, weight - 1, 4, 160):
        assert str(figure) in refused.message
    assert "No page was produced" in refused.message

    monkeypatch.setattr(settings, "interactive_page_data_max_bytes", weight)
    accepted, _ = await _built_on(REFERENCE, PageMode.CREATE, read=_read(dataset))
    assert isinstance(accepted, mod.PageBuiltOn)


async def test_a_reference_nobody_kept_is_the_reader_s_own_failure() -> None:
    failure = UnifiedToolOutput.failure(message="No dataset", error_code="NOT_FOUND")

    refused, _ = await _built_on(REFERENCE, PageMode.CREATE, read=failure)

    assert refused is failure


@pytest.mark.parametrize("mode", [PageMode.SHOW, PageMode.CODE])
async def test_a_mode_that_writes_nothing_reads_no_dataset(mode: PageMode) -> None:
    built, reader = await _built_on(REFERENCE, mode, _carrying(artefact_data(_dataset())))

    assert built is None
    reader.assert_not_awaited()


async def test_a_new_page_with_no_dataset_is_built_on_none() -> None:
    built, reader = await _built_on("", PageMode.CREATE)

    assert built is None
    reader.assert_not_awaited()


async def test_a_revision_keeps_the_data_its_page_carries(monkeypatch: pytest.MonkeyPatch) -> None:
    # Asked an hour later, the dataset may be gone: the page is its own record.
    data = artefact_data(_dataset(documents=3, records=5))
    monkeypatch.setattr(settings, "rag_dataset_inline_chars", 10)

    built, reader = await _built_on("", PageMode.REVISE, _carrying(data))

    reader.assert_not_awaited()
    assert isinstance(built, mod.PageBuiltOn)
    assert json.loads(built.data.text) == data
    # The writer is told the form of the data again, never handed all of it.
    assert "Épreuve 0.0" in built.data.told
    assert "Épreuve 2.4" not in built.data.told
    assert built.read.facts == {
        "documents": 3,
        "files": ["fiche-0.pdf", "fiche-1.pdf", "fiche-2.pdf"],
        "records": 15,
        "remarks": 3,
        "data_bytes": carried_bytes(data),
    }


async def test_a_revision_asked_on_a_dataset_takes_the_dataset_s_data() -> None:
    # « Add last year's sheets to the page »: the dataset was extended, the page follows.
    carried = artefact_data(_dataset(documents=1))
    extended = _dataset(documents=3)

    built, _ = await _built_on(REFERENCE, PageMode.REVISE, _carrying(carried), read=_read(extended))

    assert isinstance(built, mod.PageBuiltOn)
    assert json.loads(built.data.text) == artefact_data(extended)


@pytest.mark.parametrize(
    "page",
    [
        "<body><p>Une page sans données.</p></body>",
        PAGE,
        PAGE.replace(DATA_PLACEHOLDER, '{"not": "the data of an artefact"}'),
    ],
)
async def test_a_revision_of_a_page_that_carries_no_data_is_built_on_none(page: str) -> None:
    built, _ = await _built_on("", PageMode.REVISE, PageSource(html=page, title=""))

    assert built is None


async def test_data_a_page_carries_is_held_to_the_bound_as_a_dataset_is(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    data = artefact_data(_dataset(documents=3, records=20))
    monkeypatch.setattr(settings, "interactive_page_data_max_bytes", carried_bytes(data) - 1)

    refused, _ = await _built_on("", PageMode.REVISE, _carrying(data))

    assert isinstance(refused, UnifiedToolOutput)
    assert refused.error_code == ToolErrorCode.CONSTRAINT_VIOLATION.value
