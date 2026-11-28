"""Explicit sharing routes; the ordinary private workspace remains independent."""

from uuid import UUID

from fastapi import APIRouter, Depends

from src.core.private_http import private_response
from src.core.session_dependencies import get_current_active_session_for_stream
from src.domains.focus.router import _grant_limit
from src.domains.focus.schemas import CommandResult, GrantView
from src.domains.focus.shared_schemas import CreateRhythm, RhythmCommand, SharedWorkspace
from src.domains.focus.sharing import FocusSharing, read_shared_workspace
from src.domains.users.models import User
from src.infrastructure.database.session import get_db_context

router = APIRouter(prefix="/focus/shared", tags=["Focus"], dependencies=[Depends(private_response)])


@router.get("", response_model=SharedWorkspace)
async def read_shared(
    user: User = Depends(get_current_active_session_for_stream),
) -> SharedWorkspace:
    """Read only fresh pairwise-authorized membership projections."""
    return await read_shared_workspace(user.id)


@router.post("/grants", response_model=GrantView, dependencies=[Depends(_grant_limit)])
async def rhythm_grant(user: User = Depends(get_current_active_session_for_stream)) -> GrantView:
    """Offer a short-lived identity without creating or exposing a lobby."""
    async with get_db_context() as db:
        return await FocusSharing(db).grant(user.id)


@router.post("", response_model=CommandResult)
async def create_rhythm(
    payload: CreateRhythm, user: User = Depends(get_current_active_session_for_stream)
) -> CommandResult:
    """Create a consented lobby from an owned preparation."""
    async with get_db_context() as db:
        return await FocusSharing(db).create(user.id, payload)


@router.post("/{rhythm_id}/commands", response_model=CommandResult)
async def rhythm_command(
    rhythm_id: UUID,
    payload: RhythmCommand,
    user: User = Depends(get_current_active_session_for_stream),
) -> CommandResult:
    """Invite, consent, participate or leave explicitly, with a durable receipt."""
    async with get_db_context() as db:
        return await FocusSharing(db).command(user.id, rhythm_id, payload)
