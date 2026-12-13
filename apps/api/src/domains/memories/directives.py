"""The directives a person dictated, read whole (ADR-415).

A directive (a ``procedural`` memory) is a rule the person gave the assistant about
how to work for them. It used to reach a turn only when it resembled the message, so
most were never read. Every reader that needs « the person's rules » now comes here:
the chat's profile, the memory extraction (so a revocation always finds its rule) and
the memory screen. One door, one answer to « are they read whole ».

They are read whole while their texts fit together under ``MEMORY_DIRECTIVES_MAX_CHARS``.
Past it, nothing is silently cut: the set is NOT read whole, the readers fall back to
choosing directives by relevance like any memory, and the screen tells the person.
"""

from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.constants import MEMORY_CONTENT_MIN_CHARS
from src.domains.memories.models import Memory
from src.domains.memories.repository import MemoryRepository
from src.infrastructure.observability.logging import get_logger

logger = get_logger(__name__)


@dataclass(frozen=True)
class StandingDirectives:
    """An account's active directives, and whether they are read whole.

    Attributes:
        rows: The directives, oldest first; empty when they are not read whole.
        count: The exact number of active directives.
        total_chars: The exact number of characters their texts total.
        max_chars: The budget they were held to.
        read_whole: True when every directive is in ``rows``.
    """

    rows: tuple[Memory, ...]
    count: int
    total_chars: int
    max_chars: int
    read_whole: bool


async def read_standing_directives(db: AsyncSession, owner: UUID) -> StandingDirectives:
    """Read every active directive of an account, or say they do not fit.

    Args:
        db: The session to read with.
        owner: The account.

    Returns:
        The directives when their texts fit the budget together; otherwise none of
        them, with the exact count and size that did not fit.
    """
    max_chars = settings.memory_directives_max_chars
    # A text holds at least MEMORY_CONTENT_MIN_CHARS characters: more rows than this
    # cannot fit the budget, so the read is bounded without ever cutting a set that fits.
    rows, count, total_chars = await MemoryRepository(db).read_directives(
        owner, limit=max_chars // MEMORY_CONTENT_MIN_CHARS + 1
    )
    read_whole = total_chars <= max_chars and len(rows) == count
    if not read_whole:
        # A standing state of the account, said at each read: INFO, never an alert.
        logger.info(
            "memory_directives_over_budget",
            user_id=str(owner),
            directive_count=count,
            total_chars=total_chars,
            max_chars=max_chars,
        )
    return StandingDirectives(
        rows=tuple(rows) if read_whole else (),
        count=count,
        total_chars=total_chars,
        max_chars=max_chars,
        read_whole=read_whole,
    )


async def with_standing_directives(
    db: AsyncSession, owner: UUID, found: list[tuple[Memory, float]]
) -> list[tuple[Memory, float]]:
    """What an extraction may correct or retire: what its search found, and every directive.

    A message that revokes or replaces a rule may share none of its words, and a rule
    that is always read must always be within reach of the person's correction. A
    directive the search found keeps its place and score; the others follow, unscored.
    A set that is not read whole adds nothing: the search alone then chooses.

    Args:
        db: The session to read with.
        owner: The account.
        found: ``(memory, score)`` pairs the extraction's own search found.

    Returns:
        The pairs, each memory once.
    """
    standing = await read_standing_directives(db, owner)
    seen = {memory.id for memory, _score in found}
    return [*found, *((row, 0.0) for row in standing.rows if row.id not in seen)]


__all__ = ["StandingDirectives", "read_standing_directives", "with_standing_directives"]
