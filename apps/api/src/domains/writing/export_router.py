"""Delivery routes for saved document snapshots."""

from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Depends
from pydantic import BaseModel, Field

from src.core.session_dependencies import get_current_active_session_for_stream
from src.domains.connectors.active_client import ActiveClient, open_active_client
from src.domains.users.models import User
from src.domains.writing.export_runner import drive_binding, run_export
from src.domains.writing.exports import ExportCommand, ExportReceipt, WritingExports
from src.domains.writing.service import WritingService
from src.infrastructure.database.session import get_db_context

router = APIRouter(prefix="/{document_id}")


class DriveDestination(BaseModel):
    """The opaque binding and provider the person can choose now."""

    provider: str = Field(description="Active provider name")
    binding: str = Field(description="Account-bound destination identity")


@router.get("/drive", response_model=DriveDestination | None)
async def active_drive(
    document_id: UUID,
    user: User = Depends(get_current_active_session_for_stream),
) -> DriveDestination | None:
    """Discover an active drive for an explicitly opened export control."""
    async with get_db_context() as db:
        await WritingService(db).repository.owned(user.id, document_id)
    async with open_active_client("files", user.id, fresh=True) as active:
        if (
            isinstance(active, ActiveClient)
            and (binding := drive_binding(user.id, active)) is not None
        ):
            return DriveDestination(provider=active.connector_type.value, binding=binding)
    return None


@router.post("/exports", response_model=ExportReceipt, status_code=202)
async def export_copy(
    document_id: UUID,
    payload: ExportCommand,
    background: BackgroundTasks,
    user: User = Depends(get_current_active_session_for_stream),
) -> ExportReceipt:
    """Admit the person's destination request before writing an external copy."""
    async with get_db_context() as db:
        receipt, ticket = await WritingExports(db).claim(user.id, document_id, payload)
    if ticket is not None:
        background.add_task(run_export, ticket)
    return receipt


@router.get("/exports/{receipt_id}", response_model=ExportReceipt)
async def export_progress(
    document_id: UUID,
    receipt_id: UUID,
    user: User = Depends(get_current_active_session_for_stream),
) -> ExportReceipt:
    """Reopen the same export and read actual index status for Knowledge."""
    async with get_db_context() as db:
        return await WritingExports(db).read(user.id, document_id, receipt_id)


@router.get("/exports", response_model=list[ExportReceipt])
async def recent_exports(
    document_id: UUID,
    user: User = Depends(get_current_active_session_for_stream),
) -> list[ExportReceipt]:
    """Recover the last attempted publication for this private document."""
    async with get_db_context() as db:
        return await WritingExports(db).recent(user.id, document_id)
