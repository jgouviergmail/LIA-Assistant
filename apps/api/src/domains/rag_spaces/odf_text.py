"""OpenDocument text readers: one recursive walk shared by ODT, ODS and ODP.

The three formats store their text the same way — ``<text:p>`` paragraphs
holding nested ``<text:span>`` runs — and differ only in where the paragraphs
sit (the body, the cells of a table, the frames of a page). Kept together and
apart from the pipeline, like ``docx_text``: ``processing`` re-exports each
reader under its name, so ``extract_text`` dispatches to them unchanged.
"""

from __future__ import annotations

from pathlib import Path


def _odf_extract_text(node: object) -> str:
    """Recursively extract text from an ODF node tree.

    Handles nested ``<text:span>`` elements within ``<text:p>`` paragraphs.
    Text nodes (nodeType == 3) carry data; element nodes (nodeType == 1)
    contain children that must be traversed.
    """
    if getattr(node, "nodeType", None) == 3:  # Text node
        return getattr(node, "data", "")
    parts: list[str] = []
    for child in getattr(node, "childNodes", []):
        parts.append(_odf_extract_text(child))
    return "".join(parts)


def extract_text_odt(file_path: Path) -> str:
    """Extract text from ODT (OpenDocument Text)."""
    from odf import text as odf_text  # type: ignore[import-untyped]
    from odf.opendocument import load  # type: ignore[import-untyped]

    doc = load(str(file_path))
    text_parts: list[str] = []
    for paragraph in doc.getElementsByType(odf_text.P):
        content = _odf_extract_text(paragraph)
        if content.strip():
            text_parts.append(content)
    return "\n".join(text_parts)


def extract_text_ods(file_path: Path) -> str:
    """Extract text from ODS (OpenDocument Spreadsheet)."""
    from odf.opendocument import load
    from odf.table import Table, TableCell, TableRow  # type: ignore[import-untyped]
    from odf.text import P  # type: ignore[import-untyped]

    doc = load(str(file_path))
    text_parts: list[str] = []
    for table in doc.getElementsByType(Table):
        table_name = table.getAttribute("name") or "Sheet"
        rows: list[str] = []
        for row in table.getElementsByType(TableRow):
            cells: list[str] = []
            for cell in row.getElementsByType(TableCell):
                cell_texts = []
                for p in cell.getElementsByType(P):
                    cell_texts.append(_odf_extract_text(p))
                cells.append(" ".join(cell_texts))
            if any(c.strip() for c in cells):
                rows.append("\t".join(cells))
        if rows:
            text_parts.append(f"[{table_name}]\n" + "\n".join(rows))
    return "\n\n".join(text_parts)


def extract_text_odp(file_path: Path) -> str:
    """Extract text from ODP (OpenDocument Presentation)."""
    from odf.draw import Frame, Page  # type: ignore[import-untyped]
    from odf.opendocument import load
    from odf.text import P

    doc = load(str(file_path))
    text_parts: list[str] = []
    for page in doc.getElementsByType(Page):
        for frame in page.getElementsByType(Frame):
            for p in frame.getElementsByType(P):
                content = _odf_extract_text(p)
                if content.strip():
                    text_parts.append(content)
    return "\n".join(text_parts)
