"""Detached cookie-authenticated coaching; every accepted command is discoverable by id."""

from uuid import UUID

from fastapi import APIRouter, Depends, Request
from sqlalchemy import select

from src.core.constants import FOCUS_COACH_HTTP_CEILING_SECONDS
from src.core.private_http import private_response
from src.core.session_dependencies import get_current_active_session_for_stream
from src.domains.focus.attempt_reads import read_attempt
from src.domains.focus.attempt_schemas import AttemptView, CoachRequest, SourcePreview
from src.domains.focus.attempts import FocusAttempts
from src.domains.focus.coach_config import coach_config, http_wait_seconds
from src.domains.focus.context import selected_ticket
from src.domains.focus.errors import refuse
from src.domains.focus.models import FocusCommandReceipt
from src.domains.focus.recovery import release_dead_producers
from src.domains.focus.runner import serve_coach
from src.domains.users.models import User
from src.infrastructure.database.session import get_db_context

router = APIRouter(prefix="/focus", tags=["Focus"], dependencies=[Depends(private_response)])


@router.get("/sources/{ticket_id}", response_model=SourcePreview)
async def preview_source(
    ticket_id: UUID, user: User = Depends(get_current_active_session_for_stream)
) -> SourcePreview:
    """Manual preview does not start a model or record an assistant consultation."""
    async with get_db_context() as db:
        return await selected_ticket(db, user.id, ticket_id)


@router.post("/intervals/{interval_id}/attempts", response_model=AttemptView)
async def request_coach(
    interval_id: UUID,
    payload: CoachRequest,
    request: Request,
    user: User = Depends(get_current_active_session_for_stream),
) -> AttemptView:
    """Own the committed producer until it closes; a replay never launches another."""
    snapshot = coach_config()
    # A slot a dead worker left in the way is freed first, in its own transaction.
    await release_dead_producers(user.id)
    async with get_db_context() as db:
        identity, reservation = await FocusAttempts(db).reserve(user.id, interval_id, payload)
        if reservation is not None:
            wait_seconds = http_wait_seconds(snapshot)
            if (
                wait_seconds > FOCUS_COACH_HTTP_CEILING_SECONDS
                or payload.wait_seconds != wait_seconds
            ):
                refuse("focus_configuration_changed")
    if reservation is not None:
        await serve_coach(reservation, user.language, snapshot, request)
    async with get_db_context() as db:
        return await read_attempt(db, user.id, identity)


@router.get("/attempts/{attempt_id}", response_model=AttemptView)
async def get_attempt(
    attempt_id: UUID, user: User = Depends(get_current_active_session_for_stream)
) -> AttemptView:
    """Read current authorization, including a withdrawn result or unresolved bill."""
    async with get_db_context() as db:
        return await read_attempt(db, user.id, attempt_id)


@router.get("/attempt-requests/{command_id}", response_model=AttemptView)
async def recover_request(
    command_id: UUID, user: User = Depends(get_current_active_session_for_stream)
) -> AttemptView:
    """Look up an uncertain submission; absence can never initiate paid work."""
    async with get_db_context() as db:
        receipt = await db.scalar(
            select(FocusCommandReceipt).where(
                FocusCommandReceipt.user_id == user.id,
                FocusCommandReceipt.command_id == command_id,
                FocusCommandReceipt.operation == "coach",
            )
        )
        if receipt is None:
            refuse("focus_attempt_unavailable", 404)
        return await read_attempt(db, user.id, receipt.result_id)


@router.delete("/attempts/{attempt_id}", status_code=204)
async def cancel_attempt(
    attempt_id: UUID, user: User = Depends(get_current_active_session_for_stream)
) -> None:
    """Always available withdrawal; it does not assert that the provider was never billed."""
    async with get_db_context() as db:
        await FocusAttempts(db).cancel(user.id, attempt_id)
