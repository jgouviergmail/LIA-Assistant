"""Delete the entries selected on one Focus history page, every one answered (ADR-259).

An entry is either a session — deleted with its kept recap, as the single
delete of the history does — or a kept recap whose session is already gone.
"""

from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from src.domains.focus.schemas import BulkErase, EraseItem, FocusCommand
from src.domains.focus.service import FocusService
from src.domains.shared.private_bulk import BulkErasure, erase_each, item_command


async def erase_entries(db: AsyncSession, owner: UUID, request: BulkErase) -> BulkErasure:
    """Delete each selected entry through the history's own single delete.

    Args:
        db: The request's transaction.
        owner: The authenticated account; every entry is read under its fence.
        request: The selected entries and the batch's identity.

    Returns:
        The entries deleted and the entries skipped, each with its refusal code.
    """
    service = FocusService(db)

    async def erase(item: EraseItem) -> None:
        if item.kind == "outcome":
            await service.remove_outcome(owner, item.id, delete_interval=True)
            return
        assert item.revision is not None  # held by EraseItem.revision_matches_kind
        await service.command(
            owner,
            item.id,
            FocusCommand(
                command_id=item_command(request.command_id, item.id),
                revision=item.revision,
                action="delete",
                delete_saved=True,
            ),
        )

    return await erase_each(db, request.items, lambda item: item.id, erase, scope="focus")
