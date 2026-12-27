"""What an artefact reads of a dataset, and what its writer is told of it.

An artefact made from whole documents (a page, a generated document) reads its data by
reference: the artefact holds EVERY record, and the model that writes it is told the form of
the data, never asked to copy it (measured 2026-12-23: a writer handed thirteen documents'
figures to copy left most of them out). Two things are made here from a dataset:

- ``artefact_data``: what the artefact reads, one entry per document (``file``,
  ``document``, ``records``, ``remarks``: a line the transcription left is one of these,
  as written, with no label). What the check found of each document is the tool's to
  say, never the artefact's to draw;
- ``described``: what the writer reads. The record type always; then the data whole when
  it is small, else the opening of the document that holds the most records and one line
  per document with its fields and its counts. A writer shown a sample is told so, with the
  exact totals: it writes for all the data and states no figure it was not shown.
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from typing import Any, Final

from src.domains.rag_spaces.datasets.dataset import Dataset
from src.domains.rag_spaces.datasets.prompting import scaffold_lines
from src.domains.rag_spaces.datasets.record_type import RecordType

#: How many records of one document a writer is shown of a large dataset. Four were shown
#: when the chain was measured (2026-12-23): enough to see a field left empty.
SAMPLE_RECORDS: Final = 4
#: How many remarks of that document it is shown.
SAMPLE_REMARKS: Final = 2
#: How much of a document field's value the line that names a document carries: enough to
#: tell which document it is (a name, a period), never a paragraph the data holds anyway.
INDEX_VALUE_CHARS: Final = 80
_CUT: Final = "…"


def artefact_data(dataset: Dataset) -> list[dict[str, Any]]:
    """What an artefact reads of a dataset.

    Args:
        dataset: The dataset.

    Returns:
        One entry per document, in the dataset's order: its file name, what it is as a
        whole, its records and its remarks, every value as the document writes it.
    """
    return [
        {
            "file": document.filename,
            "document": dict(document.document),
            "records": [dict(record) for record in document.records],
            "remarks": [
                {"about": remark.about, "text": remark.text} for remark in document.remarks
            ],
        }
        for document in dataset.documents
    ]


def _is_entry(entry: object) -> bool:
    """Whether a value has the form of one document of ``artefact_data``."""
    if not isinstance(entry, dict) or not isinstance(entry.get("file"), str):
        return False
    return (
        isinstance(entry.get("document"), dict)
        and isinstance(entry.get("records"), list)
        and isinstance(entry.get("remarks"), list)
        and all(isinstance(item, dict) for item in (*entry["records"], *entry["remarks"]))
    )


def read_artefact_data(text: str) -> list[dict[str, Any]] | None:
    """Data read back from an artefact that carries it.

    A page revised later than its dataset is kept still holds its data: it is read back
    from the page, in the one form ``artefact_data`` gives.

    Args:
        text: What the artefact carried.

    Returns:
        The documents, or None when the text is no such data: other JSON, no JSON, or no
        document at all.
    """
    try:
        value = json.loads(text)
    except ValueError:
        return None
    if not isinstance(value, list) or not value or not all(_is_entry(entry) for entry in value):
        return None
    return value


def _json(value: object, *, indent: int | None = None) -> str:
    return json.dumps(value, ensure_ascii=False, indent=indent)


def _counts(data: Sequence[Mapping[str, Any]]) -> tuple[int, int, int]:
    """How many documents, records and remarks the data holds."""
    return (
        len(data),
        sum(len(entry["records"]) for entry in data),
        sum(len(entry["remarks"]) for entry in data),
    )


def _brief(value: object) -> str:
    """A document field's value, as the line that names its document carries it.

    Text in a dataset; anything JSON holds in data read back from a page somebody else
    wrote, which is told all the same.
    """
    text = value if isinstance(value, str) else _json(value)
    return text if len(text) <= INDEX_VALUE_CHARS else f"{text[:INDEX_VALUE_CHARS]}{_CUT}"


def _sampled(data: Sequence[Mapping[str, Any]], lines: Mapping[str, str]) -> str:
    """The opening of the richest document, then every document with its counts."""
    documents, records, remarks = _counts(data)
    richest = max(data, key=lambda entry: len(entry["records"]))
    sample = {
        **richest,
        "records": richest["records"][:SAMPLE_RECORDS],
        "remarks": richest["remarks"][:SAMPLE_REMARKS],
    }
    index = "\n".join(
        "- "
        + _json(
            {
                "file": entry["file"],
                "document": {name: _brief(value) for name, value in entry["document"].items()},
                "records": len(entry["records"]),
                "remarks": len(entry["remarks"]),
            }
        )
        for entry in data
    )
    sampled = lines["material_sample"].format(
        shown=len(sample["records"]), documents=documents, records=records, remarks=remarks
    )
    return (
        f"{sampled}\n"
        f"{_json(sample, indent=1)}\n\n"
        f"{lines['material_index'].format(documents=documents)}\n{index}"
    )


def told_whole(data: Sequence[Mapping[str, Any]], *, limit_chars: int) -> bool:
    """Whether the data is small enough for a model to be handed all of it.

    ONE predicate: the tool result that shows every record and what the writer of an
    artefact is told agree on which datasets are small.

    Args:
        data: What ``artefact_data`` returned.
        limit_chars: The most characters of JSON a model is handed whole.

    Returns:
        True when the data's JSON fits the limit.
    """
    return len(_json(data)) <= limit_chars


def described(
    record_type: RecordType | None, data: Sequence[Mapping[str, Any]], *, whole: bool
) -> str:
    """What the writer of an artefact is told of the data it reads by reference.

    Args:
        record_type: What a record is and what every field holds; None for data read back
            from an artefact, whose fields the data itself shows.
        data: What the artefact reads (``artefact_data``); at least one document.
        whole: Whether the data is told whole (``told_whole``) or by a sample.

    Returns:
        The record type when it is known, then the data whole, or a sample of it and
        every document with its counts.
    """
    lines = scaffold_lines()
    # Data with no document has no document to sample: it is told as it is, whole.
    if whole or not data:
        documents, records, remarks = _counts(data)
        opening = lines["material_whole"].format(
            documents=documents, records=records, remarks=remarks
        )
        shown = f"{opening}\n{_json(data, indent=1)}"
    else:
        shown = _sampled(data, lines)
    if record_type is None:
        return shown
    return f"{lines['material_type']}\n{_json(record_type.model_dump(), indent=1)}\n\n{shown}"
