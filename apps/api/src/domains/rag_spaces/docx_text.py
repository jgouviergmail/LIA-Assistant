"""Native Word text reader preserving body order, tables and merged-cell identity."""

from __future__ import annotations

from collections.abc import Iterable
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from docx.table import Table
    from docx.text.paragraph import Paragraph


def extract_text_docx(file_path: Path) -> str:
    """Extract paragraphs and nested table cells in document order using python-docx."""
    from docx import Document

    doc = Document(str(file_path))
    return _docx_blocks(doc.iter_inner_content())


def _docx_blocks(blocks: Iterable[Paragraph | Table]) -> str:
    """Read body or cell blocks once; merged cells retain their first reading position."""
    from docx.text.paragraph import Paragraph

    parts: list[str] = []
    for block in blocks:
        if isinstance(block, Paragraph):
            if block.text.strip():
                parts.append(block.text)
        else:
            parts.extend(_docx_rows(block))
    return "\n".join(parts)


def _docx_rows(table: Table) -> list[str]:
    """Keep row/column relationships, including tables nested inside a cell."""
    rows: list[str] = []
    seen: set[object] = set()
    for row in table.rows:
        cells: list[str] = []
        for cell in row.cells:
            identity = cell._tc
            if identity not in seen:
                seen.add(identity)
                cells.append(_docx_blocks(cell.iter_inner_content()))
        if any(cells):
            rows.append("\t".join(cells))
    return rows
