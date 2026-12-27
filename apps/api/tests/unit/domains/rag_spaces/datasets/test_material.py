"""What an artefact reads of a dataset, and what its writer is told of it.

The whole point of a dataset read by reference: the artefact reads EVERY record, and the
writer, which is told a sample of a large one, never has to copy a figure. So the data an
artefact reads loses nothing, and what the writer reads says exactly how much it was shown.
"""

from __future__ import annotations

import json

import pytest

from src.domains.agents.prompts import load_prompt
from src.domains.rag_spaces.datasets.control import Remark
from src.domains.rag_spaces.datasets.dataset import Dataset, DocumentData
from src.domains.rag_spaces.datasets.material import (
    INDEX_VALUE_CHARS,
    SAMPLE_RECORDS,
    artefact_data,
    described,
    read_artefact_data,
    told_whole,
)
from src.domains.rag_spaces.datasets.record_type import FieldSpec, RecordType

pytestmark = pytest.mark.unit

SHEET_TYPE = RecordType(
    record_is="one discipline of one evaluation sheet",
    document_fields=[FieldSpec(name="member", meaning="whom the sheet is about")],
    record_fields=[
        FieldSpec(name="discipline", meaning="the discipline swum"),
        FieldSpec(name="score", meaning="the score, as written"),
    ],
)


def _document(member: str, records: int, *, remarks: int = 1) -> DocumentData:
    return DocumentData(
        document_id=f"id-{member}",
        filename=f"{member}.pdf",
        space="Club",
        document={"member": member},
        records=tuple(
            {"discipline": f"{member} épreuve {index}", "score": f"{10 + index},5"}
            for index in range(records)
        ),
        remarks=tuple(
            Remark(about="the committee", text=f"{member} remarque {index}")
            for index in range(remarks)
        ),
        lines_checked=records + remarks,
        lines_held=records + remarks,
        furniture=0,
        unresolved=(),
        unwritten=(),
    )


def _dataset(*documents: DocumentData) -> Dataset:
    return Dataset(
        reference="ds_0123456789ab",
        purpose="Every score of every sheet",
        record_type=SHEET_TYPE,
        documents=documents,
    )


def test_an_artefact_reads_every_document_record_and_remark_in_their_order() -> None:
    dataset = _dataset(_document("Camille", 3), _document("Noa", 2, remarks=0))

    data = artefact_data(dataset)

    assert [entry["file"] for entry in data] == ["Camille.pdf", "Noa.pdf"]
    assert data[0]["document"] == {"member": "Camille"}
    assert data[0]["records"] == [
        {"discipline": f"Camille épreuve {index}", "score": f"{10 + index},5"} for index in range(3)
    ]
    assert data[0]["remarks"] == [{"about": "the committee", "text": "Camille remarque 0"}]
    assert data[1]["remarks"] == []
    # What the check found of a document is the tool's to say: an artefact draws the data.
    assert set(data[0]) == {"file", "document", "records", "remarks"}


@pytest.mark.parametrize(
    "prompt", ["interactive_page_data_prompt", "document_generation_data_prompt"]
)
def test_a_writer_is_told_a_remark_may_have_no_label(prompt: str) -> None:
    # A line kept as its document writes it has nobody's label: an artefact that
    # writes « about: text » for every remark must know that "about" may be empty.
    (told,) = [line for line in load_prompt(prompt).splitlines() if '"remarks"' in line]

    assert '"about", which may be empty, and "text"' in told


def test_data_an_artefact_carried_is_read_back_in_the_same_form() -> None:
    data = artefact_data(_dataset(_document("Camille", 3), _document("Noa", 0, remarks=0)))

    assert read_artefact_data(json.dumps(data, ensure_ascii=False)) == data


@pytest.mark.parametrize(
    "text",
    [
        "__LIA_DATA__",
        "",
        "[]",
        # JSON that is no list at all: a number, a boolean, a text.
        "5",
        "true",
        '"a text"',
        '{"file": "a.pdf", "document": {}, "records": [], "remarks": []}',
        '[{"file": "a.pdf", "document": {}, "records": []}]',
        '[{"file": "a.pdf", "document": {}, "records": ["a row"], "remarks": []}]',
        '[{"file": 3, "document": {}, "records": [], "remarks": []}]',
        '[{"file": "a.pdf", "document": [], "records": [], "remarks": []}]',
        '[["not", "a", "document"]]',
    ],
)
def test_what_is_not_the_data_of_an_artefact_is_read_as_none(text: str) -> None:
    # A page that only looks like it carries data is revised as a page, its code whole:
    # nothing is taken out of it, nothing is put back.
    assert read_artefact_data(text) is None


def test_a_dataset_is_small_up_to_the_limit_and_no_further() -> None:
    data = artefact_data(_dataset(_document("Zoé", 2)))
    size = len(json.dumps(data, ensure_ascii=False))

    assert told_whole(data, limit_chars=size)
    assert not told_whole(data, limit_chars=size - 1)


def test_a_small_dataset_is_told_whole() -> None:
    dataset = _dataset(_document("Camille", 3), _document("Noa", 2))
    data = artefact_data(dataset)

    told = described(dataset.record_type, data, whole=True)

    for entry in data:
        for record in entry["records"]:
            assert record["discipline"] in told
    assert "Noa remarque 0" in told
    assert "one discipline of one evaluation sheet" in told
    assert "the score, as written" in told


def test_a_large_dataset_is_told_by_a_sample_and_every_document_with_its_counts() -> None:
    richest = SAMPLE_RECORDS + 6
    dataset = _dataset(_document("Camille", 3), _document("Noa", richest, remarks=4))
    data = artefact_data(dataset)

    told = described(dataset.record_type, data, whole=False)

    # The sample is the opening of the document that holds the most records.
    for index in range(SAMPLE_RECORDS):
        assert f"Noa épreuve {index}" in told
    assert f"Noa épreuve {SAMPLE_RECORDS}" not in told
    assert "Camille épreuve 0" not in told
    # Every document is named, with what it is and how much it holds: the writer knows
    # the shape of all the data it was not shown.
    index_of = {
        json.loads(line.removeprefix("- "))["file"]: json.loads(line.removeprefix("- "))
        for line in told.splitlines()
        if line.startswith('- {"file"')
    }
    assert index_of == {
        "Camille.pdf": {
            "file": "Camille.pdf",
            "document": {"member": "Camille"},
            "records": 3,
            "remarks": 1,
        },
        "Noa.pdf": {
            "file": "Noa.pdf",
            "document": {"member": "Noa"},
            "records": richest,
            "remarks": 4,
        },
    }
    assert "the score, as written" in told


def test_a_dataset_without_a_record_is_still_told() -> None:
    dataset = _dataset(_document("Camille", 0, remarks=2))
    data = artefact_data(dataset)

    told = described(dataset.record_type, data, whole=False)

    assert "Camille remarque 0" in told
    assert '"records": 0' in told


def test_the_line_of_a_document_names_it_without_carrying_its_long_texts() -> None:
    # One line per document tells WHICH documents the data holds. A document field that
    # holds a paragraph would make that list as heavy as the data it stands for.
    paragraph = "Trimestre très régulier. " * 40
    long_one = _document("Camille", 1).model_copy(
        update={"document": {"member": "Camille", "summary": paragraph}}
    )
    dataset = _dataset(long_one, _document("Noa", SAMPLE_RECORDS + 1))
    data = artefact_data(dataset)

    told = described(dataset.record_type, data, whole=False)

    (line,) = (row for row in told.splitlines() if row.startswith('- {"file": "Camille.pdf"'))
    listed = json.loads(line.removeprefix("- "))["document"]
    assert listed["member"] == "Camille"
    assert listed["summary"] == paragraph[:INDEX_VALUE_CHARS] + "…"
    # The artefact itself reads the whole text.
    assert data[0]["document"]["summary"] == paragraph


def test_data_read_back_from_an_artefact_is_told_without_a_type_nobody_kept() -> None:
    dataset = _dataset(_document("Camille", 2))
    data = artefact_data(dataset)

    with_type = described(dataset.record_type, data, whole=True)
    without = described(None, data, whole=True)

    assert "Camille épreuve 1" in without
    assert "one discipline of one evaluation sheet" not in without
    # The data is told the same, with or without what says what a record is.
    assert with_type.endswith(without)


def test_data_with_no_document_is_told_as_it_is_and_never_sampled() -> None:
    # A sample is of a document: with none there is nothing to sample, whatever is asked.
    told = described(None, [], whole=False)

    assert "0 document(s)" in told
    assert "SAMPLE" not in told


def test_data_read_back_from_a_page_is_told_whatever_its_values_are() -> None:
    # A page somebody else wrote may carry numbers where a dataset carries text: it is
    # still told to the writer that revises the page, never a crash.
    carried = read_artefact_data(
        '[{"file": "a.pdf", "document": {"year": 2025, "note": null}, '
        '"records": [{"score": 16.28}, {"score": 14}, {"score": 12}, {"score": 9}, {"score": 7}],'
        ' "remarks": []}]'
    )
    assert carried is not None

    told = described(None, carried, whole=False)

    assert '"year": "2025"' in told or '"year": 2025' in told
    assert "16.28" in told
