"""Erase several private records in one request, every one of them answered (ADR-259).

Focus sessions and Theatre rehearsals are kept until their owner deletes them
(owner rule 2026-11-18), so the person deletes them — several at once, from the
selection of a history page. A batch is no new authority: each record goes
through its domain's own single delete, inside a SAVEPOINT of its own, so a
refusal (changed meanwhile, already gone) leaves no partial write behind and
never hides the records that could be deleted.

Each single delete is a command with a receipt; its identity is derived from
the batch's own, so a batch sent again after a lost answer replays every record
it already deleted instead of reporting it missing.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable, Sequence
from typing import Final
from uuid import UUID, uuid5

import structlog
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.exceptions import BaseAPIException

logger = structlog.get_logger(__name__)

#: The reason given for a record whose deletion failed without a named refusal.
DELETE_FAILED: Final = "delete_failed"
#: The reason given for a record nobody found, when the refusal named no code.
NOT_FOUND: Final = "not_found"


class BulkSkipped(BaseModel):
    """One record the batch left untouched, with the stable reason."""

    id: UUID = Field(description="The record left untouched")
    code: str = Field(
        description=(
            "The single delete's own refusal code; not_found or delete_failed when it named none"
        )
    )


class BulkErasure(BaseModel):
    """What happened to every record — never a partial success disguised as a success."""

    deleted: list[UUID] = Field(description="Records deleted, in the order they were deleted")
    skipped: list[BulkSkipped] = Field(description="Records left untouched, each with its reason")


def item_command(command_id: UUID, identity: UUID) -> UUID:
    """The single delete's command identity, stable for the same batch and record.

    Args:
        command_id: The batch's own command identity.
        identity: The record deleted.

    Returns:
        A command identity no other record of the batch shares.
    """
    return uuid5(command_id, str(identity))


def _refusal_code(exc: BaseAPIException) -> str:
    """The code a refused single delete carries; a bare 404 is :data:`NOT_FOUND`."""
    detail = exc.detail
    code = detail.get("error_code") if isinstance(detail, dict) else None
    if code:
        return str(code)
    return NOT_FOUND if exc.status_code == 404 else DELETE_FAILED


async def erase_each[T](
    db: AsyncSession,
    items: Sequence[T],
    identity: Callable[[T], UUID],
    erase: Callable[[T], Awaitable[object]],
    *,
    scope: str,
) -> BulkErasure:
    """Delete each record through its single delete, one savepoint each.

    Args:
        db: The request's transaction; the caller commits what was deleted.
        items: The records asked for, in the order to delete them; a record
            named twice is deleted once.
        identity: The record an item names.
        erase: The domain's single delete for one item.
        scope: The workspace, for the log line.

    Returns:
        The records deleted and the records skipped, each skip with its code.
    """
    deleted: list[UUID] = []
    skipped: list[BulkSkipped] = []
    seen: set[UUID] = set()
    for item in items:
        key = identity(item)
        if key in seen:
            continue
        seen.add(key)
        try:
            async with db.begin_nested():
                await erase(item)
        except BaseAPIException as exc:
            skipped.append(BulkSkipped(id=key, code=_refusal_code(exc)))
            continue
        except Exception as exc:  # noqa: BLE001 - one failure must not hide the others
            logger.warning(
                "private_bulk_delete_item_failed", scope=scope, error_type=type(exc).__name__
            )
            skipped.append(BulkSkipped(id=key, code=DELETE_FAILED))
            continue
        deleted.append(key)
    logger.info("private_bulk_delete", scope=scope, deleted=len(deleted), skipped=len(skipped))
    return BulkErasure(deleted=deleted, skipped=skipped)


__all__ = [
    "DELETE_FAILED",
    "NOT_FOUND",
    "BulkErasure",
    "BulkSkipped",
    "erase_each",
    "item_command",
]
