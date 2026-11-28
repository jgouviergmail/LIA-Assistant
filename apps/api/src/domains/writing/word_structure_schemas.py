"""Typed, inert presentation geometry derived from the retained Office package."""

from typing import Annotated, Literal

from pydantic import BaseModel, Field


class NativeTabStop(BaseModel):
    """A native tab boundary, without changing its character in the source."""

    position_pt: float = Field(ge=0, description="Tab stop in points from the paragraph start")
    alignment: Literal["left", "right", "center", "decimal", "bar"] = Field(
        description="Native alignment at this stop"
    )
    leader: Literal["none", "dot", "hyphen", "underscore", "heavy", "middleDot"] = Field(
        default="none", description="Native leader between the text and the stop"
    )


class NativeBorder(BaseModel):
    """A bounded visible border; arbitrary document CSS never reaches the browser."""

    kind: Literal["none", "single", "double", "dotted", "dashed"] = Field(
        description="Qualified line appearance"
    )
    width_pt: float = Field(ge=0, le=12, description="Line width in points")
    color: str = Field(pattern=r"^[0-9A-Fa-f]{6}$", description="Resolved RGB line color")


class NativeCellStyle(BaseModel):
    """Whitelisted cell presentation, with no HTML, URL or executable style values."""

    background: str | None = Field(default=None, description="Resolved RGB cell background")
    color: str | None = Field(default=None, description="Resolved inherited RGB text color")
    bold: bool | None = Field(default=None, description="Inherited text weight")
    italic: bool | None = Field(default=None, description="Inherited italic text")
    font_size: float | None = Field(default=None, description="Inherited font size in points")
    vertical_align: Literal["top", "center", "bottom"] = Field(
        default="top", description="Vertical text alignment"
    )
    padding_pt: tuple[float, float, float, float] = Field(
        default=(0, 5.4, 0, 5.4), description="Top, right, bottom and left cell padding in points"
    )
    borders: dict[str, NativeBorder] = Field(
        default_factory=dict, description="Resolved top, right, bottom and left borders"
    )


class NativeParagraphRef(BaseModel):
    """A reference to an immutable paragraph ID, not another copy of its words."""

    kind: Literal["paragraph"] = Field(default="paragraph", description="Paragraph node")
    id: int = Field(ge=0, description="Immutable Word paragraph ID")


class NativeCell(BaseModel):
    """One cell, including native merge geometry and ordered nested content."""

    column: int = Field(ge=0, description="First occupied native grid column")
    column_span: int = Field(ge=1, description="Number of occupied native grid columns")
    row_span: int = Field(default=1, ge=1, description="Number of vertically merged rows")
    continuation: bool = Field(default=False, description="Empty continuation of an earlier cell")
    style: NativeCellStyle = Field(description="Resolved native cell presentation")
    children: tuple[NativeWordNode, ...] = Field(description="Ordered native cell content")


class NativeRow(BaseModel):
    """A row with its native header and minimum height."""

    header: bool = Field(default=False, description="Native repeating or styled header row")
    min_height_pt: float | None = Field(default=None, description="Native minimum row height")
    cells: tuple[NativeCell, ...] = Field(description="Cells in source order")


class NativeTable(BaseModel):
    """A table's native grid, preserving nested tables and merged cells."""

    kind: Literal["table"] = Field(default="table", description="Table node")
    columns_pt: tuple[float, ...] = Field(description="Native grid widths in points")
    width_pt: float | None = Field(default=None, description="Declared table width in points")
    alignment: Literal["left", "center", "right"] = Field(
        default="left", description="Native table alignment"
    )
    rows: tuple[NativeRow, ...] = Field(description="Rows in source order")


type NativeWordNode = Annotated[NativeParagraphRef | NativeTable, Field(discriminator="kind")]

NativeCell.model_rebuild()
NativeRow.model_rebuild()
NativeTable.model_rebuild()
