"""Plain text and Markdown byte boundaries for the writing workspace."""

import codecs
from pathlib import PurePosixPath
from uuid import UUID

from pydantic import ValidationError

from src.core.constants import WRITING_MAX_TITLE_CHARS
from src.domains.writing.errors import refuse
from src.domains.writing.schemas import CreateDocument, DocumentFormat


def file_name(value: str) -> str:
    """Resolve a filename independently of the host filesystem and drop controls."""
    name = PurePosixPath(value.replace("\\", "/")).name
    return "".join(c for c in name if c.isprintable()).strip()


def _encoding(data: bytes) -> tuple[bytes, str]:
    if data.startswith(codecs.BOM_UTF8):
        return codecs.BOM_UTF8, "utf-8"
    if data.startswith(codecs.BOM_UTF16_LE):
        return codecs.BOM_UTF16_LE, "utf-16-le"
    if data.startswith(codecs.BOM_UTF16_BE):
        return codecs.BOM_UTF16_BE, "utf-16-be"
    return b"", "utf-8"


def _read(data: bytes) -> str:
    bom, encoding = _encoding(data)
    try:
        text = data[len(bom) :].decode(encoding)
    except UnicodeDecodeError:
        refuse("writing_invalid_encoding", 415)
    if "\0" in text:
        refuse("writing_invalid_encoding", 415)
    return text


def _newlines(text: str) -> str:
    return text.replace("\r\n", "\n").replace("\r", "\n")


def editorial_text(raw: bytes) -> str:
    """Normalize line endings for selection offsets in browser textareas."""
    return _newlines(_read(raw))


def import_text(command_id: UUID, filename: str, raw: bytes) -> CreateDocument:
    """Recognize a supported extension and strictly decode the source."""
    title, _, extension = file_name(filename).rpartition(".")
    format: DocumentFormat
    match extension.lower():
        case "txt":
            format = "txt"
        case "md" | "markdown":
            format = "md"
        case _:
            refuse("writing_unsupported_format", 415)
    try:
        return CreateDocument(
            command_id=command_id,
            title=title[:WRITING_MAX_TITLE_CHARS],
            format=format,
            text=editorial_text(raw),
        )
    except ValidationError:
        refuse("writing_invalid_file", 422)


def plain_export(text: str, original: bytes | None) -> bytes:
    """Render edited text in the source encoding, or reproduce unchanged bytes."""
    if original is None:
        return text.encode("utf-8")
    old_text = _read(original)
    if text == _newlines(old_text):
        return original
    bom, encoding = _encoding(original)
    if "\r\n" in old_text:
        text = _newlines(text).replace("\n", "\r\n")
    elif "\r" in old_text:
        text = _newlines(text).replace("\n", "\r")
    return bom + text.encode(encoding)
