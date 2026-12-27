"""Tables a generated document takes from the dataset it is built on (ADR-274).

A document built on a dataset (what a set of the person's documents gives, transcribed
into records) holds EVERY record. Its writer is told the form of the data, never handed
all of it, and types no row of it: a writer asked to copy the figures of thirteen documents
left most of them out (measured 2026-12-23). It writes ONE row of a table as a pattern —
``{discipline}``, ``{document.period}``, ``{remark.text}``, ``{file}`` — and the renderer
writes that row for every item of the data: every record of every document, every remark,
or every document. The names are read by the door every artefact reads them through
(``shared.artefact_fields``).

Nothing is added to the schema a writer answers in: a pattern is a row like any other
until a dataset is there to read it against, and a document built on none is rendered as
it always was. The rows are written BEFORE the document is normalized, so a table of the
data is a table like any other from there on: its columns are typed from its cells, its
totals, summary and chart are computed from every row.

Four repairs, none silent (``TablesFilled`` says what became of every pattern):

- a field the data does not have leaves no empty column: its column is left out;
- a pattern that names no field of the data shows every field: the rows are owed
  whatever the pattern is worth;
- a field of the document is found without its prefix when no record has that name;
- a figure written with a decimal comma becomes the dot the renderer reads, and only when
  it is surely one: three digits after a lone comma are a thousand in one language and a
  decimal in another, so they stay as written, like every value that is no number.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Final

from src.domains.document_generation.schemas import (
    DocumentContent,
    SectionedContent,
    TableSheet,
    TabularContent,
)
from src.domains.shared.artefact_fields import (
    DOCUMENTS,
    FILE,
    RECORDS,
    REFERENCE,
    ArtefactFields,
    Entry,
    Read,
    holds,
    references_in,
    text_of,
)

#: What groups the digits of a number by three: a space, or one of the spaces a line never
#: breaks at (no-break, narrow no-break, thin). Written by their code points: typed, they
#: read as an ordinary space, and were lost that way once (2026-12-24).
_GROUPING: Final = r"[ \u00a0\u202f\u2009]"
_GROUPS: Final = re.compile(_GROUPING)
#: One number written with a decimal comma: a sign (a hyphen or the minus sign U+2212),
#: digits (grouped or not), a comma, digits, and a percent sign at most.
_DECIMAL_COMMA: Final = re.compile(
    rf"^(?P<sign>[+\-\u2212]?)(?P<whole>\d{{1,3}}(?:{_GROUPING}\d{{3}})+|\d+),(?P<fraction>\d+)"
    r"(?P<percent>\s?%)?$"
)
_MINUS_SIGN: Final = "\u2212"


def plain_number(cell: str) -> str:
    """A cell as the renderer reads a number, when it surely is one.

    Args:
        cell: A value as its document writes it.

    Returns:
        The number with a dot for its decimal comma and no digit grouping; the cell
        unchanged when it is no number written with a decimal comma, or when three digits
        follow a lone comma (a thousand in one language, a decimal in another).
    """
    found = _DECIMAL_COMMA.match(cell.strip())
    if found is None:
        return cell
    whole, fraction = _GROUPS.sub("", found["whole"]), found["fraction"]
    if len(fraction) == 3 and whole == found["whole"]:
        return cell
    sign = "-" if found["sign"] == _MINUS_SIGN else found["sign"]
    return f"{sign}{whole}.{fraction}{'%' if found['percent'] else ''}"


@dataclass(frozen=True, slots=True)
class FilledTable:
    """What became of one pattern row.

    Attributes:
        name: The name of its table.
        of: What one of its rows is: a record, a remark or a document of the data.
        rows: How many rows the data gave it.
        unknown: The fields it named that the data does not have.
        documents: The places in the data of the documents these rows come from.
    """

    name: str
    of: str
    rows: int
    unknown: tuple[str, ...]
    documents: tuple[int, ...]


@dataclass(frozen=True, slots=True)
class TablesFilled:
    """What the tables of a document took from its dataset.

    Attributes:
        tables: Every pattern row, in the document's order.
    """

    tables: tuple[FilledTable, ...] = ()

    @property
    def shown(self) -> dict[str, int]:
        """How many items of each kind the document shows in a table.

        A pattern row is written for every item of its kind, so two tables of the same
        records show them once: the count is of the data, never of the cells.
        """
        counts: dict[str, int] = {}
        for table in self.tables:
            counts[table.of] = max(counts.get(table.of, 0), table.rows)
        return counts

    @property
    def documents(self) -> tuple[int, ...]:
        """The places in the data of the documents a table takes a row from, each once."""
        return tuple(sorted({place for table in self.tables for place in table.documents}))


@dataclass(frozen=True, slots=True)
class _Cell:
    """One cell of a pattern row, read against the data.

    Attributes:
        written: The cell as the writer wrote it.
        readers: What reads each of its references, None for a field the data lacks.
        wanted: For each reference, the value a row must have there to be written, as
            ``artefact_fields.same`` compares it; None for a reference that keeps every row.
    """

    written: str
    readers: tuple[Read | None, ...]
    wanted: tuple[str | None, ...]

    @property
    def lost(self) -> bool:
        """Whether the cell names fields, none of which the data has.

        Words around them change nothing: the same words on every row, beside nothing,
        would read as data the documents do not give.
        """
        return bool(self.readers) and not any(self.readers)

    def keeps(self, entry: Entry, item: Entry) -> bool:
        """Whether an item has the values the cell asks of its fields."""
        return all(
            holds(read, value, entry, item)
            for read, value in zip(self.readers, self.wanted, strict=True)
        )

    def of(self, entry: Entry, item: Entry) -> str:
        """The cell for one item: its fields read, the words around them kept."""
        values = iter(
            text_of(read(entry, item)) if read is not None else "" for read in self.readers
        )
        if len(self.readers) == 1 and REFERENCE.fullmatch(self.written.strip()):
            return plain_number(next(values))
        return REFERENCE.sub(lambda _found: next(values), self.written)


def _pattern(
    row: Sequence[str], kind: str, data: ArtefactFields
) -> tuple[list[_Cell], tuple[str, ...]]:
    """A row read as a pattern of one kind, and the fields it names that the data lacks."""
    cells: list[_Cell] = []
    unknown: list[str] = []
    for written in row:
        references = references_in(written)
        readers = tuple(data.reader(name, kind) for name, _ in references)
        unknown.extend(
            name for (name, _), read in zip(references, readers, strict=True) if read is None
        )
        cells.append(_Cell(written, readers, tuple(wanted for _, wanted in references)))
    return cells, tuple(dict.fromkeys(unknown))


def _named(row: Sequence[str]) -> list[str]:
    """Every field a row names, as written, in its order."""
    return [name for cell in row for name, _ in references_in(cell)]


def _is_only_references(row: Sequence[str]) -> bool:
    """Whether every cell a row fills is one reference: a pattern, whatever it names."""
    filled = [cell.strip() for cell in row if cell.strip()]
    return bool(filled) and all(REFERENCE.fullmatch(cell) for cell in filled)


def _filled_from(
    name: str,
    kind: str,
    kept: Sequence[tuple[Entry, Entry]],
    unknown: tuple[str, ...],
    data: ArtefactFields,
) -> FilledTable:
    """What became of a pattern written for some items: how many, and from which documents."""
    places = {data.place(entry) for entry, _ in kept}
    return FilledTable(name, kind, len(kept), unknown, documents=tuple(sorted(places)))


def _every_field(sheet: TableSheet, data: ArtefactFields) -> tuple[TableSheet, FilledTable]:
    """A table whose pattern names nothing the data has: every record, every field."""
    kind = RECORDS if data.fields[RECORDS] else DOCUMENTS
    names = list(data.fields[kind].values())
    items = list(data.items(kind))
    rows = [
        [text_of(entry[FILE]), *(plain_number(text_of(item.get(name))) for name in names)]
        for entry, item in items
    ]
    (pattern,) = sheet.rows
    unknown = tuple(dict.fromkeys(_named(pattern)))
    table = sheet.model_copy(update={"headers": [FILE, *names], "rows": rows})
    return table, _filled_from(sheet.name, kind, items, unknown, data)


class _Rows:
    """The rows of one table as the data writes them, and what became of its patterns."""

    def __init__(self, name: str) -> None:
        self._name = name
        self._rows: list[list[str]] = []
        self._lost: set[int] = set()
        self.told: list[FilledTable] = []

    def typed(self, row: Sequence[str]) -> None:
        """A row that names no field of the data: kept as typed, unless it is a pattern.

        A pattern that names nothing the data has, beside typed rows, would be shown as a
        row of braces: it is taken out, and said.
        """
        if _is_only_references(row):
            unread = tuple(dict.fromkeys(_named(row)))
            self.told.append(FilledTable(self._name, RECORDS, 0, unread, documents=()))
        else:
            self._rows.append(list(row))

    def patterned(self, row: Sequence[str], kind: str, data: ArtefactFields) -> None:
        """A pattern row, written once per item of its kind."""
        cells, unknown = _pattern(row, kind, data)
        self._lost.update(index for index, cell in enumerate(cells) if cell.lost)
        kept = [
            (entry, item)
            for entry, item in data.items(kind)
            if all(cell.keeps(entry, item) for cell in cells)
        ]
        self._rows.extend([cell.of(entry, item) for cell in cells] for entry, item in kept)
        self.told.append(_filled_from(self._name, kind, kept, unknown, data))

    def table(self, sheet: TableSheet) -> TableSheet:
        """The table with these rows, without the columns of fields the data lacks."""
        width = max([len(sheet.headers), *(len(row) for row in self._rows)])
        kept = [index for index in range(width) if index not in self._lost]
        return sheet.model_copy(
            update={
                "headers": [sheet.headers[index] for index in kept if index < len(sheet.headers)],
                "rows": [[row[index] for index in kept if index < len(row)] for row in self._rows],
            }
        )


def _filled(sheet: TableSheet, data: ArtefactFields) -> tuple[TableSheet, list[FilledTable]]:
    """A table with its pattern rows written for every item, and what became of each."""
    kinds = [data.kind_of(_named(row)) for row in sheet.rows]
    if kinds == [None] and _is_only_references(sheet.rows[0]):
        table, told = _every_field(sheet, data)
        return table, [told]
    rows = _Rows(sheet.name)
    for row, kind in zip(sheet.rows, kinds, strict=True):
        if kind is None:
            rows.typed(row)
        else:
            rows.patterned(row, kind, data)
    return rows.table(sheet), rows.told


class _Filler:
    """Writes the pattern rows of one document, and keeps what became of each."""

    def __init__(self, data: Sequence[Entry] | None) -> None:
        self._data = ArtefactFields(data) if data else None
        self.told: list[FilledTable] = []

    def table(self, sheet: TableSheet | None) -> TableSheet | None:
        """A table with its pattern rows written; the table itself when it has none."""
        if sheet is None or self._data is None:
            return sheet
        table, told = _filled(sheet, self._data)
        self.told.extend(told)
        return table


def with_dataset_rows(
    content: DocumentContent, data: Sequence[Mapping[str, Any]] | None
) -> tuple[DocumentContent, TablesFilled]:
    """Write the rows of every table a document patterned on its dataset.

    Args:
        content: The document as its writer returned it, before normalization.
        data: What the document is built on (one entry per document of the dataset:
            ``file``, ``document``, ``records``, ``remarks``); None for a document built
            on no dataset, whose rows are all what was typed.

    Returns:
        The document, every pattern row written once per item of every document, and
        what became of each pattern.
    """
    filler = _Filler(data)
    update: dict[str, Any]
    if isinstance(content, TabularContent):
        update = {"sheets": [filler.table(sheet) for sheet in content.sheets]}
    elif isinstance(content, SectionedContent):
        update = {
            "blocks": [
                block.model_copy(update={"table": filler.table(block.table)})
                for block in content.blocks
            ]
        }
    else:
        update = {
            "slides": [
                slide.model_copy(update={"table": filler.table(slide.table)})
                for slide in content.slides
            ]
        }
    return content.model_copy(update=update), TablesFilled(tuple(filler.told))
