"""A PDF page read with its tables (ADR-400 amendment 2026-12-21).

``page.get_text()`` returns a ruled table one cell per line: the rows a reader sees are
gone, and a question about a line of an invoice meets scattered words. A page whose
drawings can hold a table is read through PyMuPDF's table finder; a plausible table is
written as Markdown rows where it stands; and if a single word of the plain reading
would be lost, the plain reading wins. The PDFs are built here, nothing is versioned.
"""

from __future__ import annotations

import re
import subprocess
import sys
import textwrap
from collections import Counter
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pymupdf
import pytest
from structlog.testing import capture_logs

from src.domains.document_ocr import page_tables
from src.domains.document_ocr.page_tables import page_text, waited_reading, waited_seconds
from src.domains.document_ocr.pages import pdf_pages

pytestmark = pytest.mark.unit

Draw = Callable[[Any], None]


def _page(draw: Draw) -> Iterator[Any]:
    """A one-page PDF drawn by ``draw``, reopened from bytes as a reader sees it."""
    built = pymupdf.open()
    draw(built.new_page())
    data = built.tobytes()
    built.close()
    with pymupdf.open(stream=data, filetype="pdf") as doc:
        yield doc[0]


def _ruled(
    page: Any,
    top: float,
    rows: list[list[str]],
    width: float = 110,
    fonts: dict[tuple[int, int], str] | None = None,
) -> None:
    """A table drawn with lines, each cell's text in Helvetica unless ``fonts`` names another."""
    left, height = 72.0, 20.0
    columns = len(rows[0])
    for index in range(len(rows) + 1):
        page.draw_line((left, top + index * height), (left + columns * width, top + index * height))
    for index in range(columns + 1):
        page.draw_line(
            (left + index * width, top), (left + index * width, top + len(rows) * height)
        )
    for row_index, row in enumerate(rows):
        for column_index, cell in enumerate(row):
            page.insert_text(
                (left + column_index * width + 4, top + row_index * height + 14),
                cell,
                fontsize=10,
                fontname=(fonts or {}).get((row_index, column_index), "helv"),
            )


def _invoice(page: Any) -> None:
    page.insert_text((72, 60), "Quarterly invoice summary", fontsize=12)
    _ruled(
        page,
        80,
        [["Item", "Qty", "Price"], ["Widget", "4", "12.50"], ["Gadget", "2", "8.00"],
         ["Total", "6", "66.00"]],  # fmt: skip
    )
    page.insert_text((72, 190), "Thank you for your business.", fontsize=10)


def _long_invoice(page: Any) -> None:
    rows = [["Line", "Article", "Amount", "Tax"]] + [
        [str(index), f"Part {index}", f"{index * 3}.00", "20%"] for index in range(1, 13)
    ]
    _ruled(page, 60, rows, width=100)


def _borderless(page: Any) -> None:
    for row_index, row in enumerate([["Name", "Role"], ["Ana", "Chair"], ["Bo", "Clerk"]]):
        for column_index, cell in enumerate(row):
            page.insert_text((72 + column_index * 150, 80 + row_index * 18), cell, fontsize=10)


def _framed_paragraph(page: Any) -> None:
    """Four lines around a paragraph: the finder sees one cell, which is no table."""
    for start, end in [((70, 70), (400, 70)), ((70, 130), (400, 130)), ((70, 70), (70, 130)),
                       ((400, 70), (400, 130))]:  # fmt: skip
        page.draw_line(start, end)
    page.insert_text((80, 90), "A note in a frame, written as one paragraph.", fontsize=10)
    page.insert_text((80, 110), "It holds no rows and no columns at all.", fontsize=10)


def _sparse_grid(page: Any) -> None:
    """A ruled grid left almost empty (a form to fill): too few cells hold anything."""
    _ruled(page, 80, [["Date", "Name", "Remarks"], ["12/03", "Ana", ""]] + [["", "", ""]] * 4)
    page.insert_text((72, 220), "Please write one line per visit.", fontsize=10)


def _spanned(page: Any, top: float, widths: list[float], rows: list[list[tuple[str, int]]]) -> None:
    """A ruled table whose cells may span columns: each is its text and how many it spans."""
    left, height = 72.0, 20.0
    edges = [left + sum(widths[:index]) for index in range(len(widths) + 1)]
    for index in range(len(rows) + 1):
        page.draw_line((left, top + index * height), (edges[-1], top + index * height))
    for index, row in enumerate(rows):
        column, y = 0, top + index * height
        page.draw_line((left, y), (left, y + height))
        for text, span in row:
            page.insert_text((edges[column] + 3, y + 13), text, fontsize=8)
            column += span
            page.draw_line((edges[column], y), (edges[column], y + height))


def _delivery(page: Any) -> None:
    """Under each item, three remarks across the row: most slots are covered by a merged cell."""
    rows = [[(name, 1) for name in ("Item", "Qty", "Unit", "Net", "Tax", "Total", "Ok")]]
    for item, *figures in [
        ("Widget", "4", "3.10", "12.40", "2.48", "14.88"),
        ("Gadget", "2", "4.00", "8.00", "1.60", "9.60"),
    ]:
        rows.append([(cell, 1) for cell in (item, *figures, "")])
        for remark in ("Opened on arrival.", "Kept apart until paid.", "A day late."):
            rows.append([(f"{item}: {remark}", 6), ("", 1)])
    _spanned(page, 80, [120, 45, 45, 45, 45, 45, 30], rows)


def _two_storeys(page: Any) -> None:
    """Each row is drawn on two storeys that its last column alone divides, both left blank."""
    left, right, height = 72.0, 432.0, 20.0
    rows = [("Item", "Qty", "Price", "Ok"), ("Widget", "4", "12.50", ""), ("Gadget", "2", "8", "")]
    bottom = 80 + 2 * height * len(rows)
    for index in range(5):
        page.draw_line((left + index * 90, 80), (left + index * 90, bottom))
    for index, row in enumerate(rows):
        top = 80 + 2 * height * index
        page.draw_line((left, top), (right, top))
        page.draw_line((left + 270, top + height), (right, top + height))
        for column, cell in enumerate(row):
            page.insert_text((left + column * 90 + 4, top + 14), cell, fontsize=10)
    page.draw_line((left, bottom), (right, bottom))


def _framed_page(page: Any) -> None:
    """Prose laid out in frames, one beside a small box: a single row relates two cells."""
    prose = "Written at length, "
    rows = [
        [("A framed notice", 2)],
        [(prose + "beside a small box.", 1), ("Page 1", 1)],
        [(prose + "across the whole frame.", 2)],
        [(prose + "and closed by a last line.", 2)],
    ]
    _spanned(page, 80, [240, 60], rows)


def _two_columns(page: Any) -> None:
    page.draw_line((300, 60), (300, 300))
    page.draw_line((70, 60), (530, 60))
    for line in range(6):
        page.insert_text((72, 80 + line * 16), f"Left column sentence {line}.", fontsize=10)
        page.insert_text((310, 80 + line * 16), f"Right column sentence {line}.", fontsize=10)


def _form(page: Any) -> None:
    for line, label in enumerate(["Name", "Address", "City", "Signature"]):
        page.insert_text((72, 90 + line * 30), f"{label}:", fontsize=10)
        page.draw_line((150, 92 + line * 30), (450, 92 + line * 30))


def _words(text: str) -> Counter[str]:
    return Counter(re.findall(r"\w+", text))


@pytest.fixture
def invoice() -> Iterator[Any]:
    yield from _page(_invoice)


def test_a_ruled_table_reads_as_markdown_rows(invoice: Any) -> None:
    text = page_text(invoice)

    assert "| Item | Qty | Price |\n| --- | --- | --- |\n| Widget | 4 | 12.50 |" in text
    assert "| Total | 6 | 66.00 |" in text
    title, table, thanks = (
        text.index("Quarterly invoice summary"),
        text.index("| Item |"),
        text.index("Thank you for your business."),
    )
    assert title < table < thanks


def test_a_thirteen_row_invoice_keeps_every_row() -> None:
    for page in _page(_long_invoice):
        text = page_text(page)
        assert all(
            f"| {index} | Part {index} | {index * 3}.00 | 20% |" in text for index in range(1, 13)
        )


@pytest.mark.parametrize(
    "draw",
    [_borderless, _framed_paragraph, _framed_page, _sparse_grid, _two_columns, _form],
    ids=[
        "borderless-table",
        "framed-paragraph",
        "framed-page",
        "sparse-grid",
        "two-columns",
        "form",
    ],
)
def test_a_page_without_a_plausible_ruled_table_reads_as_before(draw: Draw) -> None:
    """A table drawn with no line is not found (a stated limit); nothing else is invented."""
    for page in _page(draw):
        assert page_text(page) == page.get_text()


def test_a_merged_cell_is_one_cell() -> None:
    """The slots it covers are no blanks: they made of such a table a form left to fill in."""
    for page in _page(_delivery):
        text = page_text(page)
        assert "| Widget | 4 | 3.10 | 12.40 | 2.48 | 14.88 |  |" in text
        assert "| Gadget: Kept apart until paid. |  |  |  |  |  |  |" in text


def test_a_row_the_cells_above_cover_is_not_written() -> None:
    for page in _page(_two_storeys):
        rows = [line for line in page_text(page).splitlines() if line.startswith("|")]
        assert rows == [
            "| Item | Qty | Price | Ok |",
            "| --- | --- | --- | --- |",
            "| Widget | 4 | 12.50 |  |",
            "| Gadget | 2 | 8 |  |",
        ]


def _columns_over_a_table(page: Any) -> None:
    """Two columns, the left one written first as a typesetter does, then a ruled table."""
    for left, top, words in [(72, 80, "left first"), (72, 180, "left second"),
                             (320, 90, "right first"), (320, 190, "right second")]:  # fmt: skip
        for line in range(4):
            page.insert_text((left, top + line * 14), f"Prose {words} line {line}.", fontsize=10)
    _ruled(page, 320, [["Item", "Qty", "Price"], ["Widget", "4", "12.50"], ["Gadget", "2", "8.00"]])


def _prose(text: str) -> list[str]:
    return [line for line in text.splitlines() if line.startswith("Prose ")]


def test_the_rest_of_the_page_keeps_the_plain_reading_order() -> None:
    """A column is not interleaved with its neighbour because a table was found below."""
    for page in _page(_columns_over_a_table):
        read = page_text(page)
        assert "| Widget | 4 | 12.50 |" in read
        assert _prose(read) == _prose(page.get_text())


def _straddling(page: Any) -> None:
    """A word written across a cell border, as a long word overflowing its cell is."""
    _ruled(page, 80, [["Item", "Qty", "Price"], ["Widget", "4", "12.50"], ["Gadget", "2", "8.00"]])
    page.insert_text((152, 134), "Overflowingword", fontsize=10)


def test_a_word_overflowing_its_cell_stays_whole() -> None:
    """A word belongs to the cell holding its centre: never cut at a border."""
    for page in _page(_straddling):
        rows = [line for line in page_text(page).splitlines() if line.startswith("| ")]
        assert "| Item | Qty | Price |" in rows
        assert sum("Overflowingword" in row for row in rows) == 1


def _flush_left(page: Any) -> None:
    """A cell's word set flush against the frame, its first glyph a hair outside the line."""
    _ruled(page, 80, [["Item", "Qty", "Price"], ["", "4", "12.50"], ["Gadget", "2", "8.00"]])
    page.insert_text((71.6, 114), "Widget", fontsize=10)


def test_a_word_touching_the_frame_stays_in_its_cell() -> None:
    for page in _page(_flush_left):
        assert "| Widget | 4 | 12.50 |" in page_text(page)


@pytest.mark.parametrize("font", ["heit", "hebo"], ids=["italic", "bold"])
def test_a_styled_cell_reads_as_its_words(font: str) -> None:
    """No emphasis mark is written: ``_Widget_`` would be another word than ``Widget``."""
    rows = [["Item", "Qty", "Price"], ["Widget", "4", "12.50"], ["Gadget", "2", "8.00"]]
    for page in _page(lambda page: _ruled(page, 80, rows, fonts={(1, 0): font})):
        text = page_text(page)
        assert "| Widget | 4 | 12.50 |" in text
        assert "_" not in text and "*" not in text


def test_an_empty_header_cell_is_not_named() -> None:
    """A blank corner stays blank: no ``Col1`` invented into the indexed words."""
    rows = [["", "Qty", "Price"], ["Widget", "4", "12.50"], ["Gadget", "2", "8.00"]]
    for page in _page(lambda page: _ruled(page, 80, rows)):
        text = page_text(page)
        assert "|  | Qty | Price |" in text and "| Gadget | 2 | 8.00 |" in text
        assert "Col" not in text


def test_a_pipe_in_a_cell_does_not_open_a_column() -> None:
    rows = [["Item", "Qty", "Price"], ["A|B", "4", "12.50"], ["Gadget", "2", "8.00"]]
    for page in _page(lambda page: _ruled(page, 80, rows)):
        assert "| A\\|B | 4 | 12.50 |" in page_text(page)


class _PlainHoldsMore:
    """A page whose plain reading holds a word its block and word readings do not.

    The two readings come from the same library and agree on every PDF measured; this
    stands for the day they do not: the table reading must then give way.
    """

    def __init__(self, page: Any) -> None:
        self._page = page

    def __getattr__(self, name: str) -> Any:
        return getattr(self._page, name)

    def get_text(self, *args: Any, **kwargs: Any) -> Any:
        read = self._page.get_text(*args, **kwargs)
        return read + "Phantom\n" if not args and not kwargs else read


def test_a_word_the_table_reading_lacks_keeps_the_plain_reading(invoice: Any) -> None:
    page = _PlainHoldsMore(invoice)
    assert page_text(page) == page.get_text()


@pytest.mark.parametrize(
    "draw",
    [
        _invoice,
        _long_invoice,
        _borderless,
        _framed_paragraph,
        _framed_page,
        _sparse_grid,
        _two_columns,
        _form,
        _straddling,
        _delivery,
        _two_storeys,
    ],
)
def test_no_word_is_ever_lost(draw: Draw) -> None:
    for page in _page(draw):
        assert not _words(page.get_text()) - _words(page_text(page))


def test_nothing_is_printed() -> None:
    """PyMuPDF prints a layout recommendation at a PROCESS's first table search: run a fresh one."""
    code = textwrap.dedent("""
        import pymupdf
        from src.domains.document_ocr.page_tables import page_text

        doc = pymupdf.open()
        page = doc.new_page()
        for index in range(4):
            page.draw_line((72, 80 + index * 20), (402, 80 + index * 20))
        for index in range(4):
            page.draw_line((72 + index * 110, 80), (72 + index * 110, 140))
        for row in range(3):
            for column in range(3):
                page.insert_text((76 + column * 110, 94 + row * 20), f"c{row}{column}")
        text = page_text(page)
        assert "| c00 | c01 | c02 |" in text, text
        """)
    result = subprocess.run(
        [sys.executable, "-c", code],
        capture_output=True,
        text=True,
        check=True,
        cwd=Path(__file__).resolve().parents[4],
    )
    assert result.stdout == ""


def test_a_text_page_skips_the_table_finder(monkeypatch: pytest.MonkeyPatch) -> None:
    """The finder costs ~100 ms even on a page of plain text: a page with no drawing never asks."""
    asked: list[bool] = []

    def record(self: Any, *args: Any, **kwargs: Any) -> Any:
        asked.append(True)
        raise AssertionError("the table finder ran on a page without drawings")

    monkeypatch.setattr(pymupdf.Page, "find_tables", record)
    for page in _page(lambda page: page.insert_text((72, 72), "Only words here.", fontsize=10)):
        assert page_text(page) == page.get_text()
    assert not asked


def test_a_failing_table_finder_reads_the_page_as_before(
    monkeypatch: pytest.MonkeyPatch, invoice: Any
) -> None:
    """A library failure on one page never fails a document that read before the tables."""

    def fail(self: Any, *args: Any, **kwargs: Any) -> Any:
        raise RuntimeError("table finder failure")

    monkeypatch.setattr(pymupdf.Page, "find_tables", fail)
    assert page_text(invoice) == invoice.get_text()


def test_the_plain_reading_a_caller_holds_is_the_one_returned(invoice: Any) -> None:
    """A caller that already read the plain layer hands it over: it is not read twice."""
    held = invoice.get_text()
    assert page_text(invoice, plain=held) == page_text(invoice)
    blank = _page(lambda page: page.insert_text((72, 72), "Only words here.", fontsize=10))
    for page in blank:
        assert page_text(page, plain="as the caller read it\n") == "as the caller read it\n"


def _invoices(count: int) -> bytes:
    """A PDF of ``count`` invoice pages, each with its ruled table."""
    built = pymupdf.open()
    for _ in range(count):
        _invoice(built.new_page())
    data = built.tobytes()
    built.close()
    return data


class TestAWaitedReadingBoundsItsTables:
    """Someone waits: tables are looked for within a budget, the rest is read plain."""

    def test_a_page_asked_plain_never_meets_the_finder(
        self, monkeypatch: pytest.MonkeyPatch, invoice: Any
    ) -> None:
        def refuse(self: Any, *args: Any, **kwargs: Any) -> Any:
            raise AssertionError("the table finder ran on a page asked plain")

        monkeypatch.setattr(pymupdf.Page, "find_tables", refuse)
        assert page_text(invoice, tables=False) == invoice.get_text()

    def test_a_spent_budget_reads_every_page_plain_and_keeps_every_word(self) -> None:
        data = _invoices(2)
        with waited_reading(0.0):
            pages = pdf_pages(data)
        assert all("| --- |" not in page.text for page in pages)
        assert _words(pages[0].text) == _words(pdf_pages(data)[0].text)

    def test_within_its_budget_a_waited_reading_reads_the_tables(self) -> None:
        with waited_reading(60.0):
            pages = pdf_pages(_invoices(1))
        assert "| Widget | 4 | 12.50 |" in pages[0].text

    def test_the_budget_runs_from_the_reading_and_cuts_between_pages(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Started at 0 with one second: the first page is read at 0.5, the second at 2."""
        clock = iter([0.0, 0.5, 2.0])
        monkeypatch.setattr(page_tables.time, "monotonic", lambda: next(clock))
        with waited_reading(1.0), capture_logs() as logs:
            first, second = pdf_pages(_invoices(2))
        assert "| Widget | 4 | 12.50 |" in first.text
        assert "| --- |" not in second.text
        cut = [entry for entry in logs if entry["event"] == "pdf_table_reading_cut"]
        assert [(entry["pages"], entry["read_plain"]) for entry in cut] == [(2, 1)]

    def test_an_indexing_reads_every_table_and_the_scope_ends_with_its_block(self) -> None:
        with waited_reading(0.0):
            assert waited_seconds() == 0.0
        assert waited_seconds() is None
        assert all("| --- |" in page.text for page in pdf_pages(_invoices(2)))
