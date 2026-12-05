"""A chart of the data a person selected: held to the selection, drawn by LIA's renderer.

The model reads the selection and says what it holds; this module refuses what the selection
does not state and hands the rest to the document renderer's chart engine (ADR-274), which
picks the form the data can bear and draws it. Three structural rules decide a refusal:

- every value is a plain number the selection holds, under one of its plausible readings
  (``figure_numbers``);
- in a selection of table cells, the values of ONE point stand together in one row or one
  column: a value taken from another line is a figure moved, as wrong as a figure invented;
- every word of a label is a word of the selection.

Nothing is repaired past what is mechanical (a missing value slot is a gap, an extra one is
dropped): a chart with one false figure is refused whole, never drawn without it.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal
from typing import Final

from src.core.constants import WRITING_CHART_WIDTH_PT
from src.core.i18n_documents import document_label
from src.domains.document_generation import typography
from src.domains.document_generation.charts import chart_data
from src.domains.document_generation.columns import normalize_table
from src.domains.document_generation.computation import compute_table
from src.domains.document_generation.raster import svg_to_png
from src.domains.document_generation.renderers.chart_svg import draw_chart
from src.domains.document_generation.schemas import ChartSpec, ColumnSpec, TableSheet
from src.domains.writing.errors import refuse
from src.domains.writing.figure_numbers import canonical_number, written_numbers
from src.domains.writing.figure_schemas import (
    ChartSelection,
    ModelChartPoint,
    ModelChartReading,
    ModelChartSeries,
)

#: Scripts written without a space between words: there, each character is a word. A label
#: copied from such a text (« 一月 » out of « 一月销售额为123万元 ») is held by its characters.
_UNSPACED_RANGES: Final = (
    (0x0E00, 0x0E7F),  # Thai
    (0x0E80, 0x0EFF),  # Lao
    (0x1000, 0x109F),  # Myanmar
    (0x1780, 0x17FF),  # Khmer
    (0x3040, 0x30FF),  # Hiragana and Katakana
    (0x3400, 0x4DBF),  # CJK ideographs, extension A
    (0x4E00, 0x9FFF),  # CJK ideographs
    (0xAC00, 0xD7AF),  # Hangul syllables
    (0xF900, 0xFAFF),  # CJK compatibility ideographs
)
_UNSPACED: Final = "".join(
    f"{re.escape(chr(first))}-{re.escape(chr(last))}" for first, last in _UNSPACED_RANGES
)
#: The words of a label, compared without case: letters and digits, whatever the script.
_WORD: Final = re.compile(rf"[{_UNSPACED}]|[^\W{_UNSPACED}]+")
#: The selection holds nothing a chart can show.
NO_DATA: Final = "writing_chart_no_data"
#: The reading states a figure, or names a point, the selection does not hold.
UNFAITHFUL: Final = "writing_chart_unfaithful"
#: The selection holds more than one chart takes (the assists' own code for a long passage).
TOO_LONG: Final = "writing_selection_too_long"


@dataclass(frozen=True, slots=True)
class DrawnChart:
    """A chart as a picture.

    Attributes:
        png: The picture.
        title: Its title, possibly empty.
        description: Every value in words, for a reader who cannot see the picture.
    """

    png: bytes
    title: str
    description: str


def _words(text: str) -> frozenset[str]:
    return frozenset(word.casefold() for word in _WORD.findall(text))


@dataclass(frozen=True, slots=True)
class _Line:
    """One row or one column of the selected cells: its numbers and its words."""

    numbers: frozenset[Decimal]
    words: frozenset[str]


def _lines(rows: Sequence[Sequence[str]]) -> list[_Line]:
    """Every row and every column of a selection of cells."""
    width = max((len(row) for row in rows), default=0)
    columns = [[row[index] for row in rows if index < len(row)] for index in range(width)]
    return [
        _Line(
            # A cell stands apart from its neighbours: its digit groups are one figure.
            numbers=frozenset(
                number for cell in cells for number in written_numbers(cell, cell=True)
            ),
            words=_words(" ".join(cells)),
        )
        for cells in (*rows, *columns)
    ]


def _values(point: ModelChartPoint, series: int) -> list[Decimal | None]:
    """A point's values, one per series: plain numbers, a missing slot read as a gap.

    Raises:
        BaseAPIException: 422 ``writing_chart_unfaithful`` for a value that is no plain number.
    """
    values: list[Decimal | None] = []
    for spelled in [*point.values[:series], *([None] * (series - len(point.values)))]:
        if spelled is None or not spelled.strip():
            values.append(None)
            continue
        number = canonical_number(spelled)
        if number is None:
            refuse(UNFAITHFUL, 422)
        values.append(number)
    return values


def _held_together(label: str, numbers: Sequence[Decimal], lines: Sequence[_Line]) -> bool:
    """Whether one row or one column of the selection holds the point's label and values."""
    wanted_words = _words(label)
    return any(
        all(number in line.numbers for number in numbers) and wanted_words <= line.words
        for line in lines
    )


def _held(selection: ChartSelection, lines: Sequence[_Line]) -> frozenset[Decimal]:
    """Every number the selection states: its cells' when it is a table, else its words'."""
    if lines:
        return frozenset(number for line in lines for number in line.numbers)
    return written_numbers(selection.text)


def require_figures(selection: ChartSelection) -> None:
    """Refuse a selection that states no number, before anything is reserved or read.

    A chart of words alone cannot exist: saying so costs nothing, where a model's reading
    of them would be paid for to learn the same.

    Args:
        selection: What the person selected.

    Raises:
        BaseAPIException: 422 ``writing_chart_no_data``.
    """
    if not _held(selection, _lines(selection.rows)):
        refuse(NO_DATA, 422)


def _require_faithful(
    points: Sequence[tuple[str, list[Decimal | None]]], selection: ChartSelection
) -> None:
    """Refuse a reading that states what the selection does not.

    Args:
        points: Each point's label and values.
        selection: What the person selected.

    Raises:
        BaseAPIException: 422 ``writing_chart_unfaithful``.
    """
    lines = _lines(selection.rows)
    held = _held(selection, lines)
    known_words = _words(selection.words())
    for label, values in points:
        numbers = [value for value in values if value is not None]
        if not all(number in held for number in numbers) or not _words(label) <= known_words:
            refuse(UNFAITHFUL, 422)
        if lines and not _held_together(label, numbers, lines):
            refuse(UNFAITHFUL, 422)


def _unique(names: Sequence[str], language: str) -> list[str]:
    """Column headers that differ, case aside: a chart names its columns by their header."""
    taken: set[str] = set()
    result: list[str] = []
    for position, raw in enumerate(names, start=1):
        base = " ".join(raw.split()) or document_label(
            language, "documents.column_label", n=position
        )
        name, suffix = base, 2
        while name.casefold() in taken:
            name = f"{base} ({suffix})"
            suffix += 1
        taken.add(name.casefold())
        result.append(name)
    return result


def _cell(value: Decimal | None, series: ModelChartSeries) -> str:
    """A value as the table engine reads it: digits, and its sign for a share."""
    if value is None:
        return ""
    written = format(value, "f")
    return f"{written}%" if series.kind == "percent" else written


def chart_table(reading: ModelChartReading, selection: ChartSelection, language: str) -> TableSheet:
    """The table a chart is drawn from, every value held to the selection.

    Args:
        reading: What the model says the selection holds.
        selection: What the person selected.
        language: The reader's backend-canonical language, for a generated header.

    Returns:
        The table with its chart declared: one label column, one column per series.

    Raises:
        BaseAPIException: 413 ``writing_selection_too_long`` when the selection holds more
            than one chart takes; 422 ``writing_chart_no_data`` when the reading draws
            nothing, ``writing_chart_unfaithful`` when it states what the selection does not.
    """
    if reading.overflow:
        # More items than a chart takes: nothing is chosen among them, the person selects less.
        refuse(TOO_LONG, 413)
    series = list(reading.series)
    if not series or not reading.points:
        refuse(NO_DATA, 422)
    points = [
        (" ".join(point.label.split()), _values(point, len(series))) for point in reading.points
    ]
    points = [(label, values) for label, values in points if any(v is not None for v in values)]
    if not points:
        refuse(NO_DATA, 422)
    _require_faithful(points, selection)
    headers = _unique([reading.category, *(one.name for one in series)], language)
    return TableSheet(
        name=reading.title,
        headers=headers,
        rows=[
            [
                label or str(position),
                *(_cell(value, one) for value, one in zip(values, series, strict=True)),
            ]
            for position, (label, values) in enumerate(points, start=1)
        ],
        columns=[
            # A label that reads as a number (a year, a rank) names a point, never a measure.
            ColumnSpec(header=headers[0], kind="text"),
            *(
                ColumnSpec(header=header, kind=one.kind, unit=one.unit)
                for header, one in zip(headers[1:], series, strict=True)
            ),
        ],
        chart=ChartSpec(
            intent=reading.intent,
            form=reading.form,
            category=headers[0],
            values=headers[1:],
            title=reading.title,
        ),
    )


def draw_selection_chart(
    reading: ModelChartReading, selection: ChartSelection, language: str
) -> DrawnChart:
    """Draw the chart of a selection. CPU-bound: call it off the event loop.

    Args:
        reading: What the model says the selection holds.
        selection: What the person selected.
        language: The reader's backend-canonical language.

    Returns:
        The picture, its title and its words.

    Raises:
        BaseAPIException: 422 ``writing_chart_no_data`` when nothing can be drawn (no
            measure, a single point), ``writing_chart_unfaithful`` (see :func:`chart_table`).
    """
    canonical = normalize_table(chart_table(reading, selection, language), language)
    if canonical is None or canonical.chart is None:
        refuse(NO_DATA, 422)
    data = chart_data(compute_table(canonical), language, typography.palette_for("").series)
    if data is None:
        refuse(NO_DATA, 422)
    # No caption accompanies a picture inserted in a text: it carries its own title.
    figure = draw_chart(data, WRITING_CHART_WIDTH_PT, language, headed=True)
    return DrawnChart(
        png=svg_to_png(figure.svg.encode("utf-8"), dpi=typography.CHART_RASTER_DPI),
        title=data.title,
        description=figure.description,
    )


__all__ = [
    "NO_DATA",
    "TOO_LONG",
    "UNFAITHFUL",
    "DrawnChart",
    "chart_table",
    "draw_selection_chart",
    "require_figures",
]
