"""The text of the first document a mail carries, read at reception: the text route alone.

What a bill asks is often written in the attached invoice alone (the bench's V40: the amount and
the day to pay by are in the PDF, the body says « please find attached »). The FIRST listed file
whose declared type or name is a document format's is fetched (``listed_as_document``) — one
download per mail at most, under ``MAIL_ANALYSIS_ATTACHMENT_MAX_BYTES``, never for a part the
listing already says is larger —, by its handle AND its name (a Gmail handle expires between two
reads, ADR-296). Its bytes decide what it is (``detect_document_type``: a signature, an archive's
members, a text that is text), and its text comes through the extraction door the chat and the
spaces use. No picture is read and no model is called: a scan stays a name.

The text is a bonus, never a condition: whatever refuses — the provider, the bytes, the reader —
costs the text, never the analysis, and a failure is logged by its facts (ADR-317: no name, no
word of the document). Whether to read it at all (the person's switch, the operator's) is the
caller's.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Final, Protocol

import structlog

from src.core.config import settings
from src.core.constants import (
    MAIL_ANALYSIS_ATTACHMENT_MAX_BYTES,
    MAIL_ANALYSIS_ATTACHMENT_TEXT_MAX_CHARS,
)
from src.domains.attachments.document_formats import detect_document_type, listed_as_document
from src.domains.connectors.clients.email_attachments import EmailAttachmentContent
from src.domains.mail_analysis.mail_block import AttachmentFacts, DocumentText
from src.domains.rag_spaces.bytes_text import extract_text_from_bytes
from src.domains.workbench.schemas.mail import MailAttachment

logger = structlog.get_logger(__name__)

#: The event a text that could not be read is logged under, with its reason.
_UNREAD_EVENT: Final = "mail_analysis_document_unread"


class AttachmentDownloader(Protocol):
    """What reading a document needs of a mailbox: its one attachment door."""

    async def download_attachment(
        self,
        message_id: str,
        *,
        attachment_id: str | None = None,
        filename: str | None = None,
        max_bytes: int | None = None,
    ) -> EmailAttachmentContent:
        """One attachment's bytes (``EmailClientProtocol.download_attachment``)."""
        ...


def attachment_facts(listed: Sequence[MailAttachment]) -> tuple[AttachmentFacts, ...]:
    """What a model is told of a mail's files: name, type and size as listed (0 when unsaid)."""
    return tuple(AttachmentFacts(item.filename, item.mime_type, item.size or 0) for item in listed)


def first_document(listed: Sequence[MailAttachment]) -> MailAttachment | None:
    """The first listed file worth fetching to read: a document's type or name, within the bound.

    Args:
        listed: The mail's files, as its listing names them (``workbench.mail_projection``).

    Returns:
        That file, or None when the mail carries none.
    """
    for item in listed:
        if item.size is not None and item.size > MAIL_ANALYSIS_ATTACHMENT_MAX_BYTES:
            continue
        if listed_as_document(item.filename, item.mime_type):
            return item
    return None


async def read_document(
    mailbox: AttachmentDownloader, message_id: str, listed: MailAttachment
) -> DocumentText | None:
    """The text of one listed document, bounded, under its own name — or None.

    Args:
        mailbox: The mailbox the mail is in.
        message_id: The mail's provider id.
        listed: The file (:func:`first_document`).

    Returns:
        Its text (at most ``MAIL_ANALYSIS_ATTACHMENT_TEXT_MAX_CHARS``), or None when it could not
        be fetched, its bytes are no document, or it holds no text (a scan).
    """
    try:
        content = await mailbox.download_attachment(
            message_id,
            attachment_id=listed.id,
            filename=listed.filename or None,
            max_bytes=MAIL_ANALYSIS_ATTACHMENT_MAX_BYTES,
        )
    except (
        Exception
    ) as exc:  # noqa: BLE001 — the text is a bonus: a refusal costs it, never the analysis
        logger.warning(_UNREAD_EVENT, reason="download", error_type=type(exc).__name__)
        return None
    # A listing that says no size refuses nothing before the download: the bytes are the net.
    if len(content.data) > MAIL_ANALYSIS_ATTACHMENT_MAX_BYTES:
        return None
    name = content.filename or listed.filename
    mime_type = detect_document_type(name, content.data)
    if mime_type is None:
        return None
    try:
        text = await extract_text_from_bytes(
            content.data, mime_type, max_inflated_mb=settings.attachments_max_inflated_mb
        )
    except Exception as exc:  # noqa: BLE001 — a corrupt document is a refusal, not a crash
        logger.warning(
            _UNREAD_EVENT, reason="extraction", mime_type=mime_type, error_type=type(exc).__name__
        )
        return None
    kept = text.strip()[:MAIL_ANALYSIS_ATTACHMENT_TEXT_MAX_CHARS]
    return DocumentText(name=name, text=kept) if kept else None


__all__ = [
    "AttachmentDownloader",
    "attachment_facts",
    "first_document",
    "read_document",
]
