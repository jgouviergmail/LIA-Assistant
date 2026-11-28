"""Delete the entries selected on one Theatre history page, every one answered (ADR-259).

An entry is a rehearsal — deleted as the history's single delete does, its
separately saved selection kept — or a saved selection alone.

Rehearsals go newest first: deleting a rehearsal withdraws the retries built on
it, and a retry deleted AFTER its parent would be refused for a revision the
batch itself changed. A retry is always created after its parent.
"""

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.domains.shared.private_bulk import BulkErasure, erase_each, item_command
from src.domains.training.models import TrainingAttempt
from src.domains.training.saved import TrainingSaved
from src.domains.training.schemas import BulkErase, EraseItem, RevisionCommand
from src.domains.training.service import TrainingService


async def _newest_first(db: AsyncSession, owner: UUID, items: list[EraseItem]) -> list[EraseItem]:
    """Order the rehearsals newest first; saved selections and unknown ids keep their place after."""
    rehearsals = [item.id for item in items if item.kind == "attempt"]
    created = dict(
        (
            await db.execute(
                select(TrainingAttempt.id, TrainingAttempt.created_at).where(
                    TrainingAttempt.user_id == owner, TrainingAttempt.id.in_(rehearsals)
                )
            )
        )
        .tuples()
        .all()
    )
    known = sorted(
        (item for item in items if item.kind == "attempt" and item.id in created),
        key=lambda item: created[item.id],
        reverse=True,
    )
    return [*known, *(item for item in items if item not in known)]


async def erase_entries(db: AsyncSession, owner: UUID, request: BulkErase) -> BulkErasure:
    """Delete each selected entry through the history's own single delete.

    Args:
        db: The request's transaction.
        owner: The authenticated account; every entry is read under its fence.
        request: The selected entries and the batch's identity.

    Returns:
        The entries deleted and the entries skipped, each with its refusal code.
    """
    attempts, saved = TrainingService(db), TrainingSaved(db)

    async def erase(item: EraseItem) -> None:
        command = RevisionCommand(
            command_id=item_command(request.command_id, item.id), revision=item.revision
        )
        if item.kind == "saved":
            await saved.delete(owner, item.id, command)
        else:
            await attempts.delete(owner, item.id, command)

    ordered = await _newest_first(db, owner, request.items)
    return await erase_each(db, ordered, lambda item: item.id, erase, scope="theatre")
