"""One door to what a drive's spreadsheets and documents hold (ADR-369, lot 11).

Google keeps them behind two APIs of their own, on the drive's token; OneDrive's are files of the
drive itself (``onedrive_office``); a plain text file is bytes on either (``drive_text``). The
assistant's tools ask none of them which it is. What none of them opens — a PDF, a picture, a Word
file on Google Drive — is bytes its caller reads through the reading door
(:func:`opened_by_its_drive`, 2026-11-26).
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any, Final
from uuid import UUID

from src.domains.connectors.clients.drive_text import TextFileDocuments, is_text_file
from src.domains.connectors.clients.google_docs_client import GoogleDocsClient
from src.domains.connectors.clients.google_sheets_client import GoogleSheetsClient
from src.domains.connectors.clients.microsoft_onedrive_client import MicrosoftOneDriveClient
from src.domains.connectors.clients.onedrive_office import OneDriveDocuments, OneDriveSpreadsheets
from src.domains.connectors.clients.protocols import SpreadsheetsProtocol
from src.domains.connectors.session_scope import DetachedConnectorService

_GOOGLE_NATIVE_PREFIX: Final = "application/vnd.google-apps."
#: OneDrive's documents are its Word files (``onedrive_office``).
_ONEDRIVE_DOCUMENT_SUFFIX: Final = ".docx"


@asynccontextmanager
async def spreadsheets_of(drive: Any, user_id: UUID) -> AsyncIterator[SpreadsheetsProtocol]:
    """The spreadsheets of an open drive, closed on every path.

    Args:
        drive: The drive's open client.
        user_id: The account.

    Yields:
        What speaks the spreadsheets' vocabulary.
    """
    if isinstance(drive, MicrosoftOneDriveClient):
        yield OneDriveSpreadsheets(drive)
        return
    client = GoogleSheetsClient(user_id, drive.credentials, DetachedConnectorService())
    try:
        yield client
    finally:
        await client.close()


@asynccontextmanager
async def documents_of(drive: Any, user_id: UUID) -> AsyncIterator[TextFileDocuments]:
    """The documents of an open drive, closed on every path.

    Args:
        drive: The drive's open client.
        user_id: The account.

    Yields:
        What speaks the documents' vocabulary.
    """
    if isinstance(drive, MicrosoftOneDriveClient):
        yield TextFileDocuments(drive, OneDriveDocuments(drive))
        return
    client = GoogleDocsClient(user_id, drive.credentials, DetachedConnectorService())
    try:
        yield TextFileDocuments(drive, client)
    finally:
        await client.close()


def opened_by_its_drive(drive: Any, item: dict[str, Any]) -> bool:
    """Whether a drive's own readers open a file as words.

    A plain text on either drive, a Google-native file on Google Drive (its API answers or says
    why not), a Word file on OneDrive. Anything else is bytes the caller reads itself.

    Args:
        drive: The drive's open client.
        item: The file, as the drive described it (``mimeType``, ``name``).

    Returns:
        True when ``documents_of`` reads it.
    """
    mime_type = str(item.get("mimeType") or "")
    name = str(item.get("name") or "")
    if mime_type.startswith(_GOOGLE_NATIVE_PREFIX) or is_text_file(mime_type, name):
        return True
    if isinstance(drive, MicrosoftOneDriveClient):
        return name.casefold().endswith(_ONEDRIVE_DOCUMENT_SUFFIX)
    return False


__all__ = ["documents_of", "opened_by_its_drive", "spreadsheets_of"]
