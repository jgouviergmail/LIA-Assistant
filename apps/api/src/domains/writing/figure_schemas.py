"""A figure asked for a Word document: the request, the model's reading, the receipt.

Two figures, one contract. An IMAGE is drawn by the configured image model from the person's
description. A CHART is drawn by LIA's own renderer from the data the person selected: the
model that reads the selection says what each number is, and supplies none of its own.
"""

from typing import Annotated, Literal, Self
from uuid import UUID

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    field_validator,
    model_validator,
)

from src.core.constants import (
    WRITING_CHART_CELL_MAX_CHARS,
    WRITING_CHART_LABEL_MAX_CHARS,
    WRITING_CHART_MAX_COLUMNS,
    WRITING_CHART_MAX_POINTS,
    WRITING_CHART_MAX_ROWS,
    WRITING_CHART_TEXT_MAX_CHARS,
    WRITING_CHART_TITLE_MAX_CHARS,
    WRITING_CHART_UNIT_MAX_CHARS,
    WRITING_FIGURE_DESCRIPTION_MAX_CHARS,
)
from src.domains.document_generation.schemas import CHART_FORMS, CHART_INTENTS
from src.domains.document_generation.typography import CHART_MAX_SERIES
from src.domains.writing.assist_schemas import JobState
from src.domains.writing.schemas import Command
from src.infrastructure.llm.output_schema import OutputSchema

FigureKind = Literal["image", "chart"]
#: What a drawn value is: an amount of money, a quantity, a share.
ChartValueKind = Literal["amount", "quantity", "percent"]

_Cell = Annotated[str, StringConstraints(strict=True, max_length=WRITING_CHART_CELL_MAX_CHARS)]


def _cut_cell(cell: object) -> object:
    """A cell held to its bound by dropping whole words, never part of one.

    A cell that long is prose (a comment column): a chart reads no label and no figure in
    it, and refusing its whole table would refuse most real ones. The cut falls between two
    words, so that no figure is ever read from half of its digits.
    """
    if not isinstance(cell, str) or len(cell) <= WRITING_CHART_CELL_MAX_CHARS:
        return cell
    kept = cell[:WRITING_CHART_CELL_MAX_CHARS]
    if cell[WRITING_CHART_CELL_MAX_CHARS].isspace():
        return kept
    # The bound falls inside a word: that word goes whole.
    last_space = max(
        (index for index, character in enumerate(kept) if character.isspace()), default=-1
    )
    return kept[: last_space + 1].rstrip()


class ChartSelection(BaseModel):
    """The data a chart is drawn from, as the editor read the person's selection.

    A selection of table cells travels as its ROWS, every cell kept apart; any other
    selection travels as its words. Exactly one of the two is given, and either way the
    whole holds at most ``WRITING_CHART_TEXT_MAX_CHARS`` characters.
    """

    model_config = ConfigDict(extra="forbid")
    rows: list[Annotated[list[_Cell], Field(max_length=WRITING_CHART_MAX_COLUMNS)]] = Field(
        default_factory=list,
        max_length=WRITING_CHART_MAX_ROWS,
        description="Selected table cells, row by row, as written",
        repr=False,
    )
    text: Annotated[
        str, StringConstraints(strict=True, max_length=WRITING_CHART_TEXT_MAX_CHARS)
    ] = Field(default="", description="Selected words, when the selection is no table", repr=False)

    @field_validator("rows", mode="before")
    @classmethod
    def long_cells_cut(cls, rows: object) -> object:
        """Repair what is mechanical before validating: a cell past its bound is cut.

        Args:
            rows: The rows as sent.

        Returns:
            The rows, every text cell within its bound; anything else left to validation.
        """
        if not isinstance(rows, list):
            return rows
        return [[_cut_cell(cell) for cell in row] if isinstance(row, list) else row for row in rows]

    @model_validator(mode="after")
    def one_shape_holding_something(self) -> Self:
        """Refuse an empty selection, one given both ways, and cells past the whole's bound.

        Returns:
            The selection.

        Raises:
            ValueError: When it holds nothing, both rows and words, or too much.
        """
        has_rows = any(cell.strip() for row in self.rows for cell in row)
        has_text = bool(self.text.strip())
        if has_rows == has_text:
            raise ValueError("a chart selection is its rows or its text, and holds something")
        if sum(len(cell) for row in self.rows for cell in row) > WRITING_CHART_TEXT_MAX_CHARS:
            raise ValueError("the selected cells hold too much text")
        return self

    def words(self) -> str:
        """The selection as one text: what a chart's labels are looked for in."""
        if self.rows:
            return "\n".join("\t".join(row) for row in self.rows)
        return self.text


class FigureCommand(Command):
    """One figure asked for a Word document."""

    kind: FigureKind = Field(description="An image the model draws, or a chart of selected data")
    description: Annotated[
        str, StringConstraints(strict=True, max_length=WRITING_FIGURE_DESCRIPTION_MAX_CHARS)
    ] = Field(
        default="",
        description="What the image shows; for a chart, an optional title or form request",
        repr=False,
    )
    selection: ChartSelection | None = Field(
        default=None, description="The selected data: a chart only", repr=False
    )

    @model_validator(mode="after")
    def what_each_kind_needs(self) -> Self:
        """An image needs its description and no data; a chart needs its data.

        Returns:
            The command.

        Raises:
            ValueError: When the fields do not match the kind.
        """
        if self.kind == "image":
            if not self.description.strip():
                raise ValueError("an image needs a description")
            if self.selection is not None:
                raise ValueError("an image reads no selection")
        elif self.selection is None:
            raise ValueError("a chart needs the selected data")
        return self


class ModelChartSeries(BaseModel):
    """One measure the chart draws."""

    model_config = ConfigDict(extra="forbid")
    name: str = Field(
        max_length=WRITING_CHART_LABEL_MAX_CHARS,
        description="What the values measure, as the selection names it",
    )
    kind: ChartValueKind = Field(description="An amount of money, a quantity, or a share")
    unit: str = Field(
        max_length=WRITING_CHART_UNIT_MAX_CHARS,
        description="Currency code or unit symbol, with its scale (k, M); empty when none",
    )


class ModelChartPoint(BaseModel):
    """One labelled point: a value per series, in the series' order."""

    model_config = ConfigDict(extra="forbid")
    label: str = Field(
        max_length=WRITING_CHART_LABEL_MAX_CHARS,
        description="The words naming the point, copied from the selection; empty when none",
    )
    values: list[str | None] = Field(
        max_length=CHART_MAX_SERIES,
        description="One number per series, plain digits (1234.5), or null when missing",
    )


class ModelChartReading(OutputSchema):
    """What a selection holds, said so that a renderer can draw it."""

    model_config = ConfigDict(extra="forbid")
    title: str = Field(
        max_length=WRITING_CHART_TITLE_MAX_CHARS, description="Short title of the chart"
    )
    intent: str = Field(
        description="What the chart shows", json_schema_extra={"enum": [*CHART_INTENTS]}
    )
    form: str = Field(
        description="Only when the person named a chart type; empty otherwise",
        json_schema_extra={"enum": ["", *CHART_FORMS]},
    )
    category: str = Field(
        max_length=WRITING_CHART_LABEL_MAX_CHARS,
        description="What the labels are (Month, Country); empty when the selection names none",
    )
    series: list[ModelChartSeries] = Field(
        max_length=CHART_MAX_SERIES, description="The measures drawn, in order"
    )
    points: list[ModelChartPoint] = Field(
        max_length=WRITING_CHART_MAX_POINTS, description="The points, in the selection's order"
    )
    overflow: bool = Field(
        description="True when the selection holds more measures or more items than a chart "
        "takes and the request does not say which to keep; series and points are then empty"
    )


class FigureFile(BaseModel):
    """The picture of a finished figure: a generated file of the account."""

    attachment_id: UUID = Field(description="The generated file")
    mime_type: str = Field(description="Its media type")
    alt: str = Field(description="What it shows, in a few words")


class FigureReceipt(BaseModel):
    """Durable status of one figure; its picture once it is ready."""

    id: UUID = Field(description="Opaque generation identity")
    kind: FigureKind = Field(description="An image, or a chart")
    state: JobState = Field(description="Outcome of the admitted generation")
    figure: FigureFile | None = Field(description="The picture, once ready and still kept")
    error_code: str | None = Field(description="Bounded reason if no picture was produced")


__all__ = [
    "ChartSelection",
    "ChartValueKind",
    "FigureCommand",
    "FigureFile",
    "FigureKind",
    "FigureReceipt",
    "ModelChartPoint",
    "ModelChartReading",
    "ModelChartSeries",
]
