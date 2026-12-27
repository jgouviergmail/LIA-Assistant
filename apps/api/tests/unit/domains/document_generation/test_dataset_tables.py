"""Tables a generated document takes from the dataset it is built on (ADR-274).

The writer writes ONE row of a table as a pattern (``{discipline}``, ``{document.period}``);
the renderer writes that row for every item of the data. No model types the figures of
whole documents: a table of the data holds one row per item of EVERY document, or the
result says what of the pattern the data does not have.
"""

from __future__ import annotations

from typing import Any

import pytest

from src.domains.document_generation.dataset_tables import plain_number, with_dataset_rows
from src.domains.document_generation.schemas import (
    SectionBlock,
    SectionedContent,
    Slide,
    SlideContent,
    TableSheet,
    TabularContent,
)
from src.domains.document_generation.tables import infer_column_types

pytestmark = pytest.mark.unit

DATA: list[dict[str, Any]] = [
    {
        "file": "camille-t1.pdf",
        "document": {"member": "Camille Vasseur", "period": "Trimestre 1"},
        "records": [
            {"discipline": "Nage libre", "score": "16,28", "rank": "2"},
            {"discipline": "Dos", "score": "14,5", "rank": ""},
        ],
        "remarks": [{"about": "the committee", "text": "Bon trimestre."}],
    },
    {
        "file": "camille-t2.pdf",
        "document": {"member": "Camille Vasseur", "period": "Trimestre 2"},
        "records": [{"discipline": "Nage libre", "score": "17", "rank": "1"}],
        "remarks": [],
    },
]


def _table(headers: list[str], *rows: list[str], **more: Any) -> TableSheet:
    return TableSheet(name="Scores", headers=headers, rows=list(rows), **more)


def _workbook(*sheets: TableSheet) -> TabularContent:
    return TabularContent(filename_stem="scores", title="Scores", sheets=list(sheets))


def _filled(sheet: TableSheet) -> tuple[TableSheet, Any]:
    content, facts = with_dataset_rows(_workbook(sheet), DATA)
    (table,) = content.sheets
    return table, facts


def test_a_pattern_row_is_written_for_every_record_of_every_document() -> None:
    sheet = _table(
        ["Période", "Discipline", "Note"], ["{document.period}", "{discipline}", "{score}"]
    )

    table, facts = _filled(sheet)

    assert table.headers == ["Période", "Discipline", "Note"]
    assert table.rows == [
        ["Trimestre 1", "Nage libre", "16.28"],
        ["Trimestre 1", "Dos", "14.5"],
        ["Trimestre 2", "Nage libre", "17"],
    ]
    (told,) = facts.tables
    assert (told.name, told.of, told.rows, told.unknown) == ("Scores", "records", 3, ())
    assert facts.shown == {"records": 3}


def test_a_figure_written_with_a_decimal_comma_makes_a_column_of_numbers() -> None:
    table, _ = _filled(_table(["Discipline", "Note"], ["{discipline}", "{score}"]))

    _, score = infer_column_types(table.headers, table.rows)
    assert score.numeric


@pytest.mark.parametrize(
    ("written", "plain"),
    [
        ("16,28", "16.28"),
        ("0,5", "0.5"),
        ("-3,5", "-3.5"),
        ("−3,5", "-3.5"),
        ("+3,5", "+3.5"),
        ("1 234,56", "1234.56"),
        # A document groups its digits by a space a line never breaks at: written here by
        # its code point, since a typed one reads as an ordinary space.
        ("1\u00a0234,56", "1234.56"),
        ("1\u202f234,56", "1234.56"),
        ("12\u2009345\u2009678,9", "12345678.9"),
        ("12,5\u00a0%", "12.5%"),
        ("1 234,567", "1234.567"),
        ("12,5 %", "12.5%"),
        ("12,5%", "12.5%"),
        ("3,14159", "3.14159"),
        (" 16,28 ", "16.28"),
    ],
)
def test_a_decimal_comma_becomes_the_dot_the_renderer_reads(written: str, plain: str) -> None:
    assert plain_number(written) == plain


@pytest.mark.parametrize(
    "written",
    [
        # Three digits after one comma: a thousand in one language, a decimal in another.
        "1,234",
        "12,345",
        # Already what the renderer reads, or no number at all.
        "17",
        "14.5",
        "1,234.56",
        "12 345",
        "01/01/2025",
        "137,09 €",
        "Abs",
        "",
        "3,4,5",
        "1 23,5",
        "16,28 points",
    ],
)
def test_what_is_not_surely_a_decimal_comma_is_left_as_written(written: str) -> None:
    # A value the renderer cannot read stays text, shown as its document writes it: a
    # guess would change a figure without anybody seeing it.
    assert plain_number(written) == written


def test_a_row_may_be_a_remark_or_a_document() -> None:
    remarks = _table(
        ["Période", "Sujet", "Remarque"], ["{document.period}", "{remark.about}", "{remark.text}"]
    )
    documents = _table(
        ["Fichier", "Membre", "Période"], ["{file}", "{document.member}", "{document.period}"]
    )

    content, facts = with_dataset_rows(_workbook(remarks, documents), DATA)

    by_remark, by_document = content.sheets
    assert by_remark.rows == [["Trimestre 1", "the committee", "Bon trimestre."]]
    assert by_document.rows == [
        ["camille-t1.pdf", "Camille Vasseur", "Trimestre 1"],
        ["camille-t2.pdf", "Camille Vasseur", "Trimestre 2"],
    ]
    assert [told.of for told in facts.tables] == ["remarks", "documents"]
    assert facts.shown == {"remarks": 1, "documents": 2}


def test_a_field_is_found_however_its_name_is_spelled() -> None:
    table, facts = _filled(_table(["Période", "Note"], ["{ Document.Period }", "{SCORE}"]))

    assert table.rows[0] == ["Trimestre 1", "16.28"]
    assert facts.tables[0].unknown == ()


def test_a_field_of_the_document_is_found_without_its_prefix() -> None:
    # « period » is no field of a record: it can only be the document's.
    table, _ = _filled(_table(["Période", "Note"], ["{period}", "{score}"]))

    assert table.rows[0] == ["Trimestre 1", "16.28"]


def test_a_cell_may_write_words_around_a_field() -> None:
    table, _ = _filled(_table(["Épreuve", "Note"], ["{discipline} ({document.period})", "{score}"]))

    assert table.rows[1] == ["Dos (Trimestre 1)", "14.5"]


def test_a_field_written_with_doubled_braces_is_read_all_the_same() -> None:
    # A writer that copies a template's own doubling: the braces are no part of a value.
    table, facts = _filled(_table(["Discipline", "Note"], ["{{discipline}}", "{{ score }}"]))

    assert table.rows[0] == ["Nage libre", "16.28"]
    assert facts.tables[0].unknown == ()


def test_a_pattern_may_keep_only_the_records_whose_field_has_a_value() -> None:
    # « Every score of ONE discipline »: the whole data is behind the document, and the
    # request names a part of it. The count is of the rows written, so the result says it.
    sheet = _table(
        ["Période", "Discipline", "Note"],
        ["{document.period}", "{discipline=nage LIBRE}", "{score}"],
    )

    table, facts = _filled(sheet)

    assert table.rows == [
        ["Trimestre 1", "Nage libre", "16.28"],
        ["Trimestre 2", "Nage libre", "17"],
    ]
    assert facts.tables[0].rows == 2
    assert facts.shown == {"records": 2}


def test_two_conditions_in_a_pattern_both_hold() -> None:
    sheet = _table(
        ["Discipline", "Note"],
        ["{discipline=Nage libre}", "{score}", "{document.period=Trimestre 2}"],
    )

    table, _ = _filled(sheet)

    assert table.rows == [["Nage libre", "17", "Trimestre 2"]]


def test_a_value_no_record_has_writes_no_row_and_the_count_says_so() -> None:
    table, facts = _filled(_table(["Discipline", "Note"], ["{discipline=Papillon}", "{score}"]))

    assert table.rows == []
    assert facts.tables[0].rows == 0
    assert facts.shown == {"records": 0}


def test_a_condition_on_a_field_the_data_does_not_have_keeps_every_record() -> None:
    # A condition nobody can test filters nothing, and its field is said unknown: an
    # empty document would pass for « no such record ».
    table, facts = _filled(_table(["Discipline", "Niveau"], ["{discipline}", "{level=Expert}"]))

    assert len(table.rows) == 3
    assert table.headers == ["Discipline"]
    assert facts.tables[0].unknown == ("level",)


@pytest.mark.parametrize("cell", ["{coach}", "Entraîneur : {coach}"])
def test_a_field_the_data_does_not_have_is_left_out_and_said(cell: str) -> None:
    sheet = _table(["Discipline", "Entraîneur", "Note"], ["{discipline}", cell, "{score}"])

    table, facts = _filled(sheet)

    # An empty column, or the same words on every row beside nothing, would read as data
    # the documents do not give.
    assert table.headers == ["Discipline", "Note"]
    assert table.rows[0] == ["Nage libre", "16.28"]
    assert facts.tables[0].unknown == ("coach",)


def test_a_cell_that_names_no_field_is_written_on_every_row() -> None:
    table, _ = _filled(
        _table(["Discipline", "Saison", "Note"], ["{discipline}", "2025", "{score}"])
    )

    assert table.headers == ["Discipline", "Saison", "Note"]
    assert [row[1] for row in table.rows] == ["2025", "2025", "2025"]


def test_a_pattern_that_names_no_field_of_the_data_shows_them_all() -> None:
    # The rows are owed whatever the pattern is worth: every record, every field.
    table, facts = _filled(_table(["Matière", "Note"], ["{matiere}", "{note}"]))

    assert table.headers == ["file", "discipline", "score", "rank"]
    assert table.rows[0] == ["camille-t1.pdf", "Nage libre", "16.28", "2"]
    assert len(table.rows) == 3
    assert facts.tables[0].unknown == ("matiere", "note")


def test_rows_the_writer_typed_stay_beside_the_rows_of_the_data() -> None:
    sheet = _table(["Discipline", "Note"], ["Objectif du club", "15"], ["{discipline}", "{score}"])

    table, facts = _filled(sheet)

    assert table.rows[0] == ["Objectif du club", "15"]
    assert len(table.rows) == 4
    assert facts.tables[0].rows == 3


def test_a_pattern_of_unknown_fields_beside_typed_rows_is_taken_out_and_said() -> None:
    # Left in, it would be shown as it was typed: a row of braces in the person's document.
    sheet = _table(["Discipline", "Note"], ["Objectif du club", "15"], ["{matiere}", "{note}"])

    table, facts = _filled(sheet)

    assert table.rows == [["Objectif du club", "15"]]
    (told,) = facts.tables
    assert (told.rows, told.unknown) == (0, ("matiere", "note"))
    assert facts.shown == {"records": 0}


def test_the_fields_of_a_remark_are_found_without_their_prefix_when_no_record_has_them() -> None:
    table, facts = _filled(_table(["Sujet", "Remarque"], ["{about}", "{text}"]))

    assert table.rows == [["the committee", "Bon trimestre."]]
    assert facts.tables[0].of == "remarks"


def test_a_name_a_record_and_its_document_share_is_the_record_s() -> None:
    data = [
        {
            "file": "a.pdf",
            "document": {"date": "01/09/2025"},
            "records": [{"date": "03/09/2025", "label": "Stage"}],
            "remarks": [],
        }
    ]
    sheet = _table(["Jour", "Édition", "Libellé"], ["{date}", "{document.date}", "{label}"])

    content, _ = with_dataset_rows(_workbook(sheet), data)

    assert content.sheets[0].rows == [["03/09/2025", "01/09/2025", "Stage"]]


def test_a_name_a_record_and_a_remark_share_is_the_record_s() -> None:
    # « text » is what a remark says, and may be a field of a record too: a pattern that
    # names it bare is a row per record, and a remark is asked for by its prefix.
    data = [
        {
            "file": "a.pdf",
            "document": {},
            "records": [{"text": "Ligne une"}, {"text": "Ligne deux"}],
            "remarks": [{"about": "", "text": "Une remarque"}],
        }
    ]

    by_record, _ = with_dataset_rows(_workbook(_table(["Texte"], ["{text}"])), data)
    by_remark, _ = with_dataset_rows(_workbook(_table(["Texte"], ["{remark.text}"])), data)

    assert by_record.sheets[0].rows == [["Ligne une"], ["Ligne deux"]]
    assert by_remark.sheets[0].rows == [["Une remarque"]]


def test_what_the_writer_declared_of_its_columns_is_kept() -> None:
    sheet = _table(
        ["Discipline", "Note"],
        ["{discipline}", "{score}"],
        columns=[{"header": "Note", "kind": "quantity", "total": "average"}],
        chart={"intent": "compare", "values": ["Note"]},
    )

    table, _ = _filled(sheet)

    assert [(spec.header, spec.total) for spec in table.columns] == [("Note", "average")]
    assert table.chart is not None and table.chart.values == ["Note"]


def test_a_table_typed_by_the_writer_is_left_as_it_is() -> None:
    typed = _table(["Période", "Moyenne"], ["T1", "15.4"], ["T2 {à confirmer}", "16.1"])

    content, facts = with_dataset_rows(_workbook(typed), DATA)

    assert content.sheets == [typed]
    assert facts.tables == () and facts.shown == {}


def test_without_a_dataset_nothing_is_read_as_a_pattern() -> None:
    sheet = _table(["Discipline"], ["{discipline}"])

    content, facts = with_dataset_rows(_workbook(sheet), None)

    assert content.sheets == [sheet]
    assert facts.tables == ()


def test_a_value_of_the_data_is_never_read_as_a_pattern_again() -> None:
    data = [
        {
            "file": "a.pdf",
            "document": {},
            "records": [{"label": "{score}", "score": "12,5"}],
            "remarks": [],
        }
    ]

    content, _ = with_dataset_rows(
        _workbook(_table(["Libellé", "Note"], ["{label}", "{score}"])), data
    )

    assert content.sheets[0].rows == [["{score}", "12.5"]]


def test_the_tables_of_a_report_and_of_a_deck_are_filled_where_they_sit() -> None:
    sheet = _table(["Discipline", "Note"], ["{discipline}", "{score}"])
    report = SectionedContent(
        filename_stem="scores",
        title="Scores",
        blocks=[
            SectionBlock(kind="paragraph", text="Les notes de la saison."),
            SectionBlock(kind="table", table=sheet),
            SectionBlock(kind="chart", table=sheet),
        ],
    )
    deck = SlideContent(
        filename_stem="scores",
        title="Scores",
        slides=[
            Slide(title="Bilan", kind="content"),
            Slide(title="Notes", kind="table", table=sheet),
        ],
    )

    filled_report, report_facts = with_dataset_rows(report, DATA)
    filled_deck, deck_facts = with_dataset_rows(deck, DATA)

    assert filled_report.blocks[0] == report.blocks[0]
    for block in filled_report.blocks[1:]:
        assert block.table is not None and len(block.table.rows) == 3
    assert filled_deck.slides[0] == deck.slides[0]
    assert filled_deck.slides[1].table is not None
    assert len(filled_deck.slides[1].table.rows) == 3
    assert [told.rows for told in report_facts.tables] == [3, 3]
    # Two tables of the same records show them once: a count is of the data, not of the cells.
    assert report_facts.shown == {"records": 3}
    assert deck_facts.shown == {"records": 3}


def test_the_documents_the_rows_come_from_are_known() -> None:
    every, second, none = (
        _filled(_table(["Discipline", "Période"], row))[1].documents
        for row in (
            ["{discipline}", "{document.period}"],
            ["{discipline}", "{document.period=Trimestre 2}"],
            ["{discipline=Papillon}", "{document.period}"],
        )
    )

    assert (every, second, none) == ((0, 1), (1,), ())


def test_the_documents_of_several_tables_are_told_once_in_the_order_of_the_data() -> None:
    _, facts = with_dataset_rows(
        _workbook(
            _table(["Discipline", "Période"], ["{discipline}", "{document.period=Trimestre 2}"]),
            _table(["Remarque"], ["{remark.text}"]),
            _table(["Période"], ["{document.period=Trimestre 1}"]),
        ),
        DATA,
    )

    assert facts.documents == (0, 1)


def test_a_table_that_shows_every_field_takes_its_rows_from_every_document() -> None:
    _, facts = _filled(_table(["?"], ["{nothing the data has}"]))

    assert facts.documents == (0, 1)
