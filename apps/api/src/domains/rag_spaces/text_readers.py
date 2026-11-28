"""Text-backed RAG readers share decoding and preserve the existing format contracts."""

from pathlib import Path

from src.core.html_markdown import html_to_markdown
from src.core.text_decoding import decode_text


def _read_text(file_path: Path) -> str:
    """A text file's content: its own letters, its line ends as ``\\n``.

    A text file names no encoding, so its letters are read from its bytes
    (``core.text_decoding``); a Windows or an old Mac line end is one line end,
    as text mode always gave the readers below.

    Args:
        file_path: The stored file.

    Returns:
        The text, no carriage return left in it.
    """
    return decode_text(file_path.read_bytes()).replace("\r\n", "\n").replace("\r", "\n")


def extract_text_plain(file_path: Path) -> str:
    """Extract text from plain text or markdown files."""
    return _read_text(file_path)


def extract_text_csv(file_path: Path) -> str:
    """Extract text from CSV file as tab-separated rows."""
    import csv
    import io

    text_parts: list[str] = []
    # `newline=""`: a line break inside a quoted cell is the csv module's to read.
    rows = csv.reader(io.StringIO(decode_text(file_path.read_bytes()), newline=""))
    for row in rows:
        if any(cell.strip() for cell in row):
            text_parts.append("\t".join(row))
    return "\n".join(text_parts)


def extract_text_rtf(file_path: Path) -> str:
    """Extract text from RTF using striprtf."""
    from striprtf.striprtf import rtf_to_text

    return str(rtf_to_text(_read_text(file_path)))


def extract_text_html(file_path: Path) -> str:
    """Extract readable text from an HTML file."""
    return html_to_markdown(_read_text(file_path))


def extract_text_json(file_path: Path) -> str:
    """Extract JSON content as pretty-printed text."""
    import json

    raw = _read_text(file_path)
    try:
        data = json.loads(raw)
        return json.dumps(data, indent=2, ensure_ascii=False)
    except json.JSONDecodeError:
        return raw


def extract_text_xml(file_path: Path) -> str:
    """Extract XML content as formatted text using defusedxml (XXE-safe)."""
    import xml.etree.ElementTree as ET

    import defusedxml.ElementTree as DefusedET

    try:
        tree = DefusedET.parse(str(file_path))
        root = tree.getroot()
        ET.indent(root)
        return ET.tostring(root, encoding="unicode")
    except ET.ParseError:
        return _read_text(file_path)
