"""The data an artefact is built on, as a written name reads it.

Two readers resolve the names a writer puts in braces: the tables of a generated document
and the check of what a page shows. They must read ``{discipline}``, ``{document.period}``,
``{remark.text}``, ``{file}`` and ``{discipline=Nage libre}`` the same way.
"""

from __future__ import annotations

from typing import Any

import pytest

from src.domains.shared.artefact_fields import (
    DOCUMENTS,
    RECORDS,
    REMARKS,
    ArtefactFields,
    holds,
    references_in,
    same,
)

pytestmark = pytest.mark.unit

DATA: list[dict[str, Any]] = [
    {
        "file": "camille-t1.pdf",
        "document": {"member": "Camille Vasseur", "period": "Trimestre 1"},
        "records": [
            {"discipline": "Nage libre", "score": "16,28"},
            {"discipline": "Dos crawlé", "score": "14,5"},
        ],
        "remarks": [{"about": "the committee", "text": "Bon trimestre."}],
    },
    {
        "file": "camille-t2.pdf",
        "document": {"member": "Camille Vasseur", "period": "Trimestre 2"},
        "records": [{"discipline": "Nage libre", "score": "17"}],
        "remarks": [],
    },
]


def test_every_name_in_braces_is_read_with_the_value_it_keeps() -> None:
    written = "{discipline} — {{document.period}} { score = 16,28 } and {discipline=Dos Crawle}"

    assert references_in(written) == [
        ("discipline", None),
        ("document.period", None),
        ("score", same("16,28")),
        ("discipline", same("dos crawlé")),
    ]


def test_a_text_that_names_nothing_holds_no_reference() -> None:
    assert references_in("Total {} of the season, in { }") == []


def test_two_spellings_of_a_value_compare_equal() -> None:
    assert same("  Dos   CRAWLÉ ") == same("dos crawle")
    assert same(None) == ""
    assert same(12) == "12"


@pytest.mark.parametrize(
    ("written", "kind", "read"),
    [
        ("discipline", RECORDS, "Nage libre"),
        ("record.discipline", RECORDS, "Nage libre"),
        ("Discipline", RECORDS, "Nage libre"),
        # A field of the document is found without its prefix when no record has that name.
        ("period", RECORDS, "Trimestre 1"),
        ("document.period", RECORDS, "Trimestre 1"),
        ("file", RECORDS, "camille-t1.pdf"),
        ("text", REMARKS, "Bon trimestre."),
        ("remark.text", REMARKS, "Bon trimestre."),
        ("document.member", REMARKS, "Camille Vasseur"),
        ("member", DOCUMENTS, "Camille Vasseur"),
        ("file", DOCUMENTS, "camille-t1.pdf"),
    ],
)
def test_a_name_is_read_in_the_item_or_in_its_document(written: str, kind: str, read: str) -> None:
    fields = ArtefactFields(DATA)
    entry, item = next(fields.items(kind))

    reader = fields.reader(written, kind)

    assert reader is not None
    assert reader(entry, item) == read


@pytest.mark.parametrize(
    ("written", "kind"),
    [
        ("coach", RECORDS),
        # A name that says whose field it is reads no other item's.
        ("remark.text", RECORDS),
        ("record.discipline", REMARKS),
        # Nor the document's: « period » is the document's field, never a record's.
        ("record.period", RECORDS),
        ("remark.member", REMARKS),
        ("document.file", RECORDS),
        ("discipline", DOCUMENTS),
    ],
)
def test_a_name_the_data_does_not_have_there_reads_nothing(written: str, kind: str) -> None:
    assert ArtefactFields(DATA).reader(written, kind) is None


def test_a_field_whose_own_name_holds_a_dot_is_read_by_that_name() -> None:
    # Data read back from a page somebody else wrote names its fields as it likes: a dot
    # in a name is part of the name before it is a prefix.
    data = [
        {
            "file": "a.pdf",
            "document": {"saison.sportive": "2025"},
            "records": [{"moy.classe": "12,4"}],
            "remarks": [],
        }
    ]
    fields = ArtefactFields(data)
    entry, record = next(fields.items(RECORDS))

    of_record = fields.reader("moy.classe", RECORDS)
    of_document = fields.reader("saison.sportive", RECORDS)

    assert of_record is not None and of_record(entry, record) == "12,4"
    assert of_document is not None and of_document(entry, record) == "2025"
    assert fields.kind_of(["moy.classe"]) == RECORDS


@pytest.mark.parametrize(
    ("names", "kind"),
    [
        (["discipline", "period"], RECORDS),
        (["remark.text", "file"], REMARKS),
        (["about"], REMARKS),
        (["period", "file"], DOCUMENTS),
        (["coach"], None),
        ([], None),
    ],
)
def test_what_a_row_of_names_is_follows_the_fields_it_names(
    names: list[str], kind: str | None
) -> None:
    assert ArtefactFields(DATA).kind_of(names) == kind


def test_every_item_of_a_kind_comes_with_its_document() -> None:
    fields = ArtefactFields(DATA)

    assert [(entry["file"], item["score"]) for entry, item in fields.items(RECORDS)] == [
        ("camille-t1.pdf", "16,28"),
        ("camille-t1.pdf", "14,5"),
        ("camille-t2.pdf", "17"),
    ]
    assert [entry["file"] for entry, _ in fields.items(REMARKS)] == ["camille-t1.pdf"]
    assert [item["period"] for _, item in fields.items(DOCUMENTS)] == [
        "Trimestre 1",
        "Trimestre 2",
    ]


def test_a_condition_keeps_the_items_that_have_its_value() -> None:
    fields = ArtefactFields(DATA)
    read = fields.reader("discipline", RECORDS)

    kept = [
        item["score"]
        for entry, item in fields.items(RECORDS)
        if holds(read, same("NAGE LIBRE"), entry, item)
    ]

    assert kept == ["16,28", "17"]


def test_a_condition_that_cannot_be_tested_keeps_every_item() -> None:
    # Its field is said unknown by whoever reads it: an empty result would pass for « none ».
    fields = ArtefactFields(DATA)
    entry, item = next(fields.items(RECORDS))

    assert holds(None, same("Nage libre"), entry, item) is True
    assert holds(fields.reader("discipline", RECORDS), None, entry, item) is True
