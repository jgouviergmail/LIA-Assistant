"""Project native body and table topology without copying or rewriting editorial text."""

from lxml import etree

from src.domains.writing.word_package import WORD
from src.domains.writing.word_runs import read_text
from src.domains.writing.word_structure_schemas import (
    NativeCell,
    NativeParagraphRef,
    NativeRow,
    NativeTable,
    NativeWordNode,
)
from src.domains.writing.word_table_styles import TableStyles, native_int, native_value, table_look


def _compact_grid(columns: tuple[float, ...], rows: list[NativeRow]) -> tuple[float, ...]:
    """Remove unused grid boundaries, bounding browser columns by actual source cells."""
    if not columns:
        return columns
    boundaries = {0, len(columns)}
    for row in rows:
        for cell in row.cells:
            boundaries.update((cell.column, cell.column + cell.column_span))
    if max(boundaries) > len(columns):
        return columns
    ordered = sorted(boundaries)
    positions = {boundary: index for index, boundary in enumerate(ordered)}
    prefix = [0.0]
    for width in columns:
        prefix.append(prefix[-1] + width)
    for row in rows:
        for cell in row.cells:
            start, stop = positions[cell.column], positions[cell.column + cell.column_span]
            cell.column, cell.column_span = start, stop - start
    return tuple(
        prefix[right] - prefix[left] for left, right in zip(ordered, ordered[1:], strict=False)
    )


def _qualified_table(table: etree._Element) -> bool:
    # A conformant Word cell contains at least one paragraph. Invalid empty-cell floods
    # fall back to their existing text projection rather than building unbounded HTML.
    rows = table.findall(WORD + "tr")
    return (
        bool(rows)
        and all(row.find(WORD + "tc") is not None for row in rows)
        and all(cell.find(f".//{WORD}p") is not None for cell in table.iter(WORD + "tc"))
    )


def _header_row(table: etree._Element, row: etree._Element, index: int) -> bool:
    """Honor explicit false values on the repeating-header switch."""
    repeating = row.find(f"{WORD}trPr/{WORD}tblHeader")
    return (index == 0 and table_look(table, "firstRow")) or (
        repeating is not None and repeating.get(WORD + "val", "1") in ("1", "true", "on")
    )


def _continue_merge(origin: NativeCell, continuation: NativeCell) -> None:
    """A merged cell's visible bottom edge belongs to its final source row."""
    origin.row_span += 1
    if (bottom := continuation.style.borders.get("bottom")) is not None:
        origin.style.borders = {**origin.style.borders, "bottom": bottom}


def _cell_has_content(cell: etree._Element) -> bool:
    """Pictures and nested tables must never disappear as empty merge placeholders."""
    return (
        any(read_text(p) for p in cell.iter(WORD + "p"))
        or next(cell.iter(WORD + "drawing", WORD + "pict", WORD + "tbl"), None) is not None
    )


class WordStructure:
    """One linear source walk; merge ownership is scoped to each table and row."""

    def __init__(self, body: etree._Element, styles: TableStyles) -> None:
        self.paragraph_ids = {node: index for index, node in enumerate(body.iter(WORD + "p"))}
        self.styles = styles

    def children(self, parent: etree._Element) -> tuple[NativeWordNode, ...]:
        """Keep paragraphs and tables in source order, including content-control wrappers."""
        result: list[NativeWordNode] = []
        for child in parent:
            if child.tag == WORD + "p":
                result.append(NativeParagraphRef(id=self.paragraph_ids[child]))
                # Protected text boxes still keep their pre-existing paragraph identities.
                result.extend(self.children(child))
            elif child.tag == WORD + "tbl":
                if _qualified_table(child):
                    result.append(self._table(child))
                else:
                    result.extend(self.children(child))
            else:
                result.extend(self.children(child))
        return tuple(result)

    def _table(self, table: etree._Element) -> NativeTable:
        rows = table.findall(WORD + "tr")
        grid = tuple(
            min(native_int(column.get(WORD + "w")) / 20, 1440)
            for column in table.findall(f"{WORD}tblGrid/{WORD}gridCol")
        )
        width = len(grid) or max((len(row.findall(WORD + "tc")) for row in rows), default=1)
        active: dict[tuple[int, int], NativeCell] = {}
        projected: list[NativeRow] = []
        for index, row in enumerate(rows):
            cells, active = self._cells(table, row, index, len(rows), width, active)
            height = row.find(f"{WORD}trPr/{WORD}trHeight")
            projected.append(
                NativeRow(
                    header=_header_row(table, row, index),
                    min_height_pt=(
                        min(native_int(height.get(WORD + "val")) / 20, 1440)
                        if height is not None
                        else None
                    ),
                    cells=cells,
                )
            )
        size = table.find(f"{WORD}tblPr/{WORD}tblW")
        alignment = native_value(table.find(WORD + "tblPr"), "jc", "left")
        return NativeTable.model_validate(
            {
                "columns_pt": _compact_grid(grid, projected),
                "width_pt": (
                    min(native_int(size.get(WORD + "w")) / 20, 1440)
                    if size is not None and size.get(WORD + "type") == "dxa"
                    else None
                ),
                "alignment": alignment if alignment in ("left", "center", "right") else "left",
                "rows": projected,
            }
        )

    def _cells(
        self,
        table: etree._Element,
        row: etree._Element,
        index: int,
        row_count: int,
        width: int,
        active: dict[tuple[int, int], NativeCell],
    ) -> tuple[tuple[NativeCell, ...], dict[tuple[int, int], NativeCell]]:
        column = min(native_int(native_value(row.find(WORD + "trPr"), "gridBefore")), width)
        cells: list[NativeCell] = []
        continued: dict[tuple[int, int], NativeCell] = {}
        for cell in row.findall(WORD + "tc"):
            props = cell.find(WORD + "tcPr")
            span = min(
                max(native_int(native_value(props, "gridSpan"), 1), 1), max(1, width - column)
            )
            merge = props.find(WORD + "vMerge") if props is not None else None
            key = column, span
            # Malformed nonempty continuations stay visible instead of discarding their text.
            continuation = (
                merge is not None
                and merge.get(WORD + "val") != "restart"
                and key in active
                and not _cell_has_content(cell)
            )
            item = NativeCell(
                column=column,
                column_span=span,
                continuation=continuation,
                style=self.styles.cell(table, cell, index, column, row_count, width, span),
                children=self.children(cell),
            )
            if continuation:
                _continue_merge(active[key], item)
                continued[key] = active[key]
            elif merge is not None and merge.get(WORD + "val") == "restart":
                continued[key] = item
            cells.append(item)
            column += span
        return tuple(cells), continued
