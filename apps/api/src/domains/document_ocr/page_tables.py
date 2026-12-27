"""A PDF page's words, its ruled tables kept as rows (ADR-400 amendment 2026-12-21).

``page.get_text()`` returns a ruled table one cell per line, so the rows a reader sees are
lost: an invoice's line becomes scattered words. A page whose vector drawings can hold a
table is read through PyMuPDF's table finder; each plausible table is written as Markdown
rows where it stands, the page's other blocks kept in the plain reading's order. A table is
rows that relate filled cells, few cells left blank, a merged cell counting as one: a frame
laid around prose relates nothing and reads plain, its lines kept. A row is made of the
page's own WORDS, each placed whole in the cell holding its centre: the library's cell text
cuts a word that crosses a border and marks emphasis (``_word_``), and its Markdown names a
blank header ``Col1`` (measured on the production PDFs, 21/12: 57 of 97 table pages kept
every word that way, 97 of 97 this way). If a single word of the plain reading would still
be missing, the plain reading wins: a table is only ever an improvement.

Stated limits: a table drawn with no line is not found (the finder's text strategy
invents tables on ordinary prose), so it reads as before; a page with fewer drawings than
``PDF_TABLE_MIN_DRAWING_ITEMS`` never asks the finder (it costs ~100 ms on a page of
text). CPU work: callers run it in a thread. Heavy libraries are imported where used.

A reading someone waits for (an attachment, a Drive file, a document joined to a message)
declares it (``waited_reading``): from the moment its PDF is opened, no page's table search
starts past ``PDF_TABLE_WAITED_SECONDS`` (a page begun within it is finished), and the
remaining pages are read plain — every word kept, the rows' layout lost. A space's
indexing declares nothing and reads every table.
"""

from __future__ import annotations

import re
import time
from collections import Counter
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Any

import structlog

from src.core.constants import (
    PDF_TABLE_MIN_COLUMNS,
    PDF_TABLE_MIN_DRAWING_ITEMS,
    PDF_TABLE_MIN_FILLED_SHARE,
    PDF_TABLE_MIN_ROWS,
    PDF_TABLE_WAITED_SECONDS,
)
from src.core.text_decoding import storable_text

logger = structlog.get_logger(__name__)

#: How long the reading under way may look for tables: None reads every page's (indexing).
_WAITED_SECONDS: ContextVar[float | None] = ContextVar("pdf_table_waited_seconds", default=None)

#: The drawing items a ruled table is made of: lines and rectangles.
_RULE_ITEMS = frozenset({"l", "re"})
#: How far a block may stick out of a table's frame and still be one of its cells.
_FRAME_TOLERANCE = 1.0
_WORD = re.compile(r"\w+")

#: A rectangle as PyMuPDF gives it: left, top, right, bottom.
_Box = tuple[float, float, float, float]
#: A word placed by its centre: x, y, its text.
_Placed = tuple[float, float, str]


@contextmanager
def waited_reading(seconds: float = PDF_TABLE_WAITED_SECONDS) -> Iterator[None]:
    """Read the PDFs of this block for someone who waits: no table search starts past ``seconds``.

    Each PDF reader starts its own budget when it opens its document (``table_deadline``).
    Worker threads started inside the block see it (``asyncio.to_thread`` copies the
    context).

    Args:
        seconds: Past this long after a PDF is opened, its pages are read plain.

    Yields:
        Nothing: the block runs under the budget.
    """
    token = _WAITED_SECONDS.set(seconds)
    try:
        yield
    finally:
        _WAITED_SECONDS.reset(token)


def waited_seconds() -> float | None:
    """The table budget the reading under way was given; None for an indexing."""
    return _WAITED_SECONDS.get()


def table_deadline() -> float | None:
    """The instant (monotonic clock) past which a reading starting now reads pages plain."""
    seconds = _WAITED_SECONDS.get()
    return None if seconds is None else time.monotonic() + seconds


def within(deadline: float | None) -> bool:
    """Whether a page may still be looked at for tables."""
    return deadline is None or time.monotonic() < deadline


def log_cut(pages: int, read_plain: int) -> None:
    """Say, in counts only, that a waited reading read pages plain past its budget."""
    if read_plain:
        logger.info("pdf_table_reading_cut", pages=pages, read_plain=read_plain)


def page_text(page: Any, plain: str | None = None, *, tables: bool = True) -> str:
    """Return a PDF page's text, its plausible ruled tables written as Markdown rows.

    Args:
        page: A PyMuPDF page.
        plain: ``page.get_text()`` when the caller has already read it (not read twice).
        tables: False reads the page plain, never asking the table finder (a waited
            reading past its budget).

    Returns:
        The page's text with each kept table in place, or exactly the plain reading when
        the page holds no plausible table, a word would be lost, or the table reading
        fails (a library failure on one page never fails a document that read before).
        Either way, as the database can hold it (``text_decoding.storable_text``).
    """
    plain = storable_text(str(page.get_text()) if plain is None else plain)
    if not tables:
        return plain
    try:
        composed = _with_tables(page)
    except Exception as error:  # the library's analysis of an arbitrary page; the plain stays
        logger.warning("pdf_table_reading_failed", error_type=type(error).__name__)
        return plain
    if composed is None:
        return plain
    composed = storable_text(composed)
    if _WORD.findall(plain) and Counter(_WORD.findall(plain)) - Counter(_WORD.findall(composed)):
        return plain
    return composed


def _with_tables(page: Any) -> str | None:
    """The page composed with its plausible tables, or None when it holds none.

    PyMuPDF keeps the finder's state per call context (``ContextVar`` lists, the text page
    on each ``Table``): readings running in worker threads at once do not share it.
    """
    if _rule_items(page) < PDF_TABLE_MIN_DRAWING_ITEMS:
        return None
    import pymupdf

    # The finder prints a layout recommendation on its first use in a process.
    pymupdf.no_recommend_layout()
    tables = [table for table in page.find_tables().tables if _plausible(table)]
    if not tables:
        return None
    return _compose(page, tables, pymupdf.TEXTFLAGS_TEXT)


def _rule_items(page: Any) -> int:
    """How many lines and rectangles the page draws."""
    return sum(
        1
        for drawing in page.get_cdrawings()
        for item in drawing.get("items", ())
        if item and item[0] in _RULE_ITEMS
    )


def _plausible(table: Any) -> bool:
    """Whether the grid found is a table: rows relating filled cells, and few blank ones.

    The slots a merged cell covers come back as None: they are no cells, so no blanks
    either (ADR-400 amendment 2026-12-25).
    """
    rows = [
        [bool(str(cell).strip()) for cell in row if cell is not None] for row in table.extract()
    ]
    relating = sum(1 for row in rows if sum(row) >= PDF_TABLE_MIN_COLUMNS)
    if relating < PDF_TABLE_MIN_ROWS:
        return False
    return sum(map(sum, rows)) / sum(map(len, rows)) >= PDF_TABLE_MIN_FILLED_SHARE


def _inside(block: _Box, frame: tuple[float, ...]) -> bool:
    x0, y0, x1, y1 = block
    return (
        x0 >= frame[0] - _FRAME_TOLERANCE
        and y0 >= frame[1] - _FRAME_TOLERANCE
        and x1 <= frame[2] + _FRAME_TOLERANCE
        and y1 <= frame[3] + _FRAME_TOLERANCE
    )


def _compose(page: Any, tables: list[Any], flags: int) -> str:
    """The page's text blocks in the plain reading's order, each table's replaced by its rows.

    The order is the content stream's, the one ``page.get_text()`` reads: sorting the
    blocks by position would interleave the paragraphs of two columns. A block lying in a
    table's frame is HELD by it; the table's rows are made of the held blocks' words and
    take the place of its first held block.

    Args:
        page: A PyMuPDF page.
        tables: Its plausible tables.
        flags: The extraction flags of ``page.get_text()``, so both readings see the same words.

    Returns:
        The composed text.
    """
    textpage = page.get_textpage(flags=flags)
    blocks = [block for block in page.get_text("blocks", textpage=textpage) if block[6] == 0]
    held: dict[int, int] = {}
    for x0, y0, x1, y1, _text, number, _kind in blocks:
        holder = next(
            (index for index, table in enumerate(tables) if _inside((x0, y0, x1, y1), table.bbox)),
            None,
        )
        if holder is not None:
            held[number] = holder
    words: dict[int, list[_Placed]] = {}
    for x0, y0, x1, y1, word, number, *_position in page.get_text("words", textpage=textpage):
        if number in held:
            words.setdefault(held[number], []).append(((x0 + x1) / 2, (y0 + y1) / 2, word))
    parts: list[str] = []
    written: set[int] = set()
    for *_box, text, number, _kind in blocks:
        holder = held.get(number)
        if holder is None:
            parts.append(text if text.endswith("\n") else text + "\n")
        elif holder not in written:
            written.add(holder)
            parts.append(_markdown(_rows(tables[holder], words.get(holder, []))))
    return "".join(parts)


def _rows(table: Any, words: list[_Placed]) -> list[list[str]]:
    """The table's cells, each holding the words whose centre it contains, in reading order.

    A word centred in no cell is left out: the caller's word check then keeps the plain
    reading.
    """
    boxes: list[list[_Box | None]] = [list(row.cells) for row in table.rows]
    cells: list[list[list[str]]] = [[[] for _box in row] for row in boxes]
    for x, y, word in words:
        place = next(
            (
                (row_index, column_index)
                for row_index, row in enumerate(boxes)
                for column_index, box in enumerate(row)
                if box is not None and box[0] <= x <= box[2] and box[1] <= y <= box[3]
            ),
            None,
        )
        if place is not None:
            cells[place[0]][place[1]].append(word)
    return [[" ".join(cell) for cell in row] for row in cells]


def _markdown(rows: list[list[str]]) -> str:
    """Markdown rows, the first one a header; a ``|`` inside a cell is escaped.

    A row holding no word (the cells above cover it) is not written.
    """
    width = max(len(row) for row in rows)
    lines: list[str] = []
    for index, row in enumerate(row for row in rows if any(row)):
        cells = [cell.replace("|", "\\|") for cell in row] + [""] * (width - len(row))
        lines.append("| " + " | ".join(cells) + " |")
        if index == 0:
            lines.append("|" + " --- |" * width)
    return "\n".join(lines) + "\n"
