"""What the artefact bench reads of a page and of a document built on a dataset.

The bench pays real writers; what it concludes from what they return is code, and held
here: a page that copies the data instead of reading it, or a document whose tables hold a
part of the records, must not be read as an artefact built on all the data.
"""

from __future__ import annotations

from typing import Any

import pytest

from scripts.rag_bench.measure_dataset_artefacts import judge_page, judge_tables
from src.domains.document_generation.dataset_tables import FilledTable, TablesFilled
from src.domains.interactive_pages.data_slot import DATA_ELEMENT, DATA_PLACEHOLDER, encoded

pytestmark = pytest.mark.unit

DATA: list[dict[str, Any]] = [
    {
        "file": "fiche-1.pdf",
        "document": {"period": "Trimestre 1"},
        "records": [
            {"discipline": "Nage libre", "score": "16,28"},
            {"discipline": "Dos", "score": "14,72"},
        ],
        "remarks": [{"about": "", "text": "Bon trimestre."}],
    },
    {
        "file": "fiche-2.pdf",
        "document": {"period": "Trimestre 2"},
        "records": [{"discipline": "Nage libre", "score": "17,05"}],
        "remarks": [],
    },
]
READS = "<script>var d=JSON.parse(document.getElementById('lia-data').textContent);</script>"


def _page(body: str = READS) -> str:
    code = f"<body><main></main>{DATA_ELEMENT}{body}</body>"
    return code.replace(DATA_PLACEHOLDER, encoded(DATA))


def test_a_page_that_reads_its_data_and_copies_none_is_built_on_all_of_it() -> None:
    judged = judge_page(_page(), DATA)

    assert judged == {
        "carries_the_data": True,
        "reads_the_element": True,
        "figures": 3,
        "figures_copied": 0,
        "code_bytes": len(f"<body><main></main>{DATA_ELEMENT}{READS}</body>".encode()),
    }


def test_a_page_that_types_the_figures_in_its_code_is_seen() -> None:
    copied = READS + "<script>var typed=[['Nage libre','16,28'],['Dos','14,72']];</script>"

    judged = judge_page(_page(copied), DATA)

    assert (judged["figures"], judged["figures_copied"]) == (3, 2)


def test_a_page_that_never_reads_the_element_is_seen() -> None:
    judged = judge_page(_page("<script>render([]);</script>"), DATA)

    assert judged["reads_the_element"] is False
    assert judged["carries_the_data"] is True


def test_a_page_with_no_data_carries_none() -> None:
    judged = judge_page("<body><p>Rien.</p></body>", DATA)

    assert judged["carries_the_data"] is False


def test_the_tables_of_a_document_are_held_to_the_counts_of_the_data() -> None:
    whole = TablesFilled(
        (
            FilledTable(name="Notes", of="records", rows=3, unknown=(), documents=(0, 1)),
            FilledTable(
                name="Remarques", of="remarks", rows=1, unknown=("author",), documents=(0,)
            ),
        )
    )

    assert judge_tables(whole, DATA) == {
        "records": 3,
        "records_in_tables": 3,
        "remarks": 1,
        "remarks_in_tables": 1,
        "patterns": 2,
        "unknown_fields": ["author"],
    }
    assert judge_tables(TablesFilled(), DATA)["records_in_tables"] == 0
