"""A chart of a selection states only what the selection holds.

What must hold: a faithful reading is drawn as a picture by the document renderer's chart
engine; a value the selection does not state, a value moved to another line of a table, a
label made of words the selection does not hold, or a value that is no plain number refuses
the WHOLE chart; a reading that draws nothing is said, never drawn empty; a selection that
holds more than a chart takes is refused, never cut in silence; a cell of prose is cut
between two words instead of refusing its table.
"""

from __future__ import annotations

import pytest

from src.core.constants import WRITING_CHART_CELL_MAX_CHARS
from src.core.exceptions import BaseAPIException
from src.domains.writing.figure_chart import (
    NO_DATA,
    TOO_LONG,
    UNFAITHFUL,
    chart_table,
    draw_selection_chart,
    require_figures,
)
from src.domains.writing.figure_schemas import (
    ChartSelection,
    ModelChartPoint,
    ModelChartReading,
    ModelChartSeries,
)

pytestmark = pytest.mark.unit

PNG_MAGIC = b"\x89PNG\r\n\x1a\n"
NARROW = "\N{NARROW NO-BREAK SPACE}"

SALES = ChartSelection(
    rows=[
        ["Mois", "Ventes", "Marge"],
        ["Janvier", f"1{NARROW}250,50 €", "12 %"],
        ["Février", "980 €", "9,5 %"],
        ["Mars", f"1{NARROW}410 €", "14 %"],
    ]
)


def _series(name: str = "Ventes", kind: str = "amount", unit: str = "EUR") -> ModelChartSeries:
    return ModelChartSeries.model_validate({"name": name, "kind": kind, "unit": unit})


def _reading(
    points: list[tuple[str, list[str | None]]],
    *,
    series: list[ModelChartSeries] | None = None,
    intent: str = "compare",
    form: str = "",
    category: str = "Mois",
    title: str = "Ventes du trimestre",
    overflow: bool = False,
) -> ModelChartReading:
    return ModelChartReading(
        title=title,
        intent=intent,
        form=form,
        category=category,
        series=series if series is not None else [_series()],
        points=[ModelChartPoint(label=label, values=values) for label, values in points],
        overflow=overflow,
    )


def _refusal(reading: ModelChartReading, selection: ChartSelection) -> str:
    with pytest.raises(BaseAPIException) as refused:
        chart_table(reading, selection, "fr")
    assert refused.value.status_code == 422
    return str(refused.value.detail["error_code"])


def test_a_faithful_reading_of_a_table_becomes_the_chart_table() -> None:
    table = chart_table(
        _reading([("Janvier", ["1250.50"]), ("Février", ["980"]), ("Mars", ["1410"])]),
        SALES,
        "fr",
    )
    assert table.headers == ["Mois", "Ventes"]
    assert table.rows == [["Janvier", "1250.50"], ["Février", "980"], ["Mars", "1410"]]
    assert table.chart is not None
    assert table.chart.category == "Mois"
    assert table.chart.values == ["Ventes"]
    assert [(spec.header, spec.kind, spec.unit) for spec in table.columns] == [
        ("Mois", "text", ""),
        ("Ventes", "amount", "EUR"),
    ]


def test_a_share_is_written_with_its_sign() -> None:
    table = chart_table(
        _reading(
            [("Janvier", ["12"]), ("Février", ["9.5"]), ("Mars", ["14"])],
            series=[_series("Marge", "percent", "")],
        ),
        SALES,
        "fr",
    )
    assert [row[1] for row in table.rows] == ["12%", "9.5%", "14%"]


def test_a_value_the_selection_does_not_state_refuses_the_whole_chart() -> None:
    reading = _reading([("Janvier", ["1250.50"]), ("Février", ["981"]), ("Mars", ["1410"])])
    assert _refusal(reading, SALES) == UNFAITHFUL


def test_a_value_moved_to_another_row_of_a_table_is_refused() -> None:
    # 980 is February's: stated by the selection, but not on January's row.
    reading = _reading([("Janvier", ["980"]), ("Février", ["1250.50"])])
    assert _refusal(reading, SALES) == UNFAITHFUL


def test_a_table_cell_is_one_figure_never_its_parts() -> None:
    # « 1 250,50 » in a cell is twelve hundred and fifty: neither 1 nor 250.5 is stated there.
    for part in ("250.50", "1", "1250"):
        reading = _reading([("Janvier", [part]), ("Février", ["980"])])
        assert _refusal(reading, SALES) == UNFAITHFUL


def test_values_of_one_point_may_stand_in_one_column() -> None:
    by_column = ChartSelection(
        rows=[["", "Janvier", "Février"], ["Ventes", "120", "95"], ["Coûts", "80", "70"]]
    )
    table = chart_table(
        _reading(
            [("Janvier", ["120", "80"]), ("Février", ["95", "70"])],
            series=[_series("Ventes"), _series("Coûts")],
        ),
        by_column,
        "fr",
    )
    assert table.rows == [["Janvier", "120", "80"], ["Février", "95", "70"]]


def test_a_label_made_of_words_the_selection_does_not_hold_is_refused() -> None:
    reading = _reading([("Avril", ["1250.50"]), ("Février", ["980"])])
    assert _refusal(reading, SALES) == UNFAITHFUL


def test_a_value_that_is_no_plain_number_is_refused() -> None:
    reading = _reading([("Janvier", ["1 250,50"]), ("Février", ["980"])])
    assert _refusal(reading, SALES) == UNFAITHFUL


def test_words_are_held_to_the_selected_text_when_no_table_is_selected() -> None:
    selection = ChartSelection(text="En janvier 12 ventes, en février 15 et en mars 9.")
    table = chart_table(
        _reading(
            [("janvier", ["12"]), ("février", ["15"]), ("mars", ["9"])],
            series=[_series("Ventes", "quantity", "")],
        ),
        selection,
        "fr",
    )
    assert [row[1] for row in table.rows] == ["12", "15", "9"]
    assert _refusal(_reading([("janvier", ["13"]), ("mars", ["9"])]), selection) == UNFAITHFUL


@pytest.mark.parametrize(
    ("text", "labels", "stranger"),
    [
        # Chinese writes a label, its figure and the next word without a space.
        ("一月销售额为123万元，二月为145万元", ("一月", "二月"), "四月"),
        # Korean and Japanese attach a particle to the word they follow.
        ("1월에 123, 2월에 145", ("1월", "2월"), "3월"),
        ("東京は123、大阪は145", ("東京", "大阪"), "京都"),
    ],
)
def test_a_label_copied_from_a_text_written_without_spaces_is_held(
    text: str, labels: tuple[str, str], stranger: str
) -> None:
    selection = ChartSelection(text=text)
    series = [_series("Ventes", "quantity", "")]
    table = chart_table(
        _reading([(labels[0], ["123"]), (labels[1], ["145"])], series=series, category=""),
        selection,
        "zh-CN",
    )
    assert [row[0] for row in table.rows] == list(labels)
    # A label holding a character the selection does not is still a label nobody wrote.
    invented = _reading([(labels[0], ["123"]), (stranger, ["145"])], series=series, category="")
    assert _refusal(invented, selection) == UNFAITHFUL


def test_a_missing_value_is_a_gap_and_an_extra_one_is_dropped() -> None:
    table = chart_table(
        _reading(
            [("Janvier", ["1250.50"]), ("Février", ["980", "9.5", "7"]), ("Mars", [None, "14"])],
            series=[_series(), _series("Marge", "percent", "")],
        ),
        SALES,
        "fr",
    )
    assert table.rows == [
        ["Janvier", "1250.50", ""],
        ["Février", "980", "9.5%"],
        ["Mars", "", "14%"],
    ]


def test_unnamed_points_are_numbered_and_names_are_made_distinct() -> None:
    selection = ChartSelection(text="12 15 9")
    table = chart_table(
        _reading(
            [("", ["12", "15"]), ("", ["9", "12"])],
            series=[_series("Valeur", "quantity", ""), _series("valeur", "quantity", "")],
            category="",
        ),
        selection,
        "fr",
    )
    assert [row[0] for row in table.rows] == ["1", "2"]
    assert len({header.casefold() for header in table.headers}) == 3


@pytest.mark.parametrize(
    "reading",
    [
        _reading([], series=[_series()]),
        _reading([("Janvier", ["1250.50"])], series=[]),
        _reading([("Janvier", [None]), ("Février", [""])]),
    ],
)
def test_a_reading_that_draws_nothing_is_said(reading: ModelChartReading) -> None:
    assert _refusal(reading, SALES) == NO_DATA


def test_a_selection_holding_more_than_a_chart_takes_is_refused_never_cut() -> None:
    with pytest.raises(BaseAPIException) as refused:
        chart_table(_reading([], overflow=True), SALES, "fr")
    assert (refused.value.status_code, refused.value.detail["error_code"]) == (413, TOO_LONG)


@pytest.mark.parametrize(
    "selection",
    [
        ChartSelection(text="Aucun chiffre ici, seulement des mots."),
        ChartSelection(rows=[["Mois", "Ventes"], ["Janvier", "bon"], ["Format A4", "v2"]]),
    ],
)
def test_a_selection_that_states_no_number_is_refused_before_anything_is_read(
    selection: ChartSelection,
) -> None:
    with pytest.raises(BaseAPIException) as refused:
        require_figures(selection)
    assert (refused.value.status_code, refused.value.detail["error_code"]) == (422, NO_DATA)


def test_a_selection_that_states_a_number_may_be_read() -> None:
    require_figures(ChartSelection(text="12 ventes en janvier"))
    require_figures(SALES)


def test_a_single_point_draws_no_chart() -> None:
    with pytest.raises(BaseAPIException) as refused:
        draw_selection_chart(_reading([("Janvier", ["1250.50"])]), SALES, "fr")
    assert refused.value.detail["error_code"] == NO_DATA


def test_a_faithful_reading_is_drawn_as_a_picture_that_says_its_values() -> None:
    chart = draw_selection_chart(
        _reading([("Janvier", ["1250.50"]), ("Février", ["980"]), ("Mars", ["1410"])]),
        SALES,
        "fr",
    )
    assert chart.png.startswith(PNG_MAGIC)
    assert chart.title == "Ventes du trimestre"
    for label in ("Janvier", "Février", "Mars"):
        assert label in chart.description


def test_a_year_that_names_a_point_is_a_label_never_a_measure() -> None:
    selection = ChartSelection(rows=[["Année", "CA"], ["2024", "310"], ["2025", "365"]])
    chart = draw_selection_chart(
        _reading(
            [("2024", ["310"]), ("2025", ["365"])],
            series=[_series("CA", "amount", "k€")],
            intent="trend",
            category="Année",
            title="",
        ),
        selection,
        "fr",
    )
    assert chart.png.startswith(PNG_MAGIC)
    assert "2024" in chart.description and "310" in chart.description


def test_a_cell_of_prose_is_cut_between_two_words_never_inside_a_figure() -> None:
    figure = "1234567890"
    prose = " ".join([figure] * 40)
    assert len(prose) > WRITING_CHART_CELL_MAX_CHARS
    selection = ChartSelection.model_validate(
        {"rows": [["Remarque", "Ventes"], [prose, "12"], ["x" * 500, "15"]]}
    )
    cut = selection.rows[1][0]
    # The table is taken, its long cell within the bound, and no figure is left in half.
    assert 0 < len(cut) <= WRITING_CHART_CELL_MAX_CHARS
    assert set(cut.split()) == {figure}
    # One word longer than the bound holds nothing a chart reads.
    assert selection.rows[2] == ["", "15"]
    assert selection.rows[0] == ["Remarque", "Ventes"]


def test_a_selection_is_its_rows_or_its_words_and_holds_something() -> None:
    for payload in ({}, {"rows": [[" "]], "text": " "}, {"rows": [["a"]], "text": "b"}):
        with pytest.raises(ValueError, match="chart selection"):
            ChartSelection.model_validate(payload)
