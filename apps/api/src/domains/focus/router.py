"""Cookie-authenticated private Focus endpoints; no request-wide database session."""

from uuid import UUID

from fastapi import APIRouter, Depends, Query

from src.core.constants import FOCUS_CREATIONS_PER_DAY
from src.core.private_http import private_response
from src.core.session_dependencies import get_current_active_session_for_stream
from src.domains.focus.bulk import erase_entries
from src.domains.focus.schemas import (
    BulkErase,
    CommandResult,
    CreateInterval,
    FocusCommand,
    GrantView,
    OwnerView,
    UpdateOutcome,
)
from src.domains.focus.service import FocusService
from src.domains.shared.private_bulk import BulkErasure
from src.domains.users.models import User
from src.infrastructure.database.session import get_db_context
from src.infrastructure.rate_limiting.user_limiter import create_user_rate_limiter

router = APIRouter(prefix="/focus", tags=["Focus"], dependencies=[Depends(private_response)])
_grant_limit = create_user_rate_limiter(
    "focus_grant", FOCUS_CREATIONS_PER_DAY, authenticate=get_current_active_session_for_stream
)


@router.get("", response_model=OwnerView)
async def read_focus(
    user: User = Depends(get_current_active_session_for_stream),
    offset: int = Query(default=0, ge=0, description="Personal interval history offset"),
) -> OwnerView:
    """Read the retained workspace even when new focus acts are disabled."""
    async with get_db_context() as db:
        return await FocusService(db).view(user.id, offset=offset)


@router.post("/grants", response_model=GrantView, dependencies=[Depends(_grant_limit)])
async def create_grant(user: User = Depends(get_current_active_session_for_stream)) -> GrantView:
    """Offer one short-lived preparation identity without starting work."""
    async with get_db_context() as db:
        return await FocusService(db).grant(user.id)


@router.post("/intervals", response_model=CommandResult)
async def create_interval(
    payload: CreateInterval, user: User = Depends(get_current_active_session_for_stream)
) -> CommandResult:
    """Persist an explicit private preparation idempotently."""
    async with get_db_context() as db:
        return await FocusService(db).create(user.id, payload)


@router.post("/intervals/{interval_id}/commands", response_model=CommandResult)
async def command_interval(
    interval_id: UUID,
    payload: FocusCommand,
    user: User = Depends(get_current_active_session_for_stream),
) -> CommandResult:
    """Apply a bounded command; stopping and deletion remain available."""
    async with get_db_context() as db:
        return await FocusService(db).command(user.id, interval_id, payload)


@router.post("/bulk-delete", response_model=BulkErasure)
async def bulk_delete(
    payload: BulkErase, user: User = Depends(get_current_active_session_for_stream)
) -> BulkErasure:
    """Delete the selected history entries, each answered; nothing else changes."""
    async with get_db_context() as db:
        return await erase_entries(db, user.id, payload)


@router.delete("/outcomes/{outcome_id}", status_code=204)
async def delete_outcome(
    outcome_id: UUID,
    delete_interval: bool = Query(default=False, description="Also erase the original session"),
    user: User = Depends(get_current_active_session_for_stream),
) -> None:
    """Erase the caller's own retained copy."""
    async with get_db_context() as db:
        await FocusService(db).remove_outcome(user.id, outcome_id, delete_interval=delete_interval)


@router.patch("/outcomes/{outcome_id}", status_code=204)
async def update_outcome(
    outcome_id: UUID,
    payload: UpdateOutcome,
    user: User = Depends(get_current_active_session_for_stream),
) -> None:
    """Edit a saved personal copy independently from creation switches."""
    async with get_db_context() as db:
        await FocusService(db).update_outcome(user.id, outcome_id, payload)
