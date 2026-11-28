"""Copy the frozen version to the account's explicit destination."""

import asyncio
import hashlib
import hmac
from dataclasses import dataclass
from io import BytesIO
from uuid import UUID

import structlog
from fastapi import UploadFile
from starlette.datastructures import Headers

from src.core.config import settings
from src.domains.connectors.active_client import ActiveClient, open_active_client
from src.domains.connectors.clients.files_management import FileNameTakenError
from src.domains.connectors.clients.google_drive_client import GoogleDriveClient
from src.domains.connectors.clients.microsoft_onedrive_client import MicrosoftOneDriveClient
from src.domains.feature_switches.guard import require_capability, require_capability_fresh
from src.domains.feature_switches.registry import PlatformCapability
from src.domains.rag_spaces.file_lifecycle import FileWriteReceipt, abandon_file
from src.domains.rag_spaces.processing import process_document
from src.domains.rag_spaces.service import RAGSpaceService
from src.domains.writing.errors import refuse
from src.domains.writing.exports import ExportTicket, WritingExports, WritingFile, render_file
from src.infrastructure.async_utils import write_through_cancellation
from src.infrastructure.database.session import get_db_context

logger = structlog.get_logger(__name__)


@dataclass
class _Dispatch:
    provider_called: bool = False


def drive_binding(owner: UUID, active: ActiveClient) -> str | None:
    """Bind a copy to the OAuth account shown before the user's confirmation."""
    if active.account_binding is None:
        return None
    identity = f"lia:writing:drive:{owner}:{active.connector_type.value}:{active.account_binding}"
    return hmac.new(settings.secret_key.encode(), identity.encode(), hashlib.sha256).hexdigest()


async def _knowledge(ticket: ExportTicket, file: WritingFile, space_id: UUID) -> None:
    await require_capability(PlatformCapability.RAG_SPACES)()
    intent = FileWriteReceipt()
    upload = UploadFile(
        filename=file.name,
        file=BytesIO(file.content),
        headers=Headers({"Content-Type": file.mime_type}),
    )
    try:
        async with get_db_context() as db:
            await require_capability_fresh(db, PlatformCapability.RAG_SPACES)
            copied = await RAGSpaceService(db).upload_document(
                space_id,
                ticket.owner,
                upload,
                commit=False,
                document_id=ticket.id,
                file_receipt=intent,
            )
            await WritingExports(db).settle(ticket, "saved", str(copied.id))
            stored, name, mime = copied.filename, copied.original_filename, copied.content_type
    except Exception, asyncio.CancelledError:
        if intent.ticket is not None:
            former = intent.ticket
            await write_through_cancellation(
                lambda: abandon_file(former), attempts=3, label="writing_export_file"
            )
        raise
    finally:
        await upload.close()
    await process_document(
        document_id=ticket.id,
        space_id=space_id,
        user_id=ticket.owner,
        filename=stored,
        original_filename=name,
        content_type=mime,
    )


async def _drive(ticket: ExportTicket, file: WritingFile, dispatch: _Dispatch) -> None:
    async with open_active_client("files", ticket.owner, fresh=True) as active:
        if not isinstance(active, ActiveClient):
            refuse("writing_drive_unavailable", 409)
        _require_drive_binding(ticket, active)
        remote_id = await _upload_to_drive(ticket, active.client, file, dispatch)
    async with get_db_context() as db:
        await WritingExports(db).settle(ticket, "saved", remote_id)


def _require_drive_binding(ticket: ExportTicket, active: ActiveClient) -> None:
    binding = drive_binding(ticket.owner, active)
    expected = ticket.command.drive_binding
    if binding is None or expected is None or not hmac.compare_digest(binding, expected):
        refuse("writing_drive_changed")


async def _upload_to_drive(
    ticket: ExportTicket, client: object, file: WritingFile, dispatch: _Dispatch
) -> str:
    folder = ticket.command.folder_id or "root"
    stem, _, suffix = file.name.rpartition(".")
    clean_stem = "".join(c for c in stem if c not in '\\/:*?"<>|#%').strip(" .") or "LIA"
    name = f"{clean_stem[:100]} - v{ticket.command.revision} - {ticket.id.hex}.{suffix}"
    if isinstance(client, MicrosoftOneDriveClient):
        if not file.content:
            refuse("writing_empty_drive_file", 422)
        dispatch.provider_called = True
        result = await client.upload_new_document(name, file.content, folder)
    elif isinstance(client, GoogleDriveClient):
        dispatch.provider_called = True
        result = await client.upload_file(name, file.content, file.mime_type, folder)
    else:
        refuse("writing_drive_unavailable", 409)
    remote_id = result.get("id")
    if not isinstance(remote_id, str) or not remote_id or len(remote_id) > 512:
        raise ValueError("The drive did not confirm a file identity")
    return remote_id


async def _close_unknown(ticket: ExportTicket) -> None:
    async with get_db_context() as db:
        await WritingExports(db).settle(ticket, "unknown")


async def run_export(ticket: ExportTicket) -> None:
    """Publish one destination attempt. An ambiguous delivery is never replayed."""
    dispatch = _Dispatch()
    try:
        await require_capability(PlatformCapability.WRITING)()
        file = await render_file(ticket.snapshot, ticket.original)
        if ticket.command.destination == "knowledge" and ticket.command.space_id is not None:
            await _knowledge(ticket, file, ticket.command.space_id)
        else:
            await _drive(ticket, file, dispatch)
    except asyncio.CancelledError:
        await write_through_cancellation(
            lambda: _close_unknown(ticket), attempts=3, label="writing_export"
        )
        raise
    except Exception as error:
        logger.warning(
            "writing_export_interrupted", export_id=str(ticket.id), error_type=type(error).__name__
        )
        async with get_db_context() as db:
            uncertain = dispatch.provider_called and not isinstance(error, FileNameTakenError)
            await WritingExports(db).settle(ticket, "unknown" if uncertain else "failed")
