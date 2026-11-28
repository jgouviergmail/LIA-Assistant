"""The text of a document held as bytes, through the one extraction door.

A downloaded mail attachment is bytes; the readers read files (``extraction.extract_text``, the
door every reader of a document takes). The bytes are written to a temporary file the reader
opens, in a worker thread — disk and parsing never run on the event loop —, and the file is
removed whatever the reader does. The caller declares its inflation ceiling, as every caller of
the door does: the agents' reading of an attachment and the inbox analysis each name theirs.
"""

from __future__ import annotations

import asyncio
import tempfile
from pathlib import Path

from src.domains.rag_spaces.extraction import extract_text


def _write_temp(data: bytes) -> Path:
    handle = tempfile.NamedTemporaryFile(delete=False)
    with handle:
        handle.write(data)
    return Path(handle.name)


def _extract_from_temp(data: bytes, mime_type: str, max_inflated_mb: int) -> str:
    path = _write_temp(data)
    try:
        return extract_text(path, mime_type, max_inflated_mb=max_inflated_mb)
    finally:
        path.unlink(missing_ok=True)


async def extract_text_from_bytes(data: bytes, mime_type: str, *, max_inflated_mb: int) -> str:
    """The text of a document held in memory, read by its format's reader (worker thread).

    Args:
        data: The document's bytes.
        mime_type: What the bytes ARE (decided by the caller from them), the reader's key.
        max_inflated_mb: The most a zipped document may declare once inflated.

    Returns:
        The extracted text ("" for a document with no text layer, a scan).

    Raises:
        ValueError: No reader for the type.
        InflatesTooFar: A zipped document declares more than the ceiling.
        Exception: Whatever the format's reader raises on a corrupt document.
    """
    return await asyncio.to_thread(_extract_from_temp, data, mime_type, max_inflated_mb)


__all__ = ["extract_text_from_bytes"]
