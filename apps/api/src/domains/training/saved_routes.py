"""Explicit private selected-outcome adoption and independent retained reads."""

from uuid import UUID

from fastapi import APIRouter, Depends

from src.core.session_dependencies import get_current_active_session_for_stream
from src.domains.training.saved import TrainingSaved
from src.domains.training.saved_schemas import (
    SavedOutcomeView,
    SaveOutcome,
    UpdateSavedOutcome,
)
from src.domains.training.schemas import CommandResult, RevisionCommand
from src.domains.users.models import User
from src.infrastructure.database.session import get_db_context

router = APIRouter()


@router.put("/attempts/{identity}/saved-outcome", response_model=CommandResult)
async def save_outcome(
    identity: UUID,
    payload: SaveOutcome,
    user: User = Depends(get_current_active_session_for_stream),
) -> CommandResult:
    """Adopt only the fields the person explicitly chose and reviewed."""
    async with get_db_context() as db:
        return await TrainingSaved(db).save(user.id, identity, payload)


@router.get("/attempts/{identity}/saved-outcome", response_model=SavedOutcomeView | None)
async def read_attempt_selection(
    identity: UUID, user: User = Depends(get_current_active_session_for_stream)
) -> SavedOutcomeView | None:
    """Read the independent retained selection for an owned repetition identity."""
    async with get_db_context() as db:
        return await TrainingSaved(db).for_attempt(user.id, identity)


@router.get("/saved-outcomes/{identity}", response_model=SavedOutcomeView)
async def read_saved_outcome(
    identity: UUID, user: User = Depends(get_current_active_session_for_stream)
) -> SavedOutcomeView:
    """Read only the selected copy, never expired preparation or transcript text."""
    async with get_db_context() as db:
        return await TrainingSaved(db).read(user.id, identity)


@router.delete("/saved-outcomes/{identity}", response_model=CommandResult)
async def delete_saved_outcome(
    identity: UUID,
    payload: RevisionCommand,
    user: User = Depends(get_current_active_session_for_stream),
) -> CommandResult:
    """Remove one selected copy with a replay-safe content-free receipt."""
    async with get_db_context() as db:
        return await TrainingSaved(db).delete(user.id, identity, payload)


@router.put("/saved-outcomes/{identity}", response_model=CommandResult)
async def edit_saved_outcome(
    identity: UUID,
    payload: UpdateSavedOutcome,
    user: User = Depends(get_current_active_session_for_stream),
) -> CommandResult:
    """Keep exactly the reviewed fields, removing unselected elements from the copy."""
    async with get_db_context() as db:
        return await TrainingSaved(db).edit(user.id, identity, payload)
