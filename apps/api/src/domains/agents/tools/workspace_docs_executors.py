"""What a confirmed workspace write does (lot F phase write) — moved out of workspace_docs_tools.py.

The three executors a confirmed spreadsheet write, document append or text-file rewrite runs, and
the helpers only they read. Their own module since 2026-11-26: ``workspace_docs_tools.py`` stays
under its size cap while its reader gained windows (``text_window``), paid for by a cohesive move.
Each act verifies the preview's source against the active drive before accessing the file. A
spreadsheet's title is revalidated against its captured native tab identity before writing.
"""

from collections.abc import AsyncIterator, Mapping
from contextlib import asynccontextmanager
from typing import Any, Final
from uuid import UUID

import structlog

from src.core.field_names import FIELD_ERROR, FIELD_ERROR_CODE, FIELD_SUCCESS
from src.domains.agents.draft_source import (
    SOURCE_TARGET_FIELD,
    SourceTarget,
    SourceTargetChangedError,
    captured_source_provider,
    confirmed_source_target,
)
from src.domains.agents.tools.common import connector_not_activated_refusal
from src.domains.agents.tools.draft_source_preview import source_provider
from src.domains.agents.tools.workspace_docs_tools import REFUSAL_MESSAGES
from src.domains.connectors.clients.google_drive_client import GoogleDriveClient
from src.domains.connectors.clients.lifetime import owned_client
from src.domains.connectors.clients.microsoft_onedrive_client import MicrosoftOneDriveClient
from src.domains.connectors.clients.office_files import OfficeContentRefusedError, OfficeRefusal
from src.domains.connectors.clients.workspace_content import documents_of, spreadsheets_of
from src.domains.connectors.models import ConnectorType

logger = structlog.get_logger(__name__)

#: The drives a confirmed act writes to, one active at most.
_DRIVES: Final = {
    ConnectorType.GOOGLE_DRIVE: GoogleDriveClient,
    ConnectorType.MICROSOFT_ONEDRIVE: MicrosoftOneDriveClient,
}
#: What a confirmation card reads when a file refuses the write (``i18n_draft_refusals``).
FILE_CHANGED: Final = "FILE_CHANGED"
FILE_LOCKED: Final = "FILE_LOCKED"
FILE_REFUSED: Final = "FILE_REFUSED"


@asynccontextmanager
async def _confirmed_drive(user_id: UUID, deps: Any) -> AsyncIterator[Any | None]:
    """What a confirmed act writes to: the drive active NOW, or nothing to say so."""
    connector_service = await deps.get_connector_service()
    for connector_type, client_class in _DRIVES.items():
        credentials = await connector_service.get_connector_credentials(user_id, connector_type)
        if credentials is None:
            continue
        drive = client_class(user_id, credentials, connector_service)
        async with owned_client(drive):
            yield drive
        return
    yield None


def _refused(code: str, message: str) -> dict[str, Any]:
    """A confirmed write the file refused — nothing was written."""
    return {FIELD_SUCCESS: False, FIELD_ERROR_CODE: code, FIELD_ERROR: message}


def _card_refusal(refused: OfficeContentRefusedError) -> dict[str, Any]:
    """What a confirmation card reads for a file that refused the write."""
    message = REFUSAL_MESSAGES[refused.refusal]
    if refused.refusal is OfficeRefusal.CHANGED:
        return _refused(FILE_CHANGED, message)
    if refused.refusal is OfficeRefusal.LOCKED:
        return _refused(FILE_LOCKED, message)
    return _refused(FILE_REFUSED, message)


def _confirmed_sheet_source(
    content: Mapping[str, object], drive: object, file_id: str
) -> SourceTarget:
    """Verify account and file before reading the current title-to-tab mapping."""
    source = content.get(SOURCE_TARGET_FIELD)
    container = source.get("container_id") if isinstance(source, Mapping) else None
    target = confirmed_source_target(
        content, drive, source_provider(drive), item_id=file_id, container_id=container
    )
    if target.container_id is None:
        raise SourceTargetChangedError("Read this sheet again before confirming a change.")
    return target


async def execute_spreadsheet_write_draft(
    draft_content: dict[str, Any],
    user_id: UUID,
    deps: Any,
) -> dict[str, Any]:
    """Execute a confirmed SPREADSHEET_WRITE draft: perform the write.

    Registered in ``draft_executor_registry.ensure_executors_registered()``.

    Args:
        draft_content: SpreadsheetWriteDraftInput content.
        user_id: Draft owner.
        deps: ToolDependencies (the drive's credentials come through it).

    Returns:
        {"success", "mode", "updated_rows"/"updated_cells"} on write; a typed
        refusal when no drive is active any more, or the file refuses.
    """
    file_id = draft_content["file_id"]
    sheet = draft_content.get("sheet_name", "")
    values = draft_content.get("values") or []
    async with _confirmed_drive(user_id, deps) as drive:
        if drive is None:
            return connector_not_activated_refusal(captured_source_provider(draft_content))
        target = _confirmed_sheet_source(draft_content, drive, file_id)
        try:
            async with spreadsheets_of(drive, user_id) as spreadsheets:
                actual_sheet = await spreadsheets.sheet_identity(file_id, sheet)
                if actual_sheet != target.container_id:
                    raise SourceTargetChangedError("The sheet changed. Read this item again.")
                if draft_content.get("mode") == "update":
                    cells = await spreadsheets.write_range(
                        file_id, sheet, draft_content.get("a1_range", ""), values
                    )
                    result = {"success": True, "mode": "update", "updated_cells": cells}
                else:
                    rows = await spreadsheets.append_rows(file_id, sheet, values)
                    result = {"success": True, "mode": "append", "updated_rows": rows}
        except OfficeContentRefusedError as refused:
            return _card_refusal(refused)

    logger.info(
        "spreadsheet_write_draft_executed",
        user_id=str(user_id),
        mode=result["mode"],
    )
    return result


async def execute_document_append_draft(
    draft_content: dict[str, Any],
    user_id: UUID,
    deps: Any,
) -> dict[str, Any]:
    """Execute a confirmed DOCUMENT_APPEND draft: append the text.

    Registered in ``draft_executor_registry.ensure_executors_registered()``.

    Args:
        draft_content: DocumentAppendDraftInput content.
        user_id: Draft owner.
        deps: ToolDependencies (the drive's credentials come through it).

    Returns:
        {"success": True} on write; typed failure otherwise.
    """
    async with _confirmed_drive(user_id, deps) as drive:
        if drive is None:
            return connector_not_activated_refusal(captured_source_provider(draft_content))
        confirmed_source_target(
            draft_content, drive, source_provider(drive), item_id=draft_content["file_id"]
        )
        try:
            async with documents_of(drive, user_id) as documents:
                await documents.append_text(draft_content["file_id"], draft_content.get("text", ""))
        except OfficeContentRefusedError as refused:
            return _card_refusal(refused)

    logger.info("document_append_draft_executed", user_id=str(user_id))
    return {"success": True}


async def execute_document_replace_draft(
    draft_content: dict[str, Any],
    user_id: UUID,
    deps: Any,
) -> dict[str, Any]:
    """Execute a confirmed DOCUMENT_REPLACE draft: write the text the card showed.

    Registered in ``draft_executor_registry.ensure_executors_registered()``.

    Args:
        draft_content: DocumentReplaceDraftInput content.
        user_id: Draft owner.
        deps: ToolDependencies (the drive's credentials come through it).

    Returns:
        {"success": True} on write; typed failure otherwise, a file changed since the card among
        them.
    """
    async with _confirmed_drive(user_id, deps) as drive:
        if drive is None:
            return connector_not_activated_refusal(captured_source_provider(draft_content))
        confirmed_source_target(
            draft_content, drive, source_provider(drive), item_id=draft_content["file_id"]
        )
        try:
            async with documents_of(drive, user_id) as documents:
                await documents.replace_text(
                    draft_content["file_id"], draft_content.get("text", ""), draft_content["tag"]
                )
        except OfficeContentRefusedError as refused:
            return _card_refusal(refused)

    logger.info("document_replace_draft_executed", user_id=str(user_id))
    return {"success": True}
