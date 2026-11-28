"""Read volunteered files without creating a chat attachment, index or permanent document."""

import asyncio
from pathlib import Path, PureWindowsPath
from tempfile import TemporaryDirectory

import structlog
from fastapi import UploadFile

from src.core.config import settings
from src.core.constants import (
    TRAINING_DOCUMENT_MAX_BYTES,
    TRAINING_DOCUMENT_MAX_CHARS,
    TRAINING_DOCUMENT_NAME_MAX_CHARS,
)
from src.core.exceptions import BaseAPIException
from src.domains.attachments.document_formats import detect_document_type
from src.domains.rag_spaces.extraction import extract_text
from src.domains.rag_spaces.inflation import InflatesTooFar
from src.domains.training.document_schemas import TrainingDocument
from src.domains.training.errors import refuse
from src.infrastructure.async_utils import finish_owned_task

logger = structlog.get_logger(__name__)


def _extract(name: str, data: bytes) -> TrainingDocument:
    """Run native detection and extraction off-loop; remove the temporary file on every exit."""
    mime = detect_document_type(name, data)
    allowed = {item.strip() for item in settings.attachments_allowed_doc_types.split(",")}
    if mime is None or mime not in allowed:
        refuse("training_document_unsupported", 422)
    try:
        with TemporaryDirectory(prefix="lia-training-") as folder:
            path = Path(folder) / "input"
            path.write_bytes(data)
            text = extract_text(
                path, mime, max_inflated_mb=settings.attachments_max_inflated_mb
            ).strip()
    except InflatesTooFar:
        refuse("training_document_too_large", 413)
    except BaseAPIException:
        raise
    except Exception as error:
        logger.warning("training_document_read_failed", error_type=type(error).__name__)
        refuse("training_document_unreadable", 422)
    if not text:
        refuse("training_document_empty", 422)
    if len(text) > TRAINING_DOCUMENT_MAX_CHARS:
        refuse("training_document_too_long", 422)
    return TrainingDocument(name=name, text=text)


async def read_document(upload: UploadFile) -> TrainingDocument:
    """Return a complete preview, retaining no file or server-side record.

    Args:
        upload: Request-owned multipart file, closed even when refused or cancelled.

    Returns:
        Filename and extracted text to adopt explicitly into a private preparation.

    Raises:
        BaseAPIException: The file is too large, unreadable, unsupported or has no text.
    """
    try:
        name = PureWindowsPath(upload.filename or "").name.strip()
        if not name or len(name) > TRAINING_DOCUMENT_NAME_MAX_CHARS:
            refuse("training_document_unsupported", 422)
        data = await upload.read(TRAINING_DOCUMENT_MAX_BYTES + 1)
        if len(data) > TRAINING_DOCUMENT_MAX_BYTES:
            refuse("training_document_too_large", 413)
        return await finish_owned_task(asyncio.create_task(asyncio.to_thread(_extract, name, data)))
    finally:
        await finish_owned_task(asyncio.create_task(upload.close()))
