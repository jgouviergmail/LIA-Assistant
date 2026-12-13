"""The lifetimes of the memory screen: the count of days, the directives, the trail (ADR-415).

Four operations for the person: read and set their own count of days, see how their
directives are read, list the facts that faded, restore one. The memories router
mounts these static paths AHEAD of its ``/{memory_id}`` routes.
"""

from datetime import timedelta
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.constants import MEMORY_FORGOTTEN_PAGE_SIZE_DEFAULT, MEMORY_FORGOTTEN_PAGE_SIZE_MAX
from src.core.dependencies import get_db
from src.core.exceptions import raise_memory_not_found
from src.core.session_dependencies import get_current_active_session
from src.domains.memories.directives import read_standing_directives
from src.domains.memories.forgetting import (
    fading_days_of,
    list_forgotten,
    restore_forgotten,
    set_passing_retention_days,
)
from src.domains.memories.models import Memory
from src.domains.memories.read_models import memory_to_response
from src.domains.memories.schemas import (
    DirectivesState,
    ForgottenMemoriesResponse,
    ForgottenMemory,
    MemoryResponse,
    MemorySettingsResponse,
    MemorySettingsUpdate,
)
from src.domains.users.models import User
from src.infrastructure.observability.logging import get_logger

logger = get_logger(__name__)

router = APIRouter()


async def _settings(db: AsyncSession, owner: UUID, days: int) -> MemorySettingsResponse:
    """What the screen says of lifetimes, the directives read through their one door."""
    standing = await read_standing_directives(db, owner)
    return MemorySettingsResponse(
        passing_retention_days=days,
        forgotten_retention_days=settings.memory_invalidated_retention_days,
        directives=DirectivesState(
            count=standing.count,
            total_chars=standing.total_chars,
            max_chars=standing.max_chars,
            read_whole=standing.read_whole,
        ),
    )


def _forgotten(row: Memory, trail: timedelta) -> ForgottenMemory:
    """A faded fact as the trail shows it, with the day it is deleted for good."""
    faded_on = row.invalidated_at
    assert faded_on is not None  # the trail's own filter (``forgetting._faded``)
    return ForgottenMemory(
        id=str(row.id),
        content=row.content or "",
        category=row.category,
        forgotten_at=faded_on,
        restorable_until=faded_on + trail,
    )


@router.get(
    "/settings",
    response_model=MemorySettingsResponse,
    summary="Read the memory lifetimes",
    description=(
        "The person's count of days for passing facts with its bounds, how long a faded "
        "fact stays restorable, and how their directives are read."
    ),
)
async def get_memory_settings(
    user: User = Depends(get_current_active_session),
    db: AsyncSession = Depends(get_db),
) -> MemorySettingsResponse:
    """Read the lifetimes of the person's memories."""
    return await _settings(db, user.id, user.memory_passing_retention_days)


@router.patch(
    "/settings",
    response_model=MemorySettingsResponse,
    summary="Set the count of days of passing facts",
    description=(
        "Set after how many days without a recall the person's passing (unpinned) facts "
        "fade. A shorter count fades the facts it leaves behind at the next nightly pass; "
        "each stays restorable while the trail keeps it."
    ),
)
async def update_memory_settings(
    data: MemorySettingsUpdate,
    user: User = Depends(get_current_active_session),
    db: AsyncSession = Depends(get_db),
) -> MemorySettingsResponse:
    """Set the person's own count of days."""
    await set_passing_retention_days(db, user.id, data.passing_retention_days)
    await db.commit()
    logger.info(
        "memory_passing_retention_days_set",
        user_id=str(user.id),
        days=data.passing_retention_days,
    )
    return await _settings(db, user.id, data.passing_retention_days)


@router.get(
    "/forgotten",
    response_model=ForgottenMemoriesResponse,
    summary="List the faded facts",
    description=(
        "The passing facts that faded and can still be restored, the most recently "
        "faded first, with their exact total."
    ),
)
async def list_forgotten_memories(
    limit: Annotated[
        int,
        Query(ge=1, le=MEMORY_FORGOTTEN_PAGE_SIZE_MAX, description="Most facts returned"),
    ] = MEMORY_FORGOTTEN_PAGE_SIZE_DEFAULT,
    user: User = Depends(get_current_active_session),
    db: AsyncSession = Depends(get_db),
) -> ForgottenMemoriesResponse:
    """List the person's faded facts."""
    page, total = await list_forgotten(db, user.id, limit=limit)
    trail = timedelta(days=settings.memory_invalidated_retention_days)
    return ForgottenMemoriesResponse(items=[_forgotten(row, trail) for row in page], total=total)


@router.post(
    "/{memory_id}/restore",
    response_model=MemoryResponse,
    summary="Restore a faded fact",
    description=(
        "Bring a faded fact back among the person's memories, its count of days starting "
        "again. Answers 404 for anything that is not a faded fact of the account."
    ),
)
async def restore_memory(
    memory_id: str,
    user: User = Depends(get_current_active_session),
    db: AsyncSession = Depends(get_db),
) -> MemoryResponse:
    """Restore one of the person's faded facts."""
    try:
        identity = UUID(memory_id)
    except ValueError:
        raise_memory_not_found(memory_id)
    restored = await restore_forgotten(db, user.id, identity)
    if restored is None:
        raise_memory_not_found(memory_id)
    await db.commit()
    logger.info("memory_restored", user_id=str(user.id), memory_id=memory_id)
    return memory_to_response(restored, fading_days_of(user))
