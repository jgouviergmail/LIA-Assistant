"""A synthetic PDF holding one ruled table, for the readers of a PDF page.

Three test modules drew the same 3 × 3 table by hand (the reading door, an upload's
reading, the re-read tool): one builder, so that what « a ruled table » means in a test
is one thing. Fictional rows; nothing of an account.
"""

from __future__ import annotations

from typing import Any

#: The table's rows, the first being its header.
ROWS: tuple[tuple[str, str, str], ...] = (
    ("Item", "Qty", "Price"),
    ("Widget", "4", "12.50"),
    ("Gadget", "2", "8.00"),
)
#: One of its rows as a reader that keeps tables writes it.
WIDGET_ROW = "| Widget | 4 | 12.50 |"
#: The sentence under the table.
CLOSING = "Prices include delivery."


def draw_ruled_table(page: Any) -> None:
    """Draw the 3 × 3 table, its four rules each way, on a PyMuPDF page.

    Args:
        page: The page to draw on.
    """
    for index in range(4):
        page.draw_line((72, 80 + index * 20), (402, 80 + index * 20))
        page.draw_line((72 + index * 110, 80), (72 + index * 110, 140))
    for row, cells in enumerate(ROWS):
        for column, cell in enumerate(cells):
            page.insert_text((76 + column * 110, 94 + row * 20), cell, fontsize=10)


def ruled_table_pdf() -> bytes:
    """A one-page PDF: the ruled table and a sentence under it, a text layer and no picture.

    Returns:
        The PDF's bytes.
    """
    import pymupdf

    doc = pymupdf.open()
    page = doc.new_page()
    draw_ruled_table(page)
    page.insert_text((72, 170), CLOSING, fontsize=10)
    data = bytes(doc.tobytes())
    doc.close()
    return data
